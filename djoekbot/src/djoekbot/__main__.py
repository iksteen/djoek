from __future__ import annotations

import asyncio
import logging

from .bot import DjoekBot
from .config import parse_args


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = parse_args()
    bot = DjoekBot(config)
    asyncio.run(bot.run(bot.run_forever()))


if __name__ == "__main__":
    main()
