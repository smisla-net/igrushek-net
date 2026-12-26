import asyncio
import logging
import os
import signal
from urllib.parse import urlparse

from aiogram import Bot
from dotenv import load_dotenv

from app import db
from app.catalog import ALL
from app.telegram import Runtime, location

log = logging.getLogger("bot")


async def main():
    load_dotenv(".env")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    base = os.environ["MEDIA_BASE_URL"].rstrip("/")
    if urlparse(base).scheme != "https":
        raise ValueError("HTTPS media required")
    pool = await db.pool(os.environ["DATABASE_URL"])
    async with pool, Bot(os.environ["BOT_TOKEN"]) as bot, pool.acquire() as leader:
        if not await leader.fetchval("SELECT pg_try_advisory_lock($1::bigint)", bot.id):
            raise RuntimeError("Duplicate poller")
        leader.add_termination_listener(lambda _: stop.set())
        await db.setup(leader)
        if (await bot.get_webhook_info()).url:
            raise RuntimeError("Remove existing webhook before polling")
        await bot.set_my_settings(
            supports_inline_queries=True,
            inline_query_placeholder="Все игры · название для поиска",
            inline_feedback_share_denominator=1,
            needs_inline_query_location=False,
            can_read_all_group_messages=False,
        )
        me = await bot.get_me()
        app = Runtime(bot, pool, base)
        app.username = me.username
        http = await app.photos.server(app.health, int(os.getenv("PORT", "8080")))
        app.last_poll = loop.time()
        log.info("ready @%s  games=%d  inline=%s", me.username, len(ALL), me.supports_inline_queries)
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(app.poll()),
                    group.create_task(app.maintain()),
                    group.create_task(asyncio.to_thread(app.warm)),
                ]
                tasks.extend(group.create_task(app.worker()) for _ in range(5))
                await stop.wait()
                for task in tasks:
                    task.cancel()
        finally:
            await http.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - never expose credentials in startup logs
        log.error("startup/runtime failure %s at %s", type(exc).__name__, location(exc))
        raise SystemExit(1) from None
