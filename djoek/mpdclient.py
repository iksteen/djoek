import asyncio
import logging
import re
from functools import partial
from re import Match
from types import TracebackType
from typing import Literal, Self

from multidict import MultiDict

logger = logging.getLogger(__name__)

MPD_COMMAND_TIMEOUT = 10

SERVER_RESPONSE = re.compile(r"(OK|ACK \[(\d+)@(\d+)\] {(.*?)} (.+))")


class MPDCommandError(Exception):
    def __init__(
        self, error: int, command: int, current_command: str, description: str
    ) -> None:
        self.error = error
        self.command = command
        self.current_command = current_command
        self.description = description

    def __str__(self) -> str:
        """Return the MPD error description."""
        return self.description


class MPDConnectionLostError(Exception):
    """Internal signal that the MPD connection needs to be re-established."""


class MPDClient:
    task: asyncio.Task[None] | None

    def __init__(self, host: str = "localhost", port: int = 6600) -> None:
        self.host = host
        self.port = port
        self.task = None
        self.command_queue: asyncio.Queue[
            tuple[str, asyncio.Future[MultiDict[str | bytes]]]
        ] = asyncio.Queue()
        self.command_event = asyncio.Event()

    def start(self) -> None:
        if self.task is not None:
            msg = f"{self} has already started"
            raise RuntimeError(msg)

        loop = asyncio.get_event_loop()
        self.task = loop.create_task(self._run())
        self.task.add_done_callback(partial(run_done_callback, self))

    async def _reset_connection(
        self,
        writer: asyncio.StreamWriter | None,
        message: str = "Lost connection to mpd, reconnecting.",
    ) -> None:
        if writer is not None:
            writer.close()
            await writer.wait_closed()
        logger.warning(message)

    async def _read_response_line(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        is_idle_command: bool,
    ) -> bytes:
        if is_idle_command:
            t_event = asyncio.create_task(self.command_event.wait())
            t_readline = asyncio.create_task(reader.readline())
            tasks: set[asyncio.Task[Literal[True]] | asyncio.Task[bytes]] = {
                t_event,
                t_readline,
            }
            done, pending = await asyncio.wait(
                tasks,
                return_when=asyncio.FIRST_COMPLETED,
            )

            if t_event in pending:
                t_event.cancel()

            if t_readline not in done:
                logger.debug("> noidle")
                writer.write(b"noidle\n")
                await writer.drain()

            return await t_readline

        try:
            return await asyncio.wait_for(reader.readline(), MPD_COMMAND_TIMEOUT)
        except TimeoutError as err:
            msg = "mpd did not respond in time, reconnecting."
            await self._reset_connection(writer, msg)
            raise MPDConnectionLostError from err

    async def _run_command(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        command: str,
        command_raw: bytes,
    ) -> tuple[MultiDict[str | bytes], Match[str]]:
        logger.debug("> %s", command)
        writer.write(command_raw)
        await writer.drain()

        is_idle_command = command.startswith("idle ")
        response: MultiDict[str | bytes] = MultiDict()

        while True:
            line_raw = await self._read_response_line(
                reader,
                writer,
                is_idle_command=is_idle_command,
            )

            if not line_raw:
                await self._reset_connection(writer)
                raise MPDConnectionLostError

            line = line_raw.decode("utf-8").rstrip("\n")
            logger.debug("< %s", line)

            match = SERVER_RESPONSE.fullmatch(line)
            if match:
                return response, match

            key, value = line.split(": ", 1)
            if key == "binary":
                data_length = int(value)
                data = await reader.read(data_length) if data_length > 0 else b""
                if data_length > 0 and not data:
                    await self._reset_connection(writer)
                    raise MPDConnectionLostError
                response.add(key, data)
            else:
                response.add(key, value)

    async def _run(self) -> None:
        reader: asyncio.StreamReader | None = None
        writer: asyncio.StreamWriter | None = None

        try:
            while True:
                command, f = await self.command_queue.get()
                command_raw = f"{command}\n".encode()
                self.command_event.clear()

                while True:
                    if reader is None or writer is None:
                        reader, writer = await self._connect()

                    if reader is None or writer is None:
                        continue

                    try:
                        response, match = await self._run_command(
                            reader,
                            writer,
                            command=command,
                            command_raw=command_raw,
                        )
                    except MPDConnectionLostError:
                        reader, writer = None, None
                        continue

                    if match.group(1) == "OK":
                        f.set_result(response)
                    else:
                        f.set_exception(
                            MPDCommandError(
                                int(match.group(2)),
                                int(match.group(3)),
                                match.group(4),
                                match.group(5),
                            )
                        )
                    break
        finally:
            if writer is not None:
                writer.close()
                await writer.wait_closed()

    async def _connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Do not call this yourself. Use `.start()` instead."""
        timeout = 0
        while True:
            if timeout:
                await asyncio.sleep(timeout)
            timeout = max(1, min(timeout * 2, 60))

            logger.debug("Connecting to %s:%s", self.host, self.port)
            try:
                reader, writer = await asyncio.open_connection(self.host, self.port)
            except Exception:
                logger.exception(
                    "Connection to %s:%s failed. Retrying in %ss.",
                    self.host,
                    self.port,
                    timeout,
                )
                continue

            server_hello = await asyncio.wait_for(
                reader.readline(), MPD_COMMAND_TIMEOUT
            )
            if not server_hello.startswith(b"OK "):
                logger.warning(
                    "Received invalid server hello from %s:%s. Retrying in %ss.",
                    self.host,
                    self.port,
                    timeout,
                )
                continue

            return reader, writer

    async def execute(self, command: str) -> MultiDict[str | bytes]:
        loop = asyncio.get_event_loop()
        f: asyncio.Future[MultiDict[str | bytes]] = loop.create_future()
        await self.command_queue.put((command, f))
        self.command_event.set()
        return await f

    async def __aenter__(self) -> Self:
        """Start the client when entering the async context manager."""
        self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Cancel the client task when leaving the async context manager."""
        if self.task is not None and not self.task.done():
            self.task.cancel()


def run_done_callback(client: MPDClient, f: asyncio.Future[None]) -> None:
    client.task = None
    try:
        f.result()
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("MPDClient encountered an exception")
