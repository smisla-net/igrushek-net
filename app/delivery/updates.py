"""Order incoming updates, persist each action once, and acknowledge committed turns."""

import asyncio
import logging
import time
from collections import OrderedDict
from contextlib import suppress
from datetime import datetime
from typing import TYPE_CHECKING

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramConflictError,
)

from app import db
from app.clock import MSK
from app.delivery.turn_queue import DIRECT_BOARDS
from app.locales import msg, using
from app.management import audience
from app.model import Invalid
from app.play import mini, service

from . import replies

if TYPE_CHECKING:
    from .telegram import Runtime

log = logging.getLogger("bot")

ALLOWED = ["callback_query", "inline_query", "chosen_inline_result", "message", "my_chat_member"]


# Invitations are scoped to their creator and remain valid for 72 hours.
CATALOG_TTL = 600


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


def location(exc):
    trace = exc.__traceback__
    if not trace:
        return "?"
    while trace.tb_next:
        trace = trace.tb_next
    return f"{trace.tb_frame.f_code.co_name}:{trace.tb_lineno}"


async def event(rt: Runtime, u, *, webhook=False):
    if membership := getattr(u, "my_chat_member", None):
        if membership.chat.type == "private" and membership.new_chat_member.status == "kicked":
            async with rt.order[membership.chat.id % len(rt.order)]:
                await rt.pool.execute(
                    "UPDATE profiles SET can_message=false,news=false,turn_alerts=false,weekly=false,challenges=false,card_notice=NULL WHERE uid=$1 AND bot_id=$2",
                    membership.chat.id,
                    rt.source_id,
                )
        return
    event = u.callback_query or u.chosen_inline_result or u.message or u.inline_query
    if not event or not event.from_user:
        return
    # Keep fast sequences of typed letters ordered within a polling batch.
    capacity = rt.move_capacity if webhook and u.callback_query else rt.capacity
    async with rt.order[event.from_user.id % len(rt.order)], capacity:
        try:
            if webhook:
                return await rt.act(u, webhook=True)
            await rt.act(u)
        except TelegramAPIError as exc:
            log.info("ephemeral Telegram event %s", type(exc).__name__)
        except TimeoutError, OSError:
            raise
        except Exception as exc:
            # Don't log raw updates, party words, tokens or signed links.
            from asyncpg import InterfaceError, PostgresError

            if webhook or isinstance(exc, (PostgresError, InterfaceError)):
                raise
            log.error("update %s failed %s at %s", u.update_id, type(exc).__name__, location(exc))
            if u.callback_query:
                with suppress(TelegramAPIError):
                    await rt.answer(u.callback_query, msg("ui.could_not_make_that_move"), True)


async def poll(rt: Runtime):
    rt.replies = set()
    try:
        await _poll(rt)
    finally:
        pending, rt.replies = rt.replies, None
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


async def _poll(rt: Runtime):
    offset = None
    delay = 1
    while True:
        try:
            batch = await rt.bot.get_updates(
                offset=offset, timeout=24, allowed_updates=ALLOWED, request_timeout=36
            )
            rt.last_contact = time.monotonic()
            if batch:
                # Process all durable mutations before acknowledging the batch to Telegram.
                result = await asyncio.gather(*(rt.event(u) for u in batch), return_exceptions=True)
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


def _selection(message):
    markup = message.reply_markup
    if not markup or len(markup.inline_keyboard) != 1 or len(markup.inline_keyboard[0]) != 1:
        return None
    data = markup.inline_keyboard[0][0].callback_data
    return data if data and service.picker.CHOICE.fullmatch(data) else None


