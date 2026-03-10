from __future__ import annotations

import asyncio
import logging
import re
import ssl
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

import httpx
from jose import jwt
from pyrcb2 import Event, IRCBot

if TYPE_CHECKING:
    from pyrcb2 import Sender
    from pyrcb2.itypes import IStr

    from .config import BotConfig

LOGGER = logging.getLogger(__name__)
API_TIMEOUT_SECONDS = 60.0

YOUTUBE_ID_RE = re.compile(
    r"(?:youtu\.be/|youtube\.com/(?:watch\?.*?v=|shorts/|embed/))([A-Za-z0-9_-]{11})"
)
BARE_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass(frozen=True)
class DjCommand:
    raw_argument: str
    youtube_id: str


def is_now_playing_command(message: str) -> bool:
    return message.strip() == "!np"


def extract_dj_command(message: str) -> DjCommand | None:
    if not message.startswith("!dj+ "):
        return None

    raw_argument = message[5:].strip()
    if not raw_argument:
        return None

    match = YOUTUBE_ID_RE.search(raw_argument)
    if match is not None:
        return DjCommand(raw_argument=raw_argument, youtube_id=match.group(1))

    if BARE_YOUTUBE_ID_RE.fullmatch(raw_argument):
        return DjCommand(raw_argument=raw_argument, youtube_id=raw_argument)

    return None


class DjoekBot(IRCBot):
    def __init__(self, config: BotConfig) -> None:
        super().__init__()
        self.config = config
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

        await self.join(self.config.channel)
        LOGGER.info("Joined channel %s", self.config.channel)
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

    def build_subject(self, nickname: str) -> str:
        return f"irc|{self.config.host}|{nickname}"

    def build_token(self, nickname: str) -> str:
        now = int(time.time())
        payload = {
            "iss": self.config.djoek_issuer,
            "sub": self.build_subject(nickname),
            "aud": self.config.djoek_audience,
            "iat": now,
            "exp": now + 60,
            "userinfo": {
                "sub": self.build_subject(nickname),
                "nickname": nickname,
            },
        }
        return cast(
            "str",
            jwt.encode(
                payload,
                self.config.djoek_shared_secret,
                algorithm="HS256",
                headers={"typ": "JWT"},
            ),
        )

    def build_auth_headers(self, nickname: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.build_token(nickname)}"}

    async def is_in_library(self, nickname: str, youtube_id: str) -> bool:
        payload = {
            "provider": "external_id",
            "q": f"youtube:{youtube_id}",
        }

        async with httpx.AsyncClient(timeout=API_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.config.djoek_url}/search/",
                json=payload,
                headers=self.build_auth_headers(nickname),
            )

        response.raise_for_status()
        results = response.json()
        return bool(results)

    async def get_now_playing(self) -> str | None:
        async with httpx.AsyncClient(timeout=API_TIMEOUT_SECONDS) as client:
            response = await client.get(f"{self.config.djoek_url}/")

        response.raise_for_status()
        payload = response.json()
        current_song = payload.get("current_song")
        if not isinstance(current_song, dict):
            return None

        title = current_song.get("title")
        if not isinstance(title, str) or not title:
            return None
        return title

    async def enqueue_video(self, nickname: str, youtube_id: str) -> str:
        payload = {
            "external_id": f"youtube:{youtube_id}",
            "enqueue": True,
        }

        async with httpx.AsyncClient(timeout=API_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.config.djoek_url}/library/",
                json=payload,
                headers=self.build_auth_headers(nickname),
            )

        response.raise_for_status()
        return str(response.json())

    def _track_task(self, task: asyncio.Task[None]) -> None:
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    async def handle_enqueue_request(
        self,
        channel: str,
        nickname: str,
        youtube_id: str,
    ) -> None:
        try:
            already_present = await self.is_in_library(nickname, youtube_id)
            if not already_present:
                await self.privmsg(
                    channel,
                    f"I'll download YouTube ID {youtube_id} and enqueue it.",
                )
            title = await self.enqueue_video(nickname, youtube_id)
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

    @Event.privmsg
    async def on_message(
        self,
        sender: Sender,
        channel: IStr | None,
        message: str,
        _is_query: object,
    ) -> None:
        if channel != self.config.channel:
            return

        if is_now_playing_command(str(message)):
            try:
                title = await self.get_now_playing()
            except Exception:
                LOGGER.exception("Failed to fetch now playing information")
                await self.privmsg(
                    channel,
                    "Failed to determine what is currently playing.",
                )
            else:
                if title is None:
                    await self.privmsg(
                        channel,
                        f"Nothing is currently playing. Listen at {self.config.radio_url}",
                    )
                else:
                    await self.privmsg(
                        channel,
                        f"Now playing: {title}. Listen at {self.config.radio_url}",
                    )
            return

        command = extract_dj_command(str(message))
        if command is None:
            return

        nickname = str(sender)

        LOGGER.info(
            "Received !dj+ from %s in %s: youtube_id=%s raw=%r",
            nickname,
            channel,
            command.youtube_id,
            command.raw_argument,
        )
        self._track_task(
            asyncio.create_task(
                self.handle_enqueue_request(
                    channel,
                    nickname,
                    command.youtube_id,
                )
            )
        )
