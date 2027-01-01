"""One Telegram client per identity, one shared game and notification queue."""

import os
from pathlib import Path

from aiogram.utils.token import extract_bot_id


def credentials():
    """Keep the original login stable. The first additional login is public."""
    original = os.environ["BOT_TOKEN"]
    location = os.getenv("BOT_TOKENS_FILE")
    path = Path(location or "/run/game-media/mirrors")
    extra = []
    if location or path.exists():
        if not path.is_file() or path.stat().st_mode & 0o007:
            raise ValueError("Use a private mirror file")
        extra = [s.strip() for s in path.read_text().splitlines() if s.strip()]
        if not extra:
            raise ValueError("Empty mirror configuration")
    tokens = [original, *extra]
    if len({extract_bot_id(t) for t in tokens}) != len(tokens):
        raise ValueError("Duplicate Telegram bot")
    return tokens


class Mirrors:
    def __init__(self, runtimes):
        self.by_id = {rt.source_id: rt for rt in runtimes}
        first, primary = self.by_id[0], runtimes[1] if len(runtimes) > 1 else runtimes[0]
        for rt in runtimes:
            rt.primary_username = primary.username
            rt.mirrors = self
            # Share scheduling and public URLs. Each bot retains its own
            # Telegram client, file ids, uploader, keyboard and update batches.
            rt.photos, rt.icons = first.photos, first.icons
            rt.turns, rt.media, rt.signal = first.turns, first.media, first.signal
            rt.order, rt.monitor = first.order, first.monitor

    async def destination(self, pool, item):
        target = item["target"]
        if target.startswith("m:"):
            board = item.get("position") or item
            source = board.get("bot_id")
            if source is None:
                source = await pool.fetchval("SELECT bot_id FROM matches WHERE id=$1", target[2:])
        else:
            source = (item.get("profile") or {}).get("bot_id")
            if source is None:
                source = await pool.fetchval("SELECT bot_id FROM profiles WHERE uid=$1", int(target[2:]))
        return self.by_id.get(source)


def recipient(bot, source):
    if isinstance(bot, Mirrors):
        rt = bot.by_id.get(source)
        return rt.bot if rt else None
    return bot if source == 0 else None