async def act(rt: Runtime, u, *, webhook=False):
    cb = u.callback_query
    if cb and (data := mini.callback_data(cb.data)) != cb.data:
        # Normalize before scheduling so reads, sync and rule alerts keep their normal routes.
        cb = cb.model_copy(update={"data": data})
        u = u.model_copy(update={"callback_query": cb})
    message = u.message
    chosen = u.chosen_inline_result
    if message and (
        message.chat.type != "private"
        or message.from_user is None
        or message.from_user.id != message.chat.id
        or message.via_bot
        and (message.via_bot.id != rt.bot.id or not _selection(message))
        or not message.text
    ):
        return
    payload = cb or chosen or message or u.inline_query
    if not payload or payload.from_user.is_bot:
        return
    uid = payload.from_user.id
    gate = rt.lookup_gate if u.inline_query else rt.gate
    if not gate.accepts(uid) and not chosen:
        if cb:
            # The limiter runs before any profile lookup. Use Telegram's locale
            # without adding a database read to each rejected tap.
            with using(cb.from_user.language_code):
                return await replies.tap_reply(rt, cb, msg("ui.slow_down_for_a_moment"), False, webhook)
        return
    if cb and cb.inline_message_id and (cb.data or "").startswith("g:") and rt.pool is not None:
        rt.turns.tap(time.monotonic())
        result = await rt.intake.submit(u) if webhook else None
        if result is None:
            # Never wait for Telegram while holding the user or match lock.
            async with rt.pool.acquire() as conn, conn.transaction():
                lang, blocked = await audience.visit(
                    conn, cb.from_user, service.player_name(cb.from_user)
                )
                with using(lang):
                    outcome = None if blocked else await mutate(conn, u)
        else:
            lang, blocked, outcome = result
        with using(lang):
            if blocked:
                return await replies.tap_reply(rt, cb, msg("play.access_restricted"), True, webhook)
            elif outcome is not None:
                return await committed(rt, u, *outcome, webhook=webhook)
        return
    lang, blocked = (
        await audience.visit(rt.pool, payload.from_user, service.player_name(payload.from_user))
        if rt.pool is not None
        else ("ru", False)
    )
    with using(lang):
        if blocked:
            if cb:
                if cb.data == "news:stop":
                    await rt.pool.execute("UPDATE profiles SET news=false WHERE uid=$1", uid)
                return await replies.tap_reply(rt, cb, msg("play.access_restricted"), True, webhook)
            elif u.inline_query:
                await rt.bot.answer_inline_query(u.inline_query.id, [], cache_time=0, is_personal=True)
            return
        await process(rt, u)


async def process(rt: Runtime, u):
    if u.inline_query:
        started = time.monotonic()
        now = datetime.now(MSK)
        results = await service.inline(rt.pool, u.inline_query, rt.icons)
        # A catalogue entry is personal and reusable across separate inline message IDs.
        midnight = 86400 - now.hour * 3600 - now.minute * 60 - now.second
        ttl = min(CATALOG_TTL, midnight - 1) if results and results[0].id.startswith("j:") else 0
        await replies.respond(rt, replies.send_results(rt, u.inline_query.id, results, ttl, started))
        return
    async with rt.pool.acquire() as conn, conn.transaction():
        outcome = await mutate(conn, u)
    if outcome is not None:
        await committed(rt, u, *outcome)


async def mutate(conn, u):
    cb, message, chosen = u.callback_query, u.message, u.chosen_inline_result
    text, alert = "", False
    fresh = await conn.fetchval(
        "INSERT INTO receipts(id,bot_id) VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING id",
        u.update_id,
        db.source_bot.get(),
    )
    if fresh is None:
        return
    try:
        async with conn.transaction():
            # A private interaction selects the return address. Never reuse
            # Telegram screen ids or unfinished admin input across accounts.
            private = (
                cb
                and cb.message
                and cb.message.chat.type == "private"
                and cb.message.chat.id == cb.from_user.id
            )
            if (message and not message.via_bot) or (private and cb.data != "news:stop"):
                user = (message or cb).from_user
                switched = await conn.fetchval(
                    """UPDATE profiles SET bot_id=$2, screen=NULL, screen_protected=false,
                       screen_rich=false, card_notice=NULL, page='home', trail='{}',
                       settings_locale=NULL, layout_preview=NULL
                       WHERE uid=$1 AND bot_id<>$2 RETURNING true""",
                    user.id,
                    db.source_bot.get(),
                )
                if switched and cb:
                    await service.navigate(conn, user, "home")
                    return "", False
            if cb:
                text, alert = await service.callback(conn, cb)
            elif chosen:
                await service.chosen(conn, chosen)
            elif message and message.via_bot:
                await service.picker.choose(conn, message.from_user, _selection(message))
            elif message:
                await service.private_message(conn, message)
    except Invalid as e:
        text, alert = str(e), True
    return text, alert


async def committed(rt: Runtime, u, text, alert, *, webhook=False):
    cb, message = u.callback_query, u.message
    inline = cb and cb.inline_message_id
    reset = bool(inline and (cb.data or "").endswith(":!sync") and not alert)
    busy = bool(inline and (rt.turns.active >= DIRECT_BOARDS or time.monotonic() < rt.turns.head_start))
    rt.turns.changed.set()
    if rt.outbound:
        rt.outbound("commit", inline, reset, busy)
    else:
        rt.notify_media(inline, reset, busy)
    if cb:
        return await replies.tap_reply(rt, cb, text, alert, webhook)
    if message:
        # Only user-entered text addressed to this bot, never shared chats.
        with suppress(TelegramAPIError):
            await replies.respond(
                rt, rt.bot.delete_message(message.chat.id, message.message_id, request_timeout=6)
            )
