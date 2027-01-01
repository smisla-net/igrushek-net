"""Render and replace private dashboards, checking membership before drawing a secret hand."""

import asyncio
import logging
import time
from collections import OrderedDict
from contextlib import suppress
from hashlib import sha256
from secrets import randbelow
from typing import TYPE_CHECKING

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
)
from aiogram.types import BufferedInputFile, InputMediaPhoto

from app import db
from app.club import reminders
from app.delivery.turn_queue import DIRECT_BOARDS
from app.graphics import brand, picture, rendering
from app.locales import language, msg, using
from app.management import admin, audience
from app.play import layout_preview, layouts, mini, personal, rooms, ui

from . import mini_covers, replies
from .inline_board import OPEN_FIELDS, match_variant

if TYPE_CHECKING:
    from .telegram import Runtime

log = logging.getLogger("bot")


class BannerChoices:
    """Keep retries stable and avoid repeating the last pose when revisiting a menu."""

    def __init__(self):
        self.recent = OrderedDict()

    def choose(self, uid, profile):
        page = profile["page"]
        if page.startswith(("room.", "entry.", "hand.", "play.")):
            return match_variant(page.split(".")[1])
        key = uid, page
        revision = profile.get("updated")
        previous = self.recent.pop(key, None)
        if previous is None:
            value = randbelow(brand.VARIANT_COUNT)
        elif previous[0] == revision:
            value = previous[1]
        else:
            value = (previous[1] + 1 + randbelow(brand.VARIANT_COUNT - 1)) % brand.VARIANT_COUNT
        self.recent[key] = revision, value
        if len(self.recent) > 8192:
            self.recent.popitem(last=False)
        return value


async def show(rt: Runtime, key, *, snapshot, queued_s):
    uid = int(key)
    if snapshot and snapshot.get("profile") and snapshot.get("position"):
        p = dict(
            snapshot["profile"],
            lang=snapshot["lang"],
            preference=snapshot["preference"],
            blocked=snapshot["blocked"],
            position=dict(snapshot["position"]),
        )
        if p["uid"] != uid or p["page"] != "hand." + p["position"]["id"]:
            raise ValueError("wrong hand target")
    else:
        p = await rt.pool.fetchrow(
            """SELECT p.*,u.preference,coalesce(u.preference,
               CASE WHEN p.page IN ('settings','language','layout')
                    OR split_part(p.page,'.',1) IN ('look','demo','recommend','confirmview')
                    THEN p.settings_locale END,
               u.telegram_lang,'ru') AS lang,u.blocked
           FROM profiles p LEFT JOIN bot_users u USING(uid) WHERE p.uid=$1""",
            uid,
        )
    if not p or not p["can_message"] or p.get("bot_id", 0) != rt.source_id:
        return
    if p["blocked"] and not audience.admin(uid):
        return
    with using(p["lang"]):
        await rt.panel(uid, p, queued_s=queued_s)


async def panel(rt: Runtime, uid, p, *, queued_s=0.0):
    token = brand.variant.set(rt.banners.choose(uid, p))
    try:
        started = time.monotonic()
        delivery = await _render_panel(rt, uid, p)
        if delivery is not None:
            sending, accepted = delivery
            elapsed = accepted - started
            rt.monitor.timing("hand_prepare", sending - started)
            rt.monitor.timing("hand_api", accepted - sending)
            rt.monitor.timing("hand", queued_s + elapsed)
            log.info(
                "private hand=%.3fs cycle_ms=%d queue_ms=%d prepare_ms=%d api_ms=%d",
                elapsed,
                round(1000 * (queued_s + elapsed)),
                round(1000 * queued_s),
                round(1000 * (sending - started)),
                round(1000 * (accepted - sending)),
            )
    finally:
        brand.variant.reset(token)


