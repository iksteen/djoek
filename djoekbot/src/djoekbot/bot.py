from __future__ import annotations

import asyncio
import logging
import ssl
from typing import TYPE_CHECKING, Literal

import httpx
from pyrcb2 import Event, IRCBot

if TYPE_CHECKING:
    from collections.abc import Coroutine

    from pyrcb2 import Sender
    from pyrcb2.itypes import IStr

    from .config import BotConfig

from .api import DjoekApiClient
from .commands import (
    BooCommand,
    DjCommand,
    InvalidYoutubeCommand,
    NowPlayingCommand,
    SearchCommand,
    YayCommand,
    parse_command,
)

LOGGER = logging.getLogger(__name__)


class DjoekBot(IRCBot):
    def __init__(self, config: BotConfig) -> None:
        super().__init__()
        self.config = config
        self.api = DjoekApiClient(config)
        self._pending_tasks: set[asyncio.Task[None]] = set()

    async def run_forever(self) -> None:
        ssl_context: bool | ssl.SSLContext
        if self.config.ssl and not self.config.ssl_verify:
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
        else:
            ssl_context = self.config.ssl

        await self.connect(self.config.host, self.config.port, ssl=ssl_context)
        await self.register(
            self.config.nickname,
            realname=self.config.realname,
            username=self.config.username,
            password=self.config.server_password,
        )

        if self.config.nickserv_password:
            await self.identify_to_nickserv()

        for channel in self.config.channels:
            await self.join(channel)
            LOGGER.info("Joined channel %s", channel)
        await self.wait_until_disconnected()

    async def identify_to_nickserv(self) -> None:
        account = self.config.nickserv_account
        if account:
            message = f"IDENTIFY {account} {self.config.nickserv_password}"
        else:
            message = f"IDENTIFY {self.config.nickserv_password}"

        LOGGER.info("Identifying to NickServ")
        await self.privmsg("NickServ", message)
        if self.config.nickserv_wait_seconds > 0:
            await asyncio.sleep(self.config.nickserv_wait_seconds)

    def _track_task(self, task: asyncio.Task[None]) -> None:
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    def _start_task(self, coroutine: Coroutine[object, object, None]) -> None:
        self._track_task(asyncio.create_task(coroutine))

    async def handle_enqueue_request(
        self,
        channel: str,
        nickname: str,
        youtube_id: str,
    ) -> None:
        try:
            already_present = await self.api.is_in_library(nickname, youtube_id)
            if not already_present:
                await self.privmsg(
                    channel,
                    f"I'll download YouTube ID {youtube_id} and enqueue it.",
                )
            title = await self.api.enqueue_video(nickname, youtube_id)
        except httpx.HTTPStatusError as exc:
            LOGGER.warning(
                "Failed to enqueue YouTube ID %s for %s: %s %s",
                youtube_id,
                nickname,
                exc.response.status_code,
                exc.response.text,
            )
            await self.privmsg(
                channel,
                f"Failed to enqueue {youtube_id}: {exc.response.status_code}.",
            )
        except Exception:
            LOGGER.exception(
                "Unexpected failure while enqueueing YouTube ID %s for %s",
                youtube_id,
                nickname,
            )
            await self.privmsg(
                channel,
                f"Failed to enqueue {youtube_id}.",
            )
        else:
            await self.privmsg(
                channel,
                f"Enqueued {title} ({youtube_id}).",
            )

    async def handle_local_search_request(
        self,
        channel: str,
        nickname: str,
        query: str,
    ) -> None:
        try:
            match = await self.api.search_local(nickname, query)
            if match is None:
                await self.privmsg(channel, f'No local match found for "{query}".')
                return

            title = await self.api.enqueue_external_id(nickname, match.external_id)
        except httpx.HTTPStatusError as exc:
            LOGGER.warning(
                "Failed to enqueue local match for %r from %s: %s %s",
                query,
                nickname,
                exc.response.status_code,
                exc.response.text,
            )
            await self.privmsg(
                channel,
                f'Failed to enqueue a local match for "{query}": {exc.response.status_code}.',
            )
        except Exception:
            LOGGER.exception(
                "Unexpected failure while enqueueing local match for %r from %s",
                query,
                nickname,
            )
            await self.privmsg(
                channel,
                f'Failed to enqueue a local match for "{query}".',
            )
        else:
            await self.privmsg(
                channel,
                f"Enqueued {title} ({match.external_id}).",
            )

    async def handle_now_playing_command(self, channel: str) -> None:
        try:
            title = await self.api.get_now_playing()
        except Exception:
            LOGGER.exception("Failed to fetch now playing information")
            await self.privmsg(
                channel,
                "Failed to determine what is currently playing.",
            )
            return

        if title is None:
            await self.privmsg(
                channel,
                f"Nothing is currently playing. Listen at {self.config.radio_url}",
            )
            return

        await self.privmsg(
            channel,
            f"Now playing: {title}. Listen at {self.config.radio_url}",
        )

    async def handle_vote_command(
        self,
        channel: str,
        nickname: str,
        *,
        direction: Literal["up", "down"],
        label: str,
    ) -> None:
        try:
            current_song = await self.api.vote_current_song(
                nickname, direction=direction
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == httpx.codes.NOT_FOUND:
                await self.privmsg(channel, "Nothing is currently playing.")
                return
            LOGGER.warning(
                "Failed to register %s from %s in %s: %s %s",
                label,
                nickname,
                channel,
                exc.response.status_code,
                exc.response.text,
            )
            detail = None
            try:
                payload = exc.response.json()
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                response_detail = payload.get("detail")
                if isinstance(response_detail, str) and response_detail:
                    detail = response_detail

            await self.privmsg(
                channel,
                detail
                or f"Failed to register your {label}: {exc.response.status_code}.",
            )
        except Exception:
            LOGGER.exception(
                "Unexpected failure while registering %s from %s in %s",
                label,
                nickname,
                channel,
            )
            await self.privmsg(channel, f"Failed to register your {label}.")
        else:
            rating = (current_song.upvotes or 0) - (current_song.downvotes or 0)
            await self.privmsg(
                channel,
                f"Rating for {current_song.title} is now {rating}!",
            )

    def dispatch_dj_command(
        self,
        *,
        channel: str,
        nickname: str,
        command: DjCommand,
    ) -> None:
        LOGGER.info(
            "Received !dj+ from %s in %s: youtube_id=%s",
            nickname,
            channel,
            command.youtube_id,
        )
        self._start_task(
            self.handle_enqueue_request(
                channel,
                nickname,
                command.youtube_id,
            )
        )

    def dispatch_search_command(
        self,
        *,
        channel: str,
        nickname: str,
        query: str,
    ) -> None:
        LOGGER.info(
            "Received !search from %s in %s: query=%r",
            nickname,
            channel,
            query,
        )
        self._start_task(
            self.handle_local_search_request(
                channel,
                nickname,
                query,
            )
        )

    @Event.command("INVITE")
    async def on_invite(
        self,
        sender: Sender,
        target: str,
        channel: str,
    ) -> None:
        if target != self.nickname:
            return

        channel_name = str(channel)
        if channel_name not in self.config.channels:
            LOGGER.info(
                "Ignoring invite from %s to unconfigured channel %s",
                sender,
                channel_name,
            )
            return

        if channel_name in self.channels:
            return

        LOGGER.info("Received invite from %s to %s", sender, channel_name)
        try:
            await self.join(channel_name)
        except Exception:
            LOGGER.exception(
                "Failed to join channel %s (invite from %s)",
                channel_name,
                sender,
            )
        else:
            LOGGER.info("Joined channel %s (invite from %s)", channel_name, sender)

    @Event.kick
    async def on_kicked(
        self,
        sender: Sender,
        channel: IStr,
        target: IStr,
        message: str,
    ) -> None:
        if target != self.nickname:
            return

        channel_name = str(channel)
        if channel_name not in self.config.channels:
            return

        LOGGER.info(
            "Rejoining configured channel %s after kick by %s: %s",
            channel_name,
            sender,
            message,
        )
        try:
            await self.join(channel_name)
        except Exception:
            LOGGER.exception(
                "Failed to rejoin channel %s after kick by %s",
                channel_name,
                sender,
            )
        else:
            LOGGER.info("Rejoined channel %s after kick by %s", channel_name, sender)

    @Event.privmsg
    async def on_message(
        self,
        sender: Sender,
        channel: IStr | None,
        message: str,
        _is_query: object,
    ) -> None:
        if channel is None:
            return

        channel_name = str(channel)
        if channel_name not in self.config.channels:
            return

        message_text = str(message)
        nickname = str(sender)
        command = parse_command(message_text)

        if command is None:
            return

        match command:
            case NowPlayingCommand():
                await self.handle_now_playing_command(channel_name)
            case InvalidYoutubeCommand():
                await self.privmsg(
                    channel_name,
                    "Couldn't extract a YouTube ID from that. Use a YouTube URL or bare 11-character ID.",
                )
            case DjCommand():
                self.dispatch_dj_command(
                    channel=channel_name,
                    nickname=nickname,
                    command=command,
                )
            case YayCommand():
                await self.handle_vote_command(
                    channel_name,
                    nickname,
                    direction="up",
                    label="yay",
                )
            case BooCommand():
                await self.handle_vote_command(
                    channel_name,
                    nickname,
                    direction="down",
                    label="boo",
                )
            case SearchCommand(query=query):
                self.dispatch_search_command(
                    channel=channel_name,
                    nickname=nickname,
                    query=query,
                )
