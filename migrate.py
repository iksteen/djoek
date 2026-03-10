import asyncio
from pathlib import Path
from typing import Any, cast

import peewee
from mutagen._file import File, FileType
from psycopg2.errors import UndefinedColumn, UndefinedTable
from psycopg2.extensions import parse_dsn

from djoek import settings
from djoek.models import Song, User, database
from djoek.mpdclient import MPDClient


def migrate_extension() -> None:
    database.execute_sql(
        """
        ALTER TABLE song ADD COLUMN extension TEXT;
        UPDATE song SET extension = '.m4a';
        ALTER TABLE song ALTER COLUMN extension SET NOT NULL;
        """
    )

    for song in Song.select(Song.id, Song.external_id, Song.extension):
        old_path = Path(settings.MUSIC_DIR) / f"{song.id}{song.extension}"
        new_path = Path(settings.MUSIC_DIR) / song.filename
        if old_path.exists():
            if not new_path.exists():
                old_path.rename(new_path)
            else:
                old_path.unlink()

    async def update() -> None:
        async with MPDClient(settings.MPD_HOST) as client:
            await client.execute("update")

    asyncio.run(update())


def migrate_preview_url() -> None:
    database.execute_sql(
        """
        ALTER TABLE song ADD COLUMN preview_url TEXT;
        UPDATE song
            SET preview_url = 'http://youtu.be/' || SPLIT_PART(external_id, ':', 2)
            WHERE SPLIT_PART(external_id, ':', 1) = 'youtube';
        """
    )


def migrate_duration() -> None:
    def require_file_info(file: FileType | None, path: Path) -> FileType:
        if file is None:
            msg = f"Unsupported media file: {path}"
            raise ValueError(msg)
        if file.info is None:
            msg = f"Missing media info: {path}"
            raise ValueError(msg)
        return file

    database.execute_sql(
        """
        ALTER TABLE song ADD COLUMN duration NUMERIC(10, 5)
        """
    )
    for song in Song.select(Song.id, Song.external_id, Song.extension):
        path = Path(settings.MUSIC_DIR) / song.filename
        try:
            m = require_file_info(File(path), path)
            info = cast("Any", m.info)
            song.duration = info.length
            song.save(only={"duration"})
        except Exception as e:
            print(f"Skipping {song.title} ({e})")


def table_exists(table_name: str) -> bool:
    try:
        database.execute_sql(f'SELECT 1 FROM "{table_name}"')
    except peewee.ProgrammingError as e:
        if isinstance(e.orig, UndefinedTable):
            database.rollback()
            return False
        raise
    return True


def column_exists(column_name: str) -> bool:
    try:
        database.execute_sql(f'SELECT "{column_name}" FROM song;')
    except peewee.ProgrammingError as e:
        if isinstance(e.orig, UndefinedColumn):
            database.rollback()
            return False
        raise
    return True


def migrate_submitter() -> None:
    database.execute_sql(
        """
        ALTER TABLE song ADD COLUMN user_id INTEGER REFERENCES "user"(id) ON DELETE SET NULL;
        """
    )


def migrate_rating() -> None:
    database.execute_sql(
        """
        ALTER TABLE song ADD COLUMN upvotes INTEGER DEFAULT 0;
        ALTER TABLE song ADD COLUMN downvotes INTEGER DEFAULT 0;
        UPDATE song SET upvotes = 0, downvotes = 0;
        ALTER TABLE song ALTER COLUMN upvotes SET NOT NULL;
        ALTER TABLE song ALTER COLUMN downvotes SET NOT NULL;
        """
    )


if __name__ == "__main__":
    db_config = parse_dsn(settings.DB_URI)
    database.init(db_config.pop("dbname"), **db_config)

    if not table_exists("user"):
        database.create_tables([User])

    if not table_exists("song"):
        database.create_tables([Song])

    if not column_exists("extension"):
        migrate_extension()

    if not column_exists("preview_url"):
        migrate_preview_url()

    if not column_exists("duration"):
        migrate_duration()

    if not column_exists("user_id"):
        migrate_submitter()

    if not column_exists("upvotes"):
        migrate_rating()
