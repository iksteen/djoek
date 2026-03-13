from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from typing import cast

import dotenv

dotenv.load_dotenv()


def _env_flag(name: str, default: str | None = None) -> bool:
    value = os.getenv(name)
    if value is None:
        value = default
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_channels(values: list[str] | None) -> tuple[str, ...]:
    if not values:
        return ()

    channels: list[str] = []
    seen: set[str] = set()
    for value in values:
        for channel in value.split(","):
            normalized = channel.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            channels.append(normalized)
    return tuple(channels)


@dataclass(frozen=True)
class BotConfig:
    host: str
    port: int
    ssl: bool
    ssl_verify: bool
    djoek_url: str
    radio_url: str
    djoek_shared_secret: str
    djoek_audience: str
    djoek_issuer: str
    nickname: str
    realname: str
    username: str
    channels: tuple[str, ...]
    server_password: str | None
    nickserv_account: str | None
    nickserv_password: str | None
    nickserv_wait_seconds: float


def parse_args() -> BotConfig:
    env_channels = _parse_channels([os.getenv("DJOEKBOT_CHANNELS", "")])

    parser = argparse.ArgumentParser(description="IRC bot for djoek")
    parser.add_argument(
        "--host",
        default=os.getenv("DJOEKBOT_HOST"),
        required=os.getenv("DJOEKBOT_HOST") is None,
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("DJOEKBOT_PORT", "6697")),
    )
    parser.add_argument("--ssl", action="store_true", default=_env_flag("DJOEKBOT_SSL"))
    parser.add_argument("--no-ssl", action="store_false", dest="ssl")
    parser.add_argument(
        "--insecure",
        action="store_true",
        default=not _env_flag("DJOEKBOT_SSL_VERIFY", default="true"),
        help="Disable TLS certificate verification",
    )
    parser.add_argument(
        "--djoek-url",
        default=os.getenv("DJOEKBOT_DJOEK_URL"),
        required=os.getenv("DJOEKBOT_DJOEK_URL") is None,
    )
    parser.add_argument(
        "--djoek-shared-secret",
        default=os.getenv("DJOEKBOT_DJOEK_SHARED_SECRET"),
        required=os.getenv("DJOEKBOT_DJOEK_SHARED_SECRET") is None,
    )
    parser.add_argument(
        "--radio-url",
        default=os.getenv("DJOEKBOT_RADIO_URL"),
        required=os.getenv("DJOEKBOT_RADIO_URL") is None,
    )
    parser.add_argument(
        "--djoek-audience",
        default=os.getenv("DJOEKBOT_DJOEK_AUDIENCE"),
        required=os.getenv("DJOEKBOT_DJOEK_AUDIENCE") is None,
    )
    parser.add_argument(
        "--djoek-issuer",
        default=os.getenv("DJOEKBOT_DJOEK_ISSUER", "djoek-m2m"),
    )
    parser.add_argument(
        "--nickname",
        default=os.getenv("DJOEKBOT_NICKNAME"),
        required=os.getenv("DJOEKBOT_NICKNAME") is None,
    )
    parser.add_argument(
        "--realname",
        default=os.getenv("DJOEKBOT_REALNAME"),
    )
    parser.add_argument("--username", default=os.getenv("DJOEKBOT_USERNAME"))
    parser.add_argument(
        "--channel",
        dest="channels",
        action="append",
        default=None,
        help="IRC channel to join; repeat or use a comma-separated value for multiple channels",
    )
    parser.add_argument(
        "--server-password", default=os.getenv("DJOEKBOT_SERVER_PASSWORD")
    )
    parser.add_argument(
        "--nickserv-account", default=os.getenv("DJOEKBOT_NICKSERV_ACCOUNT")
    )
    parser.add_argument(
        "--nickserv-password", default=os.getenv("DJOEKBOT_NICKSERV_PASSWORD")
    )
    parser.add_argument(
        "--nickserv-wait-seconds",
        type=float,
        default=float(os.getenv("DJOEKBOT_NICKSERV_WAIT_SECONDS", "2.0")),
    )

    args = parser.parse_args()
    raw_channels = cast("list[str] | None", args.channels)
    channels = (
        _parse_channels(raw_channels) if raw_channels is not None else env_channels
    )
    if not channels:
        parser.error(
            "at least one channel must be provided via --channel or DJOEKBOT_CHANNELS"
        )
    realname = args.realname or args.nickname
    username = args.username or args.nickname

    return BotConfig(
        host=args.host,
        port=args.port,
        ssl=args.ssl,
        ssl_verify=not args.insecure,
        djoek_url=args.djoek_url.rstrip("/"),
        radio_url=args.radio_url,
        djoek_shared_secret=args.djoek_shared_secret,
        djoek_audience=args.djoek_audience,
        djoek_issuer=args.djoek_issuer,
        nickname=args.nickname,
        realname=realname,
        username=username,
        channels=channels,
        server_password=args.server_password,
        nickserv_account=args.nickserv_account,
        nickserv_password=args.nickserv_password,
        nickserv_wait_seconds=args.nickserv_wait_seconds,
    )
