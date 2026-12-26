"""aiogram transport: one polling leader, independent render/delivery workers."""

import asyncio
import logging
import time
from collections import OrderedDict
from contextlib import suppress
from html import escape

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramConflictError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import BufferedInputFile, EphemeralMessageParameters, InputMediaPhoto
from aiohttp import web

from app import db, picture, service, ui
from app.catalog import ALL
from app.media import Photos
from app.model import Invalid

log = logging.getLogger("bot")
ALLOWED = ["callback_query", "inline_query", "chosen_inline_result", "message"]


class Limiter:
    """Short sliding intake window. PostgreSQL remains authoritative for turns."""

    def __init__(self):
        self.users = OrderedDict()

    def accepts(self, uid):
        now = time.monotonic()
        ts, credit = self.users.pop(uid, (now, 14))
        credit = min(14, credit + (now - ts) * 5)
        self.users[uid] = (now, credit - 1 if credit >= 1 else credit)
        if len(self.users) > 20000:
            self.users.popitem(last=False)
        return credit >= 1


class Runtime:
    def __init__(self, bot: Bot, pool, base):
        self.bot, self.pool = bot, pool
        self.photos = Photos(base)
        self.username = ""
        self.icons = {}
        self.file_ids = OrderedDict()
        self.signal = asyncio.Event()
        self.last_poll = 0
        self.next_write = 0
        self.gate = Limiter()
        self.lookup_gate = Limiter()
        self.capacity = asyncio.Semaphore(16)
        self.order = [asyncio.Lock() for _ in range(256)]
        self.blocked = 0

    def warm(self):
        self.icons = {game.key: picture.thumb(game.icon) for game in ALL}

    async def health(self, req):
        if time.monotonic() - self.last_poll > 85:
            raise web.HTTPServiceUnavailable()
        await asyncio.wait_for(self.pool.fetchval("SELECT 1"), 2)
        return web.json_response({"ok": True, "catalog": len(ALL)})

    async def answer(self, cb, text="", alert=False):
        if isinstance(text, ui.PrivateMap):
            try:
                data = await asyncio.to_thread(text.render)
                await self.bot.send_photo(
                    chat_id=None,
                    photo=BufferedInputFile(data, filename="fleet.jpg"),
                    caption="🔒 Только для вас  ·  Ваша расстановка",
                    protect_content=True,
                    ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                    request_timeout=6,
                )
                text, alert = "", False
            except TelegramAPIError:
                text, alert = text.fallback, True
        if len(text.encode("utf-16-le")) > 390:
            try:
                await self.bot.send_message(
                    chat_id=None,
                    text="📖 <b>Правила игры</b>\n\n" + escape(text),
                    parse_mode="HTML",
                    ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                    request_timeout=4,
                )
                text, alert = "", False
            except TelegramAPIError:
                text = text[:156] + "… Полные правила в каталоге бота."
        await self.bot.answer_callback_query(
            cb.id, text=text[:195] or None, show_alert=alert, request_timeout=5
        )

    async def act(self, u):
        cb = u.callback_query
        msg = u.message
        chosen = u.chosen_inline_result
        if msg and (
            msg.chat.type != "private"
            or msg.from_user is None
            or msg.from_user.id != msg.chat.id
            or msg.via_bot
            or not msg.text
        ):
            return
        payload = cb or chosen or msg or u.inline_query
        if not payload or payload.from_user.is_bot:
            return
        uid = payload.from_user.id
        gate = self.lookup_gate if u.inline_query else self.gate
        if not gate.accepts(uid) and not chosen:
            if cb:
                await self.answer(cb, "Секунду, слишком быстро.")
            return
        if u.inline_query:
            thumbs = {k: self.photos.put(v, icon=k) for k, v in self.icons.items()}
            results = await service.inline(self.pool, u.inline_query, thumbs)
            # A catalogue entry is personal and reusable across separate inline message IDs.
            ttl = 25 if results and results[0].id.startswith("j:") else 0
            await self.bot.answer_inline_query(
                u.inline_query.id, results, cache_time=ttl, is_personal=True, request_timeout=6
            )
            return
        text, alert = "", False
        async with self.pool.acquire() as conn, conn.transaction():
            fresh = await conn.fetchval(
                "INSERT INTO receipts(id) VALUES($1) ON CONFLICT DO NOTHING RETURNING id", u.update_id
            )
            if fresh is None:
                return
            try:
                async with conn.transaction():
                    if cb:
                        text, alert = await service.callback(conn, cb)
                    elif chosen:
                        await service.chosen(conn, chosen)
                    elif msg:
                        await service.private_message(conn, msg)
            except Invalid as e:
                text, alert = str(e), True
        self.signal.set()
        if cb:
            await self.answer(cb, text, alert)
        if msg:
            # Only user-entered text addressed to this bot, never shared chats.
            with suppress(TelegramAPIError):
                await self.bot.delete_message(msg.chat.id, msg.message_id, request_timeout=6)

    async def event(self, u):
        event = u.callback_query or u.chosen_inline_result or u.message or u.inline_query
        if not event or not event.from_user:
            return
        # Keep fast sequences of typed letters ordered within a polling batch.
        async with self.order[event.from_user.id % len(self.order)], self.capacity:
            try:
                await self.act(u)
            except TelegramAPIError as exc:
                log.info("ephemeral Telegram event %s", type(exc).__name__)
            except TimeoutError, OSError:
                raise
            except Exception as exc:
                # Don't log raw updates, party words, tokens or signed links.
                from asyncpg import InterfaceError, PostgresError

                if isinstance(exc, (PostgresError, InterfaceError)):
                    raise
                log.error("update %s failed %s at %s", u.update_id, type(exc).__name__, location(exc))
                if u.callback_query:
                    with suppress(TelegramAPIError):
                        await self.answer(
                            u.callback_query, "Не удалось выполнить ход. Попробуйте ещё раз.", True
                        )

    async def poll(self):
        offset = None
        delay = 1
        while True:
            try:
                batch = await self.bot.get_updates(
                    offset=offset, timeout=24, allowed_updates=ALLOWED, request_timeout=36
                )
                self.last_poll = time.monotonic()
                if batch:
                    # Process all durable mutations before acknowledging the batch to Telegram.
                    result = await asyncio.gather(*(self.event(u) for u in batch), return_exceptions=True)
                    for ex in result:
                        if isinstance(ex, BaseException):
                            raise ex
                    offset = batch[-1].update_id + 1
                delay = 1
            except TelegramConflictError:
                raise RuntimeError("Another Telegram poller is active") from None
            except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
                log.warning("poll %s at %s", type(exc).__name__, location(exc))
                await asyncio.sleep(max(delay, getattr(exc, "retry_after", 0)))
                delay = min(25, delay * 2)

    async def screen(self, target):
        prefix, key = target.split(":", 1)
        if prefix == "m":
            m = await db.game_by_id(self.pool, key)
            if not m:
                return
            started = time.monotonic()
            page = await asyncio.to_thread(ui.match_screen, m)
            data = self.photos.put(page.image)
            media = InputMediaPhoto(media=data, caption=page.text, parse_mode="HTML")
            rendered = time.monotonic()
            await self.bot.edit_message_media(
                media=media,
                inline_message_id=m["inline_id"],
                reply_markup=page.keyboard,
                request_timeout=16,
            )
            sent = time.monotonic()
            if sent - started >= 3:
                log.warning(
                    "slow inline edit render=%.2fs api=%.2fs",
                    rendered - started,
                    sent - rendered,
                )
            return
        uid = int(key)
        p = await self.pool.fetchrow("SELECT * FROM profiles WHERE uid=$1", uid)
        if not p:
            return
        page = None
        if p["page"].startswith("play."):
            m = await db.game_by_id(self.pool, p["page"][5:])
            if m and m["users"][0] == uid:
                page = await asyncio.to_thread(ui.match_screen, m)
        if p["page"] == "stats" or p["page"].startswith("stats."):
            from app.stats import profile

            page = await profile(self.pool, uid, p["page"])
        if page is None:
            page = await asyncio.to_thread(ui.menu, dict(p), self.username)

        def upload():
            return BufferedInputFile(page.image, filename="game.jpg")

        image = self.file_ids.get(page.cache_key) or upload()
        result = None
        if p["screen"]:
            try:
                result = await self.bot.edit_message_media(
                    chat_id=uid,
                    message_id=p["screen"],
                    media=InputMediaPhoto(media=image, caption=page.text, parse_mode="HTML"),
                    reply_markup=page.keyboard,
                    request_timeout=16,
                )
            except TelegramBadRequest as exc:
                info = exc.message.lower()
                if not any(s in info for s in ("not found", "can't be edited", "message_id_invalid")):
                    raise
        if not result:
            result = await self.bot.send_photo(
                chat_id=uid,
                photo=self.file_ids.get(page.cache_key) or upload(),
                caption=page.text,
                parse_mode="HTML",
                reply_markup=page.keyboard,
                request_timeout=16,
            )
            await self.pool.execute("UPDATE profiles SET screen=$2 WHERE uid=$1", uid, result.message_id)
        if page.cache_key and getattr(result, "photo", None):
            self.file_ids[page.cache_key] = result.photo[-1].file_id
            if len(self.file_ids) > 140:
                self.file_ids.popitem(last=False)

    async def deliver(self, item):
        target = item["target"]
        retry = None
        when = max(time.monotonic(), self.next_write, self.blocked)
        self.next_write = when + 1 / 23
        await asyncio.sleep(max(0, when - time.monotonic()))
        try:
            await asyncio.wait_for(self.screen(target), 35)
        except TelegramRetryAfter as e:
            retry = e.retry_after + 1
            log.warning("delivery rate limited type=%s retry=%ds", target[:1], retry)
            self.blocked = max(self.blocked, time.monotonic() + min(retry, 8))
        except TelegramForbiddenError:
            pass
        except TelegramBadRequest as e:
            info = e.message.lower()
            if "not modified" not in info and "message is not modified" not in info:
                kind = next(
                    (
                        s
                        for s in (
                            "failed to get http",
                            "wrong type",
                            "invalid",
                            "not found",
                            "parse",
                            "can't be edited",
                            "url",
                            "too long",
                        )
                        if s in info
                    ),
                    "unknown",
                )
                log.warning("screen rejected %s reason=%s try=%d", target[:1], kind, item["tries"])
                if item["tries"] < 3 and "not found" not in info:
                    retry = 2 ** item["tries"]
        except TelegramNetworkError, TimeoutError:
            retry = min(40, 2 ** min(6, item["tries"]))
            log.warning("delivery network timeout type=%s retry=%ds", target[:1], retry)
        except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
            log.error("screen %s error %s at %s", target[:1], type(exc).__name__, location(exc))
            if item["tries"] < 5:
                retry = 3 + item["tries"] * 4
        await db.finish(self.pool, item, retry)

    async def worker(self):
        while True:
            try:
                self.signal.clear()
                item = await db.claim(self.pool)
                if item:
                    await self.deliver(item)
                else:
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.signal.wait(), 1.4)
            except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
                log.error("delivery %s", type(exc).__name__)
                await asyncio.sleep(2)

    async def maintain(self):
        while True:
            await db.cleanup(self.pool)
            await asyncio.sleep(1800)


def location(exc):
    trace = exc.__traceback__
    if not trace:
        return "?"
    while trace.tb_next:
        trace = trace.tb_next
    return f"{trace.tb_frame.f_code.co_name}:{trace.tb_lineno}"
