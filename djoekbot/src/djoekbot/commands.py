from __future__ import annotations

import re
from dataclasses import dataclass

YOUTUBE_ID_RE = re.compile(
    r"(?:youtu\.be/|youtube\.com/(?:watch\?.*?v=|shorts/|embed/))([A-Za-z0-9_-]{11})"
)
BARE_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@dataclass(frozen=True)
class DjCommand:
    youtube_id: str


@dataclass(frozen=True)
class NowPlayingCommand:
    pass


@dataclass(frozen=True)
class InvalidYoutubeCommand:
    pass


@dataclass(frozen=True)
class YayCommand:
    pass


@dataclass(frozen=True)
class BooCommand:
    pass


@dataclass(frozen=True)
class SearchCommand:
    query: str


BotCommand = (
    NowPlayingCommand
    | DjCommand
    | InvalidYoutubeCommand
    | YayCommand
    | BooCommand
    | SearchCommand
)


def is_now_playing_command(message: str) -> bool:
    return message.strip() == "!np"


def is_dj_plus_command(message: str) -> bool:
    return message.startswith("!dj+ ") and bool(message[5:].strip())


def is_yay_command(message: str) -> bool:
    return message.strip() == "!yay"


def is_boo_command(message: str) -> bool:
    return message.strip() == "!boo"


def extract_dj_command(message: str) -> DjCommand | None:
    raw_argument = message[5:].strip()

    match = YOUTUBE_ID_RE.search(raw_argument)
    if match is not None:
        return DjCommand(youtube_id=match.group(1))

    if BARE_YOUTUBE_ID_RE.fullmatch(raw_argument):
        return DjCommand(youtube_id=raw_argument)

    return None


def extract_search_query(message: str) -> str | None:
    if not message.startswith("!search "):
        return None

    query = message[8:].strip()
    if not query:
        return None

    return query


def parse_command(message: str) -> BotCommand | None:
    command: BotCommand | None = None

    if is_now_playing_command(message):
        command = NowPlayingCommand()
    elif is_dj_plus_command(message):
        command = extract_dj_command(message)
        if command is not None:
            return command
        command = InvalidYoutubeCommand()
    elif is_yay_command(message):
        command = YayCommand()
    elif is_boo_command(message):
        command = BooCommand()
    else:
        query = extract_search_query(message)
        if query is not None:
            command = SearchCommand(query=query)

    return command
