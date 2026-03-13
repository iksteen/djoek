import asyncio
import logging
import re
from enum import Enum
from pathlib import Path
from typing import Annotated, cast

import aiofiles
import aiofiles.os
from fastapi import Depends, FastAPI, HTTPException
from mutagen._file import File, FileType
from peewee import JOIN, DatabaseError, IntegrityError, fn
from peewee_async import Manager
from starlette.responses import Response
from starlette.status import (
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)
from starlette.websockets import WebSocket

from djoek import settings
from djoek.auth import is_authenticated, require_auth, require_user, require_user_id
from djoek.models import Song, User, get_manager
from djoek.mpdclient import MPDClient
from djoek.player import Player, get_player
from djoek.providers import Provider
from djoek.providers.registry import PROVIDERS
from djoek.schemas import (
    ItemSchema,
    LibraryAddSchema,
    SearchRequestSchema,
    StatusSchema,
    VoteResponseSchema,
)
from djoek.util import send_updates

app = FastAPI()
app.state.ws_clients = []
app.state.vote_song_id = None
app.state.voting = set()
app.state.votes = {}

logger = logging.getLogger(__name__)
WORD_RE = re.compile(r"\w+", re.UNICODE)

PlayerDep = Annotated[Player, Depends(get_player)]
ManagerDep = Annotated[Manager, Depends(get_manager)]
UserDep = Annotated[User, Depends(require_user)]
UserIdDep = Annotated[int, Depends(require_user_id)]
AuthenticatedDep = Annotated[bool, Depends(is_authenticated)]


class VoteDirection(Enum):
    up = "up"
    down = "down"


@app.get("/")
async def status(player: PlayerDep, is_authenticated: AuthenticatedDep) -> StatusSchema:
    return StatusSchema(
        current_song=ItemSchema.from_song(
            player.current_song, is_authenticated=is_authenticated
        ),
        next_song=ItemSchema.from_song(
            player.next_song, is_authenticated=is_authenticated
        ),
    )


@app.get("/playlist/", dependencies=[Depends(require_auth)])
async def playlist_list(player: PlayerDep) -> list[ItemSchema]:
    return [ItemSchema.from_song(song, is_authenticated=True) for song in player.queue]


def edge_ngrams(key: str) -> list[str]:
    return [key[0:i] for i in range(1, len(key) + 1)]


async def wait_for_song(song: Song) -> None:
    async with MPDClient(settings.MPD_HOST) as mpd_client:
        await mpd_client.execute(f"update {song.filename}")
        while not await mpd_client.execute(f"find file {song.filename}"):
            await mpd_client.execute("idle update")


async def download(
    manager: Manager,
    provider: Provider,
    content_id: str,
    song: Song,
    *,
    update_db: bool = True,
) -> None:
    try:
        await aiofiles.os.stat(song.path)
    except FileNotFoundError:
        pass
    else:
        return

    await provider.download(content_id, song)
    process = await asyncio.create_subprocess_exec(
        "loudgain", "-s", "i", str(song.path)
    )
    await process.communicate()

    def process_metadata(song_path: Path, title: str) -> float:
        m: FileType | None = File(song_path, easy=True)
        if m is None:
            msg = f"Unsupported media file: {song_path}"
            raise ValueError(msg)
        if m.info is None:
            msg = f"Missing media info: {song_path}"
            raise ValueError(msg)
        m["title"] = title
        m.save()
        return float(m.info.length)

    loop = asyncio.get_event_loop()
    try:
        song.duration = await loop.run_in_executor(
            None, process_metadata, song.path, song.title
        )
        if update_db:
            await manager.update(song, only=["duration"])
    except Exception:
        logger.exception("Failed to determine song length")


@app.post("/library/")
async def playlist_add(
    task: LibraryAddSchema,
    manager: ManagerDep,
    player: PlayerDep,
    user: UserDep,
) -> str:
    provider_key, content_id = task.external_id.split(":", 1)
    provider = PROVIDERS[provider_key]

    metadata = await provider.get_metadata(content_id)

    keywords = [content_id]

    for keyword in metadata.title.split():
        keywords.append(keyword)
        normalized_keyword = "".join(WORD_RE.findall(keyword))
        keywords.extend(
            [
                ngram
                for ngram in edge_ngrams(normalized_keyword)
                if ngram != normalized_keyword
            ]
        )

    for tag in metadata.tags:
        keywords.extend(edge_ngrams(tag))

    search_value = fn.to_tsvector(" ".join(keywords))

    song: Song

    async with manager.atomic():
        try:
            async with manager.atomic():
                song = await manager.create(
                    Song,
                    title=metadata.title,
                    tags=metadata.tags,
                    search_field=search_value,
                    external_id=task.external_id,
                    extension=metadata.extension,
                    preview_url=metadata.preview_url,
                    user=user,
                )
                await download(manager, provider, content_id, song)
        except IntegrityError:
            song = await manager.get(
                Song.select(Song, User)
                .join(User, JOIN.LEFT_OUTER)
                .where(Song.external_id == task.external_id)
            )
            song.title = metadata.title
            song.search_field = search_value
            await download(
                manager,
                provider,
                content_id,
                song,
                update_db=False,
            )
            await manager.update(song, only=["title", "search_field", "duration"])

        try:
            await asyncio.wait_for(wait_for_song(song), timeout=5.0)
        except TimeoutError as err:
            logger.warning("Timed out waiting for %s", song.filename)
            raise HTTPException(status_code=500, detail="Song did not appear") from err

    if task.enqueue:
        await player.enqueue(song)

    return cast("str", song.title)


