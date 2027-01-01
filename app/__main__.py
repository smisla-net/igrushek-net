# SPDX-FileCopyrightText: paracosm17
# SPDX-License-Identifier: GPL-3.0-or-later

import asyncio
import logging
import os
import signal
from contextlib import AsyncExitStack, aclosing
from urllib.parse import urlparse

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats
from dotenv import load_dotenv

from app import db
from app.catalog import ALL
from app.club import reminders
from app.delivery import emoji_delivery, media_worker, mini_covers
from app.delivery.mirrors import Mirrors, credentials
from app.delivery.telegram import WORKER_MODES, Runtime, location
from app.delivery.webhook import Webhook, WebhookMux
from app.graphics import rendering
from app.locales.resources import read, source
from app.management import broadcast

log = logging.getLogger("bot")


async def commands(bot):
    names = (
        "start",
        "games",
        "profile",
        "settings",
        "language",
        "help",
        "club",
        "daily",
        "series",
        "party",
        "quick",
        "awards",
        "week",
        "alerts",
    )
    for code in ("", "ru", "en", "zh"):
        labels = read(code or "en", "commands")
        try:
            await bot.set_my_commands(
                [
                    BotCommand(
                        command=k,
                        description=labels["default_settings" if not code and k == "settings" else k],
                    )
                    for k in names
                ],
                scope=BotCommandScopeAllPrivateChats(),
                language_code=code or None,
                request_timeout=5,
            )
        except TelegramAPIError, TimeoutError:
            log.warning("command menu unavailable for locale %s", code)


async def main():
    load_dotenv(".env")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    base = os.environ["MEDIA_BASE_URL"].rstrip("/")
    url = urlparse(base)
    if url.scheme != "https" or not url.hostname or url.username or url.query or url.fragment:
        raise ValueError("HTTPS media required")
    mode = os.getenv("TELEGRAM_TRANSPORT", "polling")
    if mode not in ("polling", "webhook"):
        raise ValueError("Invalid Telegram transport")
    tokens = credentials()
    split = len(tokens) == 1 and mode == "webhook" and os.getenv("GAME_SPLIT_MEDIA", "1") != "0"
    if split:
        media_worker.prepare_imports(uploader=False)
    pool = await db.pool(os.environ["DATABASE_URL"])
    async with pool, pool.acquire() as leader, AsyncExitStack() as stack:
        bots = []
        for token in tokens:
            session = emoji_delivery.GameSession(limit=200 if mode == "webhook" else 100)
            bot = await stack.enter_async_context(Bot(token, session=session))
            if not await leader.fetchval("SELECT pg_try_advisory_lock($1::bigint)", bot.id):
                raise RuntimeError("Duplicate receiver")
            bots.append(bot)
        leader.add_termination_listener(lambda _: stop.set())
        await db.setup(leader)
        renderer = None if split else await stack.enter_async_context(aclosing(rendering.Renderer()))
        runtimes = []
        for index, bot in enumerate(bots):
            emoji_delivery.install(bot)
            if mode == "polling" and (await bot.get_webhook_info()).url:
                raise RuntimeError("Remove existing webhook before polling")
            await bot.set_my_settings(
                supports_inline_queries=True,
                inline_query_placeholder=source("commands.inline_placeholder"),
                inline_feedback_share_denominator=1,
                needs_inline_query_location=False,
                can_read_all_group_messages=False,
            )
            me = await bot.get_me()
            rt = Runtime(
                bot,
                pool,
                base,
                renderer=renderer,
                webhook=mode == "webhook",
                source_id=bot.id if index else 0,
            )
            rt.username = me.username
            runtimes.append(rt)
        app = runtimes[0]
        if split:
            await stack.enter_async_context(media_worker.start(app))
        await asyncio.to_thread(app.warm, await renderer.warm() if renderer else None)
        routes = Mirrors(runtimes) if len(runtimes) > 1 else None
        await stack.enter_async_context(app.monitor.watch(pool, "receiver"))
        hooks = [Webhook(rt, base) for rt in runtimes] if mode == "webhook" else []
        http = await app.photos.server(
            app.health, int(os.getenv("PORT", "8080")), hook=WebhookMux(hooks) if hooks else None
        )
        try:
            for hook in hooks:
                hook.runtime.replies = set()
                await hook.register()
            if not hooks:
                for rt in runtimes:
                    rt.last_contact = loop.time()
            log.info("ready bots=%d games=%d transport=%s split=%s", len(bots), len(ALL), mode, split)
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(app.turns.run(pool, app.deliver)),
                    group.create_task(app.maintain()),
                ]
                for index, rt in enumerate(runtimes):
                    tasks.append(group.create_task(hooks[index].monitor() if hooks else rt.poll()))
                    tasks.append(group.create_task(commands(rt.bot)))
                    if not split:
                        tasks.append(group.create_task(rt.uploader.run(rt.bot.id)))
                        tasks.append(group.create_task(mini_covers.maintain(rt)))
                if not split:
                    sender = routes or app.bot
                    tasks.append(group.create_task(broadcast.worker(pool, sender)))
                    tasks.append(group.create_task(reminders.worker(pool, sender, renderer=renderer)))
                    tasks.extend(group.create_task(lane.run(pool, app.deliver)) for lane in app.media)
                    tasks.extend(group.create_task(app.worker(inline_only=k)) for k in WORKER_MODES)
                await stop.wait()
                for task in tasks:
                    task.cancel()
        finally:
            for hook in hooks:
                hook.ready = False
            await http.cleanup()
            replies = [task for h in hooks for task in h.runtime.replies or ()]
            if replies:
                _, pending = await asyncio.wait(replies, timeout=6)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - never expose credentials in startup logs
        log.error("startup/runtime failure %s at %s", type(exc).__name__, location(exc))
        raise SystemExit(1) from None
