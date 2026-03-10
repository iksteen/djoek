import asyncio
import json
import logging
import random
from base64 import urlsafe_b64decode
from pathlib import Path
from typing import cast

import aiofiles
from fastapi import FastAPI
from peewee import JOIN
from peewee_async import Manager
from starlette.requests import Request
from starlette.websockets import WebSocket

from djoek import settings
from djoek.models import Song, User
from djoek.mpdclient import MPDClient, MPDCommandError
from djoek.util import send_updates

logger = logging.getLogger(__name__)
MIN_PLAYLIST_LENGTH = 2


async def setup_player(app: FastAPI) -> None:
    loop = asyncio.get_event_loop()
    app.state.player = player = Player(app.state.manager, app.state.ws_clients)
    app.state.player_task = loop.create_task(player.run())


async def shutdown_player(app: FastAPI) -> None:
    app.state.player_task.cancel()


async def get_player(request: Request) -> "Player":
    return cast("Player", request.app.state.player)


class Player:
    mpd_client: MPDClient
    queue: list[Song]
    current_song_id: int | None
    current_song: Song | None
    next_song_id: int | None
    next_song: Song | None
    recent: list[int]

    def __init__(self, manager: Manager, ws_clients: list[WebSocket]) -> None:
        self.manager = manager
        self.queue = []
        self.mpd_client = MPDClient(settings.MPD_HOST)
        self.current_song_id = None
        self.current_song = None
        self.next_song_id = None
        self.next_song = None
        self.recent = []
        self.ws_clients = ws_clients

    async def load_state(self) -> None:
        if not settings.STATE_PATH:
            return
        try:
            async with aiofiles.open(settings.STATE_PATH) as f:
                state = json.loads(await f.read())
        except Exception:
            logger.exception("Failed to load state")
        else:
            queue_ids: list[int] = state.get("queue", [])
            songs = await self.manager.execute(
                Song.select(Song, User)
                .join(User, JOIN.LEFT_OUTER)
                .where(Song.id.in_(queue_ids))
            )
            self.queue = sorted(songs, key=lambda song: queue_ids.index(song.id))
            self.recent = state.get("recent", [])

    async def save_state(self) -> None:
        if not settings.STATE_PATH:
            return

        state = json.dumps(
            {"queue": [song.id for song in self.queue], "recent": self.recent}, indent=4
        )
        async with aiofiles.open(settings.STATE_PATH, "w") as f:
            await f.write(state)

    async def run(self) -> None:
        await self.load_state()

        async with self.mpd_client:
            self.mpd_client = self.mpd_client
            await self.mpd_client.execute("random 0")
            await self.mpd_client.execute("repeat 0")
            await self.mpd_client.execute("single 0")
            await self.mpd_client.execute("consume 1")

            while await self.check_playlist():
                await self.mpd_client.execute("idle playlist")

            while True:
                await self.mpd_client.execute("idle playlist update player")
                await self.check_playlist()

    async def enqueue(self, song: Song) -> bool:
        if (
            (self.current_song is not None and song.id == self.current_song.id)
            or (self.next_song is not None and song.id == self.next_song.id)
            or song.id in [s.id for s in self.queue]
        ):
            return False

        self.queue.append(song)
        await self.save_state()
        await self.check_playlist()
        await send_updates(self.ws_clients)
        return True

    async def add_recent(self, song: Song) -> None:
        self.recent.append(song.id)
        self.recent = self.recent[-settings.REMEMBER_RECENT :]
        await self.save_state()

    async def check_playlist(self) -> bool:
        status = await self.mpd_client.execute("status")

        playlistlength = int(status["playlistlength"])
        if playlistlength < MIN_PLAYLIST_LENGTH:
            while True:
                song = await self.get_next_song()
                if not song:
                    break

                try:
                    await self.mpd_client.execute(f"addid {song.filename}")
                except MPDCommandError:
                    logger.exception("Failed to add song, deleting from database")
                    await self.manager.delete(song)
                    continue
                if playlistlength == 0:
                    await self.add_recent(song)
                return True

        if status["state"] != "play":
            await self.mpd_client.execute("play")
            return False

        playlist_updated = False

        current_song_id = int(status["songid"]) if "songid" in status else None
        if current_song_id != self.current_song_id:
            self.current_song_id = current_song_id
            playlist_updated = True
            self.current_song = await self.get_song_by_playlist_id(current_song_id)
            if self.current_song is not None:
                await self.add_recent(self.current_song)

        next_song_id = int(status["nextsongid"]) if "nextsongid" in status else None
        if next_song_id != self.next_song_id:
            self.next_song_id = next_song_id
            playlist_updated = True
            self.next_song = await self.get_song_by_playlist_id(next_song_id)

        if playlist_updated:
            await send_updates(self.ws_clients)

        return False

    async def get_song_by_playlist_id(
        self, playlist_song_id: int | None
    ) -> Song | None:
        if playlist_song_id is None:
            return None

        song_data = await self.mpd_client.execute(f"playlistid {playlist_song_id}")
        if not song_data:
            return None

        song_file = song_data["file"]
        if isinstance(song_file, bytes):
            song_file = song_file.decode("utf-8")

        song_path = Path(song_file)
        basename = song_path.stem
        extension = song_path.suffix
        song_external_id = urlsafe_b64decode(f"{basename}==").decode("utf-8")
        try:
            return cast(
                "Song",
                await self.manager.get(
                    Song.select(Song, User)
                    .join(User, JOIN.LEFT_OUTER)
                    .where(
                        Song.external_id == song_external_id,
                        Song.extension == extension,
                    ),
                ),
            )
        except Song.DoesNotExist:
            return None

    async def get_next_song(self) -> Song | None:
        if self.queue:
            return self.queue.pop(0)

        while True:
            songs = {
                song.id: song.rating_
                for song in await self.manager.execute(
                    Song.select(
                        Song.id, (Song.upvotes - Song.downvotes).alias("rating_")
                    ).order_by(Song.id)
                )
            }
            if not songs:
                return None

            # Normalize rating to start at 1.
            min_rating = min(songs.values())
            for key in songs:
                songs[key] -= min_rating - 1

            recent = self.recent.copy()
            if self.next_song is not None and self.next_song.id in songs:
                recent.append(self.next_song.id)

            # If length of songs is 1 the recent slicing will not work as expected.
            if len(songs) > 1:
                for recent_id in recent[-min(len(recent), len(songs) - 1) :]:
                    songs.pop(recent_id, None)

            # Weighted random selection.
            target = random.SystemRandom().randint(1, sum(songs.values()))
            selected_song_id: int | None = None
            for candidate_song_id, weight in songs.items():
                target -= weight
                if target <= 0:
                    selected_song_id = candidate_song_id
                    break

            if selected_song_id is None:
                return None

            try:
                song: Song = await self.manager.get(Song, id=selected_song_id)
            except Song.DoesNotExist:
                # Song was deleted from database in between the selection and here.
                pass
            else:
                return song