async def panel_page(rt: Runtime, uid, p):
    page = await rooms.panel(rt.pool, p, rt.username)
    sensitive = p["page"].startswith(("room.", "entry."))
    if p["page"] == "alerts":
        page = await asyncio.to_thread(reminders.screen, p)
    if p["page"] == "settings":
        page = await asyncio.to_thread(audience.settings, p)
    if p["page"] == "language":
        page = await asyncio.to_thread(audience.language_menu, p)
    if p["page"] == "layout":
        page = await asyncio.to_thread(audience.layout, p)
    if p["page"].startswith(layouts.PAGES):
        if p["page"].startswith("demo.") and p.get("layout_preview"):
            page = await asyncio.to_thread(layout_preview.screen, p)
        elif p["page"].startswith("look.") or audience.admin(uid) and not p["page"].startswith("demo."):
            defaults = await rt.pool.fetchval("SELECT " + layouts.RECOMMENDATIONS)
            page = await asyncio.to_thread(audience.game_layout, p, defaults)
        else:
            page = await asyncio.to_thread(audience.layout, p)
    if p["page"].startswith("admin."):
        if audience.admin(uid):
            page = await admin.screen(rt.pool, p)
            sensitive = True
        else:
            page = await asyncio.to_thread(
                ui.menu, dict(p, page="home"), rt.primary_username or rt.username
            )
    hand = None
    if p["page"].startswith("hand."):
        m = p.get("position") or await db.game_by_id(rt.pool, p["page"][5:])
        if personal.member(m, uid):
            hand = m
            if not p["card_notice"]:
                rt.warm_board(m)
            # Under load use the public drawing only for fully open fields.
            # The viewer, their hint and actions remain private. A new game
            # must explicitly opt in, and never contributes private artwork.
            shared = bool(
                rt.media
                and rt.renderer
                and m.get("inline_id")
                and m["game"] in OPEN_FIELDS
                and "_contest" not in m["state"]
                and "result" not in m["state"]
                and not p["card_notice"]
                and (
                    rt.turns.active >= DIRECT_BOARDS
                    or time.monotonic() < max(rt.turns.favor_turns_until, rt.pressure_until)
                )
            )
            locales = m["state"].get("_card_locales")
            lang = locales[m["users"].index(uid)] if locales else language()
            with using(p.get("preference") or lang):
                page = await _hand_page(rt, m, uid, shared)
            sensitive = True
    if page is None and (p["page"].startswith(("cards", "hand.")) or p["page"] == "unavailable"):
        n = int(p["page"].partition(".")[2]) if p["page"].startswith("cards.") else 0
        active = await db.active_games(rt.pool, uid, n * personal.PAGE_SIZE, personal.PAGE_SIZE + 1)
        if n and not active:
            n = 0
            active = await db.active_games(rt.pool, uid, 0, personal.PAGE_SIZE + 1)
        page = await asyncio.to_thread(personal.listing, p, active, n)
    if p["page"].startswith("play."):
        m = await db.game_by_id(rt.pool, p["page"][5:])
        if m and m["users"][0] == uid:
            page = await asyncio.to_thread(mini.private_panel if mini.enabled(m) else ui.match_screen, m)
    if p["page"] == "stats" or p["page"].startswith("stats."):
        from app.club.stats import profile

        page = await profile(rt.pool, uid, p["page"])
    if page is None:
        page = await asyncio.to_thread(
            ui.menu, dict(p, is_admin=audience.admin(uid)), rt.primary_username or rt.username
        )

    if (
        not sensitive
        and not page.rich
        and p["page"].split(".")[0]
        in {"awards", "week", "stats", "collection", "suggestions", "series", "party", "challenge"}
    ):
        page.rich = ui.rich_body(page.text)
    return page, sensitive, hand


async def _hand_page(rt: Runtime, m, uid, shared):
    # Tiny grid projections only build text and a drawing request.
    # Avoid hundreds of thread handoffs. More complex game views
    # and any synchronous Pillow fallback still use a worker.
    if rt.renderer and m["game"] in {
        "ttt",
        "gomoku",
        "four",
        "mines",
        "fleet",
        "radio",
        "rps",
        "fifth",
    }:
        page = personal.screen(m, uid, public_field=shared)
    else:
        page = await asyncio.to_thread(personal.screen, m, uid, public_field=shared)
    if shared:
        page.image = await rt.fields.draw(m["id"], page.image, rt.renderer)
    return await rooms.unlocks(rt.pool, m, uid, page)


