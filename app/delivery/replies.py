"""Short-lived callback answers, private popups and inline search results."""

import asyncio
import logging
import time
from html import escape
from typing import TYPE_CHECKING

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
)
from aiogram.types import BufferedInputFile, EphemeralMessageParameters

from app.delivery import mini_covers
from app.graphics import rendering
from app.locales import msg
from app.play import ui

if TYPE_CHECKING:
    from .telegram import Runtime

log = logging.getLogger("bot")

MAX_REPLIES = 320
HEADER_RETRY_TTL = 15


async def answer(rt: Runtime, cb, text="", alert=False):
    # Queue small callback answers separately so a burst cannot consume
    # every HTTP connection or hold open the next long-poll batch.
    async with rt.answer_slots:
        await _answer(rt, cb, text, alert)


async def _answer(rt: Runtime, cb, text, alert):
    if isinstance(text, ui.PrivateMap):
        try:
            with rendering.capture(rt.renderer):
                data = await asyncio.to_thread(text.render)
            data = await rendering.resolve(data, rt.renderer)
            await rt.bot.send_photo(
                chat_id=None,
                photo=BufferedInputFile(data, filename=f"{text.game}.jpg"),
                caption=text.caption,
                protect_content=True,
                ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                request_timeout=6,
            )
            text, alert = text.map_hint, False
        except TelegramAPIError:
            text, alert = text.fallback, True
    if len(text.encode("utf-16-le")) > 390:
        rules = (cb.data or "").startswith(("r:", "hr:")) or (cb.data or "").endswith(":!rules")
        heading = msg("ui.game_rules") if rules else msg("ui.only_you")
        try:
            await rt.bot.send_message(
                chat_id=None,
                protect_content=True,
                text=f"<b>{heading}</b>\n\n" + escape(text),
                parse_mode="HTML",
                ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                request_timeout=4,
            )
            text = msg("ui.only_you_can_see_the") if rules else msg("ui.only_you_can_see_the_2")
            alert = False
        except TelegramAPIError:
            short = text.encode("utf-16-le")[:310].decode("utf-16-le", "ignore")
            text = short + (msg("ui.full_rules_in_the_catalog") if rules else "…")
    await rt.bot.answer_callback_query(
        cb.id, text=text[:195] or None, show_alert=alert, request_timeout=5
    )


async def tap_reply(rt: Runtime, cb, text, alert, webhook):
    # Telegram can consume a short callback answer directly in the HTTP
    # acknowledgement. Durable board edits still use the verified outbox.
    if webhook and isinstance(text, str) and len(text.encode("utf-16-le")) <= 390:
        return {
            "method": "answerCallbackQuery",
            "callback_query_id": cb.id,
            "text": text,
            "show_alert": alert,
        }
    await respond(rt, rt.answer(cb, text, alert))


async def send_results(rt: Runtime, query_id, results, ttl, started):
    ready = time.monotonic()
    invitations = mini_covers.invitations(results, rt.mini_covers)
    options = {"next_offset": results.next_offset} if hasattr(results, "next_offset") else {}
    # Keep the normal catalogue TTL on a text-only installation. While headers
    # are still uploading, do not pin an incomplete list for ten minutes.
    if (
        ttl
        and (rt.mini_covers or rt.outbound or rt.uploader.connected.is_set())
        and any(
            isinstance(getattr(row, "input_message_content", None), ui.MiniInvitation)
            for row in invitations
        )
    ):
        ttl = min(ttl, HEADER_RETRY_TTL)
    try:
        await rt.bot.answer_inline_query(
            query_id, invitations, cache_time=ttl, is_personal=True, request_timeout=6, **options
        )
    except TelegramBadRequest as exc:
        problem = exc.message.lower().replace("_", " ")
        if invitations is results or "query is too old" in problem or "query id invalid" in problem:
            raise
        if "file reference" in problem or "file id" in problem:
            mini_covers.reject_invitations(rt, invitations)
        # Retry this search once with the very same invitation IDs and buttons.
        await rt.bot.answer_inline_query(
            query_id,
            results,
            cache_time=min(ttl, HEADER_RETRY_TTL),
            is_personal=True,
            request_timeout=6,
            **options,
        )
    if ttl:
        log.info(
            "catalog results=%d prepare=%.3fs api=%.3fs",
            len(results),
            ready - started,
            time.monotonic() - ready,
        )


async def respond(rt: Runtime, request):
    """Don't hold the player's lock or the next poll on ephemeral Bot API replies."""
    pending = rt.replies
    if pending is None or len(pending) >= MAX_REPLIES:
        await request
        return

    def completed(task):
        pending.discard(task)
        if not task.cancelled() and (exc := task.exception()):
            log.info("ephemeral Telegram event %s", type(exc).__name__)

    task = asyncio.ensure_future(request)
    pending.add(task)
    task.add_done_callback(completed)
