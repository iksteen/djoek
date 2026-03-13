from decimal import Decimal
from typing import Self, overload

from pydantic.main import BaseModel

from djoek.models import Song


class ItemSchema(BaseModel):
    title: str
    duration: Decimal | None = None
    external_id: str
    preview_url: str
    username: str | None = None
    upvotes: int | None = None
    downvotes: int | None = None

    @classmethod
    @overload
    def from_song(cls, song: None, *, is_authenticated: bool) -> None: ...

    @classmethod
    @overload
    def from_song(cls, song: Song, *, is_authenticated: bool) -> Self: ...

    @classmethod
    def from_song(cls, song: Song | None, *, is_authenticated: bool) -> Self | None:
        if song is not None:
            return cls(
                title=song.title,
                duration=song.duration,
                external_id=song.external_id,
                preview_url=song.preview_url,
                username=song.username if is_authenticated else None,
                upvotes=song.upvotes,
                downvotes=song.downvotes,
            )
        return None


class VoteResponseSchema(ItemSchema):
    changed: bool


class StatusSchema(BaseModel):
    current_song: ItemSchema | None
    next_song: ItemSchema | None


class LibraryAddSchema(BaseModel):
    external_id: str
    enqueue: bool = True


class SearchRequestSchema(BaseModel):
    provider: str
    q: str


class MetadataSchema(BaseModel):
    title: str
    tags: list[str]
    extension: str
    preview_url: str | None
    duration: Decimal | None
