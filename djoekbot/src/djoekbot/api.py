from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

import httpx
from jose import jwt
from pydantic import BaseModel

if TYPE_CHECKING:
    from .config import BotConfig

API_TIMEOUT_SECONDS = 60.0


@dataclass(frozen=True)
class SearchMatch:
    title: str
    external_id: str


class CurrentSongVote(BaseModel):
    title: str
    upvotes: int | None
    downvotes: int | None
    changed: bool


class DjoekApiClient:
    def __init__(self, config: BotConfig) -> None:
        self.config = config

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

    async def enqueue_external_id(self, nickname: str, external_id: str) -> str:
        payload = {
            "external_id": external_id,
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

    async def search_local(self, nickname: str, query: str) -> SearchMatch | None:
        payload = {
            "provider": "local",
            "q": query,
        }

        async with httpx.AsyncClient(timeout=API_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.config.djoek_url}/search/",
                json=payload,
                headers=self.build_auth_headers(nickname),
            )

        response.raise_for_status()
        results = response.json()
        if not isinstance(results, list) or not results:
            return None

        first_match = results[0]
        if not isinstance(first_match, dict):
            return None

        title = first_match.get("title")
        external_id = first_match.get("external_id")
        if not isinstance(title, str) or not isinstance(external_id, str):
            return None

        return SearchMatch(title=title, external_id=external_id)

    async def enqueue_video(self, nickname: str, youtube_id: str) -> str:
        return await self.enqueue_external_id(nickname, f"youtube:{youtube_id}")

    async def vote_current_song(
        self,
        nickname: str,
        direction: Literal["up", "down"],
    ) -> CurrentSongVote:
        async with httpx.AsyncClient(timeout=API_TIMEOUT_SECONDS) as client:
            response = await client.post(
                f"{self.config.djoek_url}/current/vote/{direction}",
                headers=self.build_auth_headers(nickname),
            )

        response.raise_for_status()
        return CurrentSongVote.model_validate(response.json())
