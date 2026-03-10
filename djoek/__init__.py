import http.cookies
import logging
import re
from pathlib import Path
from typing import no_type_check

from starlette.staticfiles import StaticFiles

from djoek import settings
from djoek.api import app
from djoek.models import setup_manager, shutdown_manager
from djoek.player import setup_player, shutdown_player

logger = logging.getLogger(__name__)


@no_type_check
def fix_cookies() -> None:
    cookies_module = vars(http.cookies)
    legal_chars = cookies_module["_LegalChars"]
    for c in "@{}":
        if c not in legal_chars:
            legal_chars += c
            cookies_module["_LegalChars"] = legal_chars
            cookies_module["_is_legal_key"] = re.compile(
                f"[{re.escape(legal_chars)}]+"
            ).fullmatch


@app.on_event("startup")
async def on_startup() -> None:
    fix_cookies()
    await setup_manager(app)
    await setup_player(app)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    await shutdown_player(app)
    await shutdown_manager(app)


if settings.SERVE_PLAYER:
    player_path = Path(__file__).resolve().parent.parent / "player"
    app.mount("/player", StaticFiles(directory=player_path), name="player")