@app.post("/search/", dependencies=[Depends(require_auth)])
async def search(query: SearchRequestSchema, manager: ManagerDep) -> list[ItemSchema]:
    if query.provider == "local":
        songs = await manager.execute(
            Song.select(Song, User)
            .join(User, JOIN.LEFT_OUTER)
            .where(Song.search_field.match(query.q, plain=True))
        )
        return [ItemSchema.from_song(song, is_authenticated=True) for song in songs]

    if query.provider == "external_id":
        songs = await manager.execute(
            Song.select(Song, User)
            .join(User, JOIN.LEFT_OUTER)
            .where(Song.external_id == query.q)
        )
        return [ItemSchema.from_song(song, is_authenticated=True) for song in songs]

    provider = PROVIDERS[query.provider]
    return await provider.search(query.q)


def _reset_vote_state(song_id: int) -> None:
    if song_id != app.state.vote_song_id:
        app.state.vote_song_id = song_id
        app.state.voting = set()
        app.state.votes = {}


def _validate_vote_request(
    *,
    direction: VoteDirection,
    current_song: Song,
    current_vote: VoteDirection | None,
    user_id: int,
) -> None:
    if direction is VoteDirection.up and current_vote is not VoteDirection.down:
        if current_song.user_id is None:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Can't upvote unclaimed song.",
            )

        if current_song.user_id == user_id:
            raise HTTPException(
                status_code=HTTP_400_BAD_REQUEST,
                detail="Can't upvote your own songs.",
            )


async def _apply_vote_update(
    manager: Manager,
    *,
    direction: VoteDirection,
    current_song: Song,
    current_vote: VoteDirection | None,
) -> None:
    field = Song.upvotes if direction is VoteDirection.up else Song.downvotes
    counter_field = Song.downvotes if direction is VoteDirection.up else Song.upvotes
    async with manager.atomic():
        if current_vote is not None:
            await manager.execute(
                Song.update({counter_field: counter_field - 1}).where(
                    Song.id == current_song.id
                )
            )
            return

        await manager.execute(
            Song.update({field: field + 1}).where(Song.id == current_song.id)
        )


@app.post(
    "/current/vote/{direction}",
)
async def vote_up(
    direction: VoteDirection,
    user_id: UserIdDep,
    player: PlayerDep,
    manager: ManagerDep,
) -> VoteResponseSchema:
    if player.current_song_id is None or player.current_song is None:
        raise HTTPException(
            status_code=HTTP_404_NOT_FOUND, detail="Nothing is playing right now."
        )

    field = Song.upvotes if direction is VoteDirection.up else Song.downvotes
    counter_field = Song.downvotes if direction is VoteDirection.up else Song.upvotes

    _reset_vote_state(player.current_song_id)

    current_song = player.current_song
    voting = app.state.voting
    votes = app.state.votes

    # From this point on, don't trust app state to prevent race conditions
    # due to asynchronicity.

    current_vote = votes.get(user_id)

    _validate_vote_request(
        direction=direction,
        current_song=current_song,
        current_vote=current_vote,
        user_id=user_id,
    )

    if current_vote is direction:
        item = ItemSchema.from_song(current_song, is_authenticated=True)
        return VoteResponseSchema(**item.model_dump(), changed=False)

    if user_id in voting:
        raise HTTPException(
            status_code=HTTP_400_BAD_REQUEST, detail="Have some patience."
        )
    voting.add(user_id)

    votes[user_id] = direction if current_vote is None else None

    try:
        await _apply_vote_update(
            manager,
            direction=direction,
            current_song=current_song,
            current_vote=current_vote,
        )
    except DatabaseError:
        votes[user_id] = current_vote
        raise
    finally:
        voting.remove(user_id)

    if current_vote is not None:
        setattr(
            current_song,
            counter_field.name,
            getattr(current_song, counter_field.name) - 1,
        )
    else:
        setattr(current_song, field.name, getattr(current_song, field.name) + 1)

    await send_updates(app.state.ws_clients)
    item = ItemSchema.from_song(current_song, is_authenticated=True)
    return VoteResponseSchema(**item.model_dump(), changed=True)


@app.post("/current/user", status_code=HTTP_204_NO_CONTENT, response_class=Response)
async def claim(
    user: UserDep,
    player: PlayerDep,
    manager: ManagerDep,
) -> None:
    current_song = player.current_song
    if current_song is not None and current_song.user_id is None:
        await manager.execute(
            Song.update(user_id=user.id).where(
                Song.id == current_song.id, Song.user_id.is_null()
            )
        )
        current_song.user = user
        await send_updates(app.state.ws_clients)


@app.websocket("/events")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    app.state.ws_clients.append(websocket)
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
            await websocket.close(code=1000)
    finally:
        app.state.ws_clients.remove(websocket)