async def _render_panel(rt: Runtime, uid, p):
    with rendering.capture(rt.renderer):
        page, sensitive, hand = await rt._panel_page(uid, p)
    page.image = await rendering.resolve(page.image, rt.renderer)
    if hand and not p["card_notice"]:
        # A page change or a newer move supersedes this drawing. Keep
        # its lease until the check completes, even on a pool failure.
        if rt.media:
            valid = await rt.media[1].current_hand(rt.pool, uid, hand)
        else:
            valid = await rt.pool.fetchval(
                """SELECT true FROM profiles p JOIN matches m ON m.id=$3
               WHERE p.uid=$1 AND p.page=$2 AND p.can_message AND p.card_notice IS NULL
               AND m.version=$4 AND p.uid=ANY(m.users)""",
                uid,
                p["page"],
                hand["id"],
                hand["version"],
            )
        if not valid:
            return

    def upload():
        return BufferedInputFile(page.image, filename="game.jpg")

    # Only static artwork may use file IDs shared across chats. Private photos
    # are uploaded to the recipient and never go through the inline media URL.
    if sensitive and page.cache_key is not None:
        raise ValueError("Private screen cannot be cached")
    # A menu route may have several poses, palettes and languages. Only
    # an identical public JPEG can reuse the Telegram file identifier.
    key = sha256(page.image).digest() if page.cache_key else None
    image = rt.file_ids.get(key) or upload()
    result = None
    # Editing does not deliver a new notification. Rotate the bot's own panel
    # once per invitation. Later moves edit the protected message in place.
    rich = bool(page.rich)
    rotate = (
        (sensitive and (p["card_notice"] or not p["screen_protected"]))
        or p["card_notice"] == "picker"
        or bool(p.get("screen_rich")) != rich
    )
    sending = time.monotonic()
    if p["screen"] and not rotate:
        try:
            rt.turns.check_write()
            if rich:
                result = await rt.bot.edit_message_text(
                    chat_id=uid,
                    message_id=p["screen"],
                    rich_message=mini_covers.message(page.rich, image),
                    reply_markup=page.keyboard,
                    request_timeout=16,
                )
            else:
                result = await rt.bot.edit_message_media(
                    chat_id=uid,
                    message_id=p["screen"],
                    media=InputMediaPhoto(media=image, caption=page.text, parse_mode="HTML"),
                    reply_markup=page.keyboard,
                    request_timeout=16,
                )
        except TelegramBadRequest as exc:
            info = exc.message.lower()
            if "not modified" in info:
                return
            if not any(s in info for s in ("not found", "can't be edited", "message_id_invalid")):
                if not rich:
                    raise
                # Unsupported rich formatting must never strand a menu.
                log.warning("rich menu edit rejected, using photo")
                rotate, rich = True, False
    if not result:
        # A user may have returned to the menu during image rendering.
        if sensitive and not await rt.pool.fetchval(
            """SELECT true FROM profiles WHERE uid=$1 AND page=$2 AND can_message
               AND card_notice IS NOT DISTINCT FROM $3 AND bot_id=$4""",
            uid,
            p["page"],
            p["card_notice"],
            rt.source_id,
        ):
            return
        rt.turns.check_write()
        params = {
            "chat_id": uid,
            "protect_content": sensitive,
            "reply_markup": page.keyboard,
            "request_timeout": 16,
        }
        if rich:
            try:
                result = await rt.bot.send_rich_message(
                    rich_message=mini_covers.message(page.rich, image), **params
                )
            except TelegramBadRequest:
                log.warning("rich menu send rejected, using photo")
                rich = False
                rt.turns.check_write()
        if not rich:
            result = await rt.bot.send_photo(photo=image, caption=page.text, parse_mode="HTML", **params)
        accepted = time.monotonic()
        await rt.pool.execute(
            """UPDATE profiles SET screen=$2, screen_protected=$3, screen_rich=$5,
               card_notice=CASE WHEN card_notice=$4 THEN NULL ELSE card_notice END WHERE uid=$1 AND bot_id=$6""",
            uid,
            result.message_id,
            sensitive,
            p["card_notice"],
            rich,
            rt.source_id,
        )
        if rotate and p["screen"] and p["screen"] != result.message_id:
            # The replacement is delivered and persisted. Don't hold the
            # new card's delivery lease during cleanup of the old panel.
            await replies.respond(rt, retire_panel(rt, uid, p["screen"], p["screen_protected"]))
    else:
        accepted = time.monotonic()
    if hand and result and not rotate and "result" not in hand["state"]:
        # Space edit starts, not the previous ACK plus another full second.
        # The delivery lease still serializes edits, even if the API stalls.
        rt.card_edits[uid] = sending
        rt.card_edits.move_to_end(uid)
        if len(rt.card_edits) > 8192:
            rt.card_edits.popitem(last=False)
    else:
        rt.card_edits.pop(uid, None)
    photo = getattr(result, "photo", None)
    if key and rich and (content := getattr(result, "rich_message", None)):
        photo = next((b.photo for b in content.blocks if getattr(b, "photo", None)), None)
    if key and photo:
        rt.file_ids[key] = photo[-1].file_id
        rt.file_ids.move_to_end(key)
        if len(rt.file_ids) > 768:
            rt.file_ids.popitem(last=False)
    return (sending, accepted) if hand is not None else None


async def retire_panel(rt: Runtime, uid, message_id, protected):
    """Delete only a previous bot-owned dashboard, never a user's message."""
    started = time.monotonic()
    try:
        await rt.bot.delete_message(uid, message_id, request_timeout=4)
    except TelegramAPIError, TimeoutError:
        # Telegram can reject deletion of older messages. Replace past secrets
        # with a neutral cover if possible. All old controls are invalidated.
        if protected:
            with rendering.capture(rt.renderer):
                image = await asyncio.to_thread(
                    picture.cover, msg("ui.my_games_2"), msg("ui.card_closed")
                )
            image = await rendering.resolve(image, rt.renderer)
            with suppress(TelegramAPIError, TimeoutError):
                await rt.bot.edit_message_media(
                    chat_id=uid,
                    message_id=message_id,
                    request_timeout=4,
                    media=InputMediaPhoto(
                        media=BufferedInputFile(image, filename="closed.jpg"),
                        caption=msg("ui.card_closed_see_the_new"),
                    ),
                )
    finally:
        rt.monitor.timing("cleanup", time.monotonic() - started)
