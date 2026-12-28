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
from app.delivery import emoji_delivery, media_worker
from app.delivery.telegram import WORKER_MODES, Runtime, location
from app.delivery.webhook import Webhook
from app.graphics import rendering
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
    extras = {
        "ru": (
            "Игровой клуб",
            "Игра дня",
            "Серия до трёх побед",
            "Турнир",
            "Быстрая игра",
            "Достижения",
            "Итоги недели",
            "Уведомления",
        ),
        "en": (
            "Game club",
            "Daily game",
            "First to three",
            "Tournament",
            "Quick match",
            "Achievements",
            "Weekly recap",
            "Notifications",
        ),
        "zh": ("游戏俱乐部", "今日游戏", "先赢三局", "锦标赛", "快速匹配", "成就", "周报", "通知"),
    }
    for code, labels in (
        ("", ("Home", "Games", "Results", "Settings", "Language", "How to play")),
        ("ru", ("Меню", "Каталог игр", "Результаты", "Настройки и новости", "Язык", "Как играть")),
        ("en", ("Home", "Games", "Results", "Settings and news", "Language", "How to play")),
        ("zh", ("主页", "游戏列表", "战绩", "设置和资讯", "语言", "玩法")),
    ):
        try:
            await bot.set_my_commands(
                [
                    BotCommand(command=k, description=v)
                    for k, v in zip(names, labels + extras[code or "en"], strict=True)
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
    split = mode == "webhook" and os.getenv("GAME_SPLIT_MEDIA", "1") != "0"
    if split:
        media_worker.prepare_imports(uploader=False)
    pool = await db.pool(os.environ["DATABASE_URL"])
    async with (
        pool,
        Bot(
            os.environ["BOT_TOKEN"],
            session=emoji_delivery.GameSession(limit=200 if mode == "webhook" else 100),
        ) as bot,
        pool.acquire() as leader,
        AsyncExitStack() as stack,
    ):
        if not await leader.fetchval("SELECT pg_try_advisory_lock($1::bigint)", bot.id):
            raise RuntimeError("Duplicate receiver")
        leader.add_termination_listener(lambda _: stop.set())
        await db.setup(leader)
        emoji_delivery.install(bot)
        if mode == "polling" and (await bot.get_webhook_info()).url:
            raise RuntimeError("Remove existing webhook before polling")
        await bot.set_my_settings(
            supports_inline_queries=True,
            inline_query_placeholder="🎲 Игры · Games · 游戏",
            inline_feedback_share_denominator=1,
            needs_inline_query_location=False,
            can_read_all_group_messages=False,
        )
        me = await bot.get_me()
        renderer = None if split else await stack.enter_async_context(aclosing(rendering.Renderer()))
        app = Runtime(bot, pool, base, renderer=renderer, webhook=mode == "webhook")
        app.username = me.username
        if split:
            await stack.enter_async_context(media_worker.start(app))
        await asyncio.to_thread(app.warm, await renderer.warm() if renderer else None)
        await stack.enter_async_context(app.monitor.watch(pool, "receiver"))
        hook = Webhook(app, base) if mode == "webhook" else None
        http = await app.photos.server(app.health, int(os.getenv("PORT", "8080")), hook=hook)
        try:
            if hook:
                app.replies = set()
                await hook.register()
            else:
                app.last_contact = loop.time()
            log.info("ready @%s games=%d transport=%s split=%s", me.username, len(ALL), mode, split)
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(hook.monitor() if hook else app.poll()),
                    group.create_task(app.turns.run(pool, app.deliver)),
                    group.create_task(app.maintain()),
                    group.create_task(commands(bot)),
                ]
                if not split:
                    tasks.extend(
                        [
                            group.create_task(app.uploader.run(bot.id)),
                            group.create_task(broadcast.worker(pool, bot)),
                            group.create_task(reminders.worker(pool, bot, renderer=renderer)),
                        ]
                    )
                    tasks.extend(group.create_task(lane.run(pool, app.deliver)) for lane in app.media)
                    tasks.extend(group.create_task(app.worker(inline_only=mode)) for mode in WORKER_MODES)
                await stop.wait()
                for task in tasks:
                    task.cancel()
        finally:
            if hook:
                hook.ready = False
            await http.cleanup()
            if hook and app.replies:
                _, pending = await asyncio.wait(app.replies, timeout=6)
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
