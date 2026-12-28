"""aiogram transport: one update receiver, independent render/delivery workers."""

import asyncio
import json
import logging
import time
from collections import OrderedDict
from contextlib import suppress
from datetime import UTC, datetime
from hashlib import sha256
from html import escape
from secrets import randbelow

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

from app import db
from app.catalog import ALL
from app.club import reminders
from app.delivery.intake import MoveIntake
from app.delivery.latency import Monitor
from app.delivery.media import Photos
from app.delivery.media_queue import MediaLane
from app.delivery.telegram_upload import BoardUploader
from app.delivery.turn_queue import DIRECT_BOARDS, MAX_ACTIVE, TurnQueue, WritePaused
from app.graphics import brand, picture, rendering
from app.locales import t, tr, using
from app.management import admin, audience
from app.model import Invalid
from app.play import personal, rooms, service, ui

log = logging.getLogger("bot")
ALLOWED = ["callback_query", "inline_query", "chosen_inline_result", "message", "my_chat_member"]


# Invitations are scoped to their creator and remain valid for 72 hours.
CATALOG_TTL = 600
PREVIEW_DELAY = 0.16
FRAME_LAG = 0.40
FRAME_COOLDOWN = 2.0
RAPID_TURN = 3.0
FRAME_DELAY = 0.85
WEBHOOK_FRAME_DELAY = 0.025
RECHECK_DELAY = 1.0
# A normal complete photo edit takes about 0.5 s. Only a still-unread
# one-off URL can be retired safely if the download hasn't even begun.
FETCH_START_LIMIT = 1.35
MAX_REPLIES = 320
ANSWER_SLOTS = 32
# Ordinary inline taps answer in the webhook response. Reassign those HTTP
# connections to keyboards, leaving room for media edits and regular messages.
WEBHOOK_SLOTS = 22
# Reserve capacity for public boards when many protected panels follow them.
# These workers share the media budget. Turns have a separate bounded reader.
WORKER_MODES = (True,) * 6 + (False,) * 5
OPEN_FIELDS = frozenset(
    [
        "ttt",
        "tttfour",
        "tttfive",
        "gomoku",
        "echo",
        "misere",
        "four",
        "draughts",
        "giveaway",
        "pool",
        "reversi",
        "boxes",
        "chess",
        "nim",
        "balloon",
        "capture",
        "courier",
        "trail",
        "ferry",
        "slide",
        "sudoku",
        "snake",
        "merge",
        "pipes",
    ]
)


def match_variant(mid):
    """Public and private views use the same cast for the lifetime of this match."""
    return sha256(mid.encode()).digest()[0] % brand.VARIANT_COUNT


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
    def __init__(self, bot: Bot, pool, base, *, renderer=None, webhook=False):
        self.monitor = Monitor()
        self.renderer = renderer
        self.outbound = self.on_turn_ready = None
        self.fields = rendering.PublicFields()
        self.shed_until = 0.0
        self.turn_edits = OrderedDict()
        self.deferred_frames = 0
        self.bot, self.pool = bot, pool
        self.photos = Photos(base)
        self.uploader = BoardUploader(max_inflight=34 if webhook else 6)
        self.username = ""
        self.icons = {}
        self.banners = BannerChoices()
        self.file_ids = OrderedDict()
        self.last_frame = OrderedDict()
        self.prepared = OrderedDict()
        self.warming = {}
        self.warmed = OrderedDict()
        self.next_warm = 0.0
        # Only timestamps, no private artwork, text, Telegram file IDs or secrets.
        self.card_edits = OrderedDict()
        self.pressure_until = 0.0
        self.next_rescue = 0.0
        self.changed = {}
        self.replies = None
        self.signal = asyncio.Event()
        self.panel_pulse = None
        self.last_contact = 0
        self.next_write = 0
        self.panel_slot = asyncio.Lock()
        self.empty_polls = {}
        self.gate = Limiter()
        self.lookup_gate = Limiter()
        self.capacity = asyncio.Semaphore(16)
        self.move_capacity = asyncio.Semaphore(64)
        self.intake = MoveIntake(pool)
        extra = WEBHOOK_SLOTS if webhook else 0
        self.answer_slots = asyncio.Semaphore(ANSWER_SLOTS - extra)
        self.order = [asyncio.Lock() for _ in range(256)]
        self.turns = TurnQueue(MAX_ACTIVE + extra, webhook=webhook)

        self.media = [MediaLane(self.turns, cards=kind) for kind in (False, True)] if webhook else []

    def wake_media(self):
        if not self.media:
            self.signal.set()
        for lane in self.media:
            lane.changed.set()

    def warm(self, artwork=None):
        artwork = artwork or {}
        keys = [g.key for g in ALL] + ["series", "party"]
        self.icons = {key: self.photos.cover(artwork.get(key) or picture.thumb(key)) for key in keys}

    async def health(self, req):
        if time.monotonic() - self.last_contact > 85:
            raise web.HTTPServiceUnavailable()
        await asyncio.wait_for(self.pool.fetchval("SELECT 1"), 2)
        return web.json_response({"ok": True, "catalog": len(ALL)})

    async def answer(self, cb, text="", alert=False):
        # Queue small callback answers separately so a burst cannot consume
        # every HTTP connection or hold open the next long-poll batch.
        async with self.answer_slots:
            await self._answer(cb, text, alert)

    async def _answer(self, cb, text, alert):
        if isinstance(text, ui.PrivateMap):
            try:
                with rendering.capture(self.renderer):
                    data = await asyncio.to_thread(text.render)
                data = await rendering.resolve(data, self.renderer)
                await self.bot.send_photo(
                    chat_id=None,
                    photo=BufferedInputFile(data, filename="fleet.jpg"),
                    caption=t("🔒 Только для вас  ·  Ваша расстановка"),
                    protect_content=True,
                    ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                    request_timeout=6,
                )
                text, alert = "", False
            except TelegramAPIError:
                text, alert = text.fallback, True
        if len(text.encode("utf-16-le")) > 390:
            rules = (cb.data or "").startswith(("r:", "hr:")) or (cb.data or "").endswith(":!rules")
            heading = t("📖 Правила игры") if rules else t("🔒 Только для вас")
            try:
                await self.bot.send_message(
                    chat_id=None,
                    protect_content=True,
                    text=f"<b>{heading}</b>\n\n" + escape(text),
                    parse_mode="HTML",
                    ephemeral_message_parameters=EphemeralMessageParameters(callback_query_id=cb.id),
                    request_timeout=4,
                )
                text = (
                    t("📖 Правила видны в чате только тебе.")
                    if rules
                    else t("🔒 Ответ виден только тебе.")
                )
                alert = False
            except TelegramAPIError:
                short = text.encode("utf-16-le")[:310].decode("utf-16-le", "ignore")
                text = short + (t("… Полные правила в каталоге бота.") if rules else "…")
        await self.bot.answer_callback_query(
            cb.id, text=text[:195] or None, show_alert=alert, request_timeout=5
        )

    async def act(self, u, *, webhook=False):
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
                return await self.tap_reply(cb, t("Секунду, слишком быстро."), False, webhook)
            return
        if cb and cb.inline_message_id and (cb.data or "").startswith("g:") and self.pool is not None:
            self.turns.tap(time.monotonic())
            result = await self.intake.submit(u) if webhook else None
            if result is None:
                # Never wait for Telegram while holding the user or match lock.
                async with self.pool.acquire() as conn, conn.transaction():
                    lang, blocked = await audience.visit(
                        conn, cb.from_user, service.player_name(cb.from_user)
                    )
                    with using(lang):
                        outcome = None if blocked else await self.mutate(conn, u)
            else:
                lang, blocked, outcome = result
            with using(lang):
                if blocked:
                    return await self.tap_reply(
                        cb, tr("Доступ закрыт.", "Access restricted.", "访问受限。"), True, webhook
                    )
                elif outcome is not None:
                    return await self.committed(u, *outcome, webhook=webhook)
            return
        lang, blocked = (
            await audience.visit(self.pool, payload.from_user, service.player_name(payload.from_user))
            if self.pool is not None
            else ("ru", False)
        )
        with using(lang):
            if blocked:
                if cb:
                    if cb.data == "news:stop":
                        await self.pool.execute("UPDATE profiles SET news=false WHERE uid=$1", uid)
                    return await self.tap_reply(
                        cb, tr("Доступ закрыт.", "Access restricted.", "访问受限。"), True, webhook
                    )
                elif u.inline_query:
                    await self.bot.answer_inline_query(
                        u.inline_query.id, [], cache_time=0, is_personal=True
                    )
                return
            await self.process(u)

    async def process(self, u):
        if u.inline_query:
            started = time.monotonic()
            now = datetime.now(UTC)
            results = await service.inline(self.pool, u.inline_query, self.icons)
            # A catalogue entry is personal and reusable across separate inline message IDs.
            midnight = 86400 - now.hour * 3600 - now.minute * 60 - now.second
            ttl = min(CATALOG_TTL, midnight - 1) if results and results[0].id.startswith("j:") else 0
            await self.respond(self.send_results(u.inline_query.id, results, ttl, started))
            return
        async with self.pool.acquire() as conn, conn.transaction():
            outcome = await self.mutate(conn, u)
        if outcome is not None:
            await self.committed(u, *outcome)

    @staticmethod
    async def mutate(conn, u):
        cb, msg, chosen = u.callback_query, u.message, u.chosen_inline_result
        text, alert = "", False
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
        return text, alert

    def notify_media(self, inline, reset, busy):
        if inline:
            if reset:
                self.last_frame.pop(inline, None)
            if wake := self.changed.get(inline):
                wake.set()
        if self.media:
            self.media[1].changed.set()
        if busy:
            self.pressure_until = time.monotonic() + 1
            if self.panel_pulse is None:
                self.panel_pulse = asyncio.get_running_loop().call_later(0.08, self.wake_panels)
        else:
            self.signal.set()

    async def committed(self, u, text, alert, *, webhook=False):
        cb, msg = u.callback_query, u.message
        inline = cb and cb.inline_message_id
        reset = bool(inline and (cb.data or "").endswith(":!sync") and not alert)
        busy = bool(
            inline and (self.turns.active >= DIRECT_BOARDS or time.monotonic() < self.turns.head_start)
        )
        self.turns.changed.set()
        if self.outbound:
            self.outbound("commit", inline, reset, busy)
        else:
            self.notify_media(inline, reset, busy)
        if cb:
            return await self.tap_reply(cb, text, alert, webhook)
        if msg:
            # Only user-entered text addressed to this bot, never shared chats.
            with suppress(TelegramAPIError):
                await self.respond(
                    self.bot.delete_message(msg.chat.id, msg.message_id, request_timeout=6)
                )

    async def tap_reply(self, cb, text, alert, webhook):
        # Telegram can consume a short callback answer directly in the HTTP
        # acknowledgement. Durable board edits still use the verified outbox.
        if webhook and isinstance(text, str) and len(text.encode("utf-16-le")) <= 390:
            return {
                "method": "answerCallbackQuery",
                "callback_query_id": cb.id,
                "text": text,
                "show_alert": alert,
            }
        await self.respond(self.answer(cb, text, alert))

    def wake_panels(self):
        self.panel_pulse = None
        self.signal.set()

    async def send_results(self, query_id, results, ttl, started):
        ready = time.monotonic()
        await self.bot.answer_inline_query(
            query_id, results, cache_time=ttl, is_personal=True, request_timeout=6
        )
        if ttl:
            log.info(
                "catalog results=%d prepare=%.3fs api=%.3fs",
                len(results),
                ready - started,
                time.monotonic() - ready,
            )

    async def respond(self, request):
        """Don't hold the player's lock or the next poll on ephemeral Bot API replies."""
        pending = self.replies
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

    async def event(self, u, *, webhook=False):
        if membership := getattr(u, "my_chat_member", None):
            if membership.chat.type == "private" and membership.new_chat_member.status == "kicked":
                async with self.order[membership.chat.id % len(self.order)]:
                    await self.pool.execute(
                        "UPDATE profiles SET can_message=false,news=false,turn_alerts=false,weekly=false,challenges=false,card_notice=NULL WHERE uid=$1",
                        membership.chat.id,
                    )
            return
        event = u.callback_query or u.chosen_inline_result or u.message or u.inline_query
        if not event or not event.from_user:
            return
        # Keep fast sequences of typed letters ordered within a polling batch.
        capacity = self.move_capacity if webhook and u.callback_query else self.capacity
        async with self.order[event.from_user.id % len(self.order)], capacity:
            try:
                if webhook:
                    return await self.act(u, webhook=True)
                await self.act(u)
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
                        await self.answer(
                            u.callback_query, t("Не удалось выполнить ход. Попробуйте ещё раз."), True
                        )

    async def poll(self):
        self.replies = set()
        try:
            await self._poll()
        finally:
            pending, self.replies = self.replies, None
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def _poll(self):
        offset = None
        delay = 1
        while True:
            try:
                batch = await self.bot.get_updates(
                    offset=offset, timeout=24, allowed_updates=ALLOWED, request_timeout=36
                )
                self.last_contact = time.monotonic()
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

    @staticmethod
    def _page_key(m):
        # Include same-version edits (rematch, names, choices) without keeping
        # raw game secrets in the public page cache.
        fields = ("id", "game", "users", "names", "version", "locale", "state", "replay", "direct")
        return sha256(json.dumps([m.get(k) for k in fields], sort_keys=True).encode()).digest()

    async def quick_controls(self, m, started_edit=None, *, waiting=False, page=None, due_at=None):
        """Publish the turn before Telegram even starts fetching the board."""
        started = time.monotonic()
        try:
            if page is None:
                with rendering.capture(self.renderer):
                    if waiting and self.renderer and self.media and m.get("game") in OPEN_FIELDS:
                        # Capture just the drawing instructions alongside the
                        # keyboard. No Pillow work before the button edit.
                        token = brand.variant.set(match_variant(m["id"]))
                        try:
                            page = await asyncio.to_thread(rooms.render, m, self.username, compact=True)
                        finally:
                            brand.variant.reset(token)
                        key = m["inline_id"]
                        self.prepared[key] = (started, self._page_key(m), page)
                        self.prepared.move_to_end(key)
                        if len(self.prepared) > 96:
                            self.prepared.popitem(last=False)
                    else:
                        page = await asyncio.to_thread(rooms.render, m, self.username, controls_only=True)
        finally:
            if started_edit:
                started_edit.set()
        try:
            if m.get("version") == 1 and m["inline_id"] not in self.last_frame:
                # A guest can join a text invitation before its first photo.
                self.turns.check_write()
                await self.bot.edit_message_text(
                    text=page.text,
                    parse_mode="HTML",
                    inline_message_id=m["inline_id"],
                    reply_markup=page.keyboard,
                    request_timeout=3,
                )
            else:
                await self._caption(m["inline_id"], page, waiting=waiting)
        except TelegramBadRequest as exc:
            if "not modified" not in exc.message.lower():
                self.monitor.events["error"] += 1
                return False
        except TelegramNetworkError, TimeoutError:
            self.monitor.events["timeout"] += 1
            return False
        # Both the separate keyboard lane and edits overlapping a JPEG finish
        # here. Record the clock before waiting for the image in either case.
        finished = time.monotonic()
        elapsed = finished - (started if due_at is None else due_at)
        self.monitor.timing("controls", elapsed)
        log.info("inline controls=%.3fs cycle_ms=%d", finished - started, round(1000 * elapsed))
        return True

    async def board(self, m, *, busy=False, catchup=False, due_at=None):
        # Only one worker holds this target's lease. A later commit increments
        # delivery.seq, so skipping an obsolete render cannot lose the new turn.
        inline_id = m["inline_id"]
        token = brand.variant.set(match_variant(m["id"]))
        wake = self.changed[inline_id] = asyncio.Event()
        controls = None
        try:
            direct = not catchup and not busy and len(m.get("users", [])) == 2
            prepared = self.prepared.pop(inline_id, None)
            if direct and not self.renderer:
                started_edit = asyncio.Event()
                controls = asyncio.create_task(self.quick_controls(m, started_edit, due_at=due_at))
            if (
                catchup
                and prepared
                and time.monotonic() - prepared[0] < 2
                and prepared[1] == self._page_key(m)
            ):
                page = prepared[2]
            else:
                with rendering.capture(self.renderer):
                    page = await asyncio.to_thread(rooms.render, m, self.username, compact=True)
            if direct and self.renderer:
                started_edit = asyncio.Event()
                controls = asyncio.create_task(
                    self.quick_controls(m, started_edit, page=page, due_at=due_at)
                )
            if self.media and self.renderer and (self.on_turn_ready or m.get("game") in OPEN_FIELDS):
                page.image = await self.fields.draw(m["id"], page.image, self.renderer)
            else:
                page.image = await rendering.resolve(page.image, self.renderer)
            if controls:
                # Start the caption first but overlap its network round trip
                # with the photo carrying exactly the same controls.
                await started_edit.wait()
                if controls.done():
                    controls.result()
            # The separate owner validates the revision at upload time.
            # Local delivery still validates deferred work here.
            if wake.is_set() or (catchup and self.on_turn_ready is None):
                latest = await db.game_by_id(self.pool, m["id"])
                if latest and self._revision(latest) != self._revision(m):
                    self.monitor.events["stale"] += 1
                    return
            ready = time.monotonic()
            applied = await self.inline_screen(
                m, page, controls=controls, busy=busy, controls_sent=catchup
            )
            if applied is False:
                self.monitor.events["stale"] += 1
                return
            if applied is None:
                return
            return ready
        finally:
            self.changed.pop(inline_id, None)
            brand.variant.reset(token)
            if controls:
                await asyncio.gather(controls, return_exceptions=True)

    @staticmethod
    def _revision(m):
        return m.get("version"), m.get("state", {}).get("_choice")

    def warm_board(self, m):
        """Use a committed card snapshot to prepare the public JPEG during the keyboard edit."""
        inline = m.get("inline_id")
        now = time.monotonic()
        if (
            not inline
            or not self.on_turn_ready
            or now < max(self.pressure_until, self.next_warm, self.turns.blocked)
            or not self.renderer
            or self.uploader.client is None
            or self.renderer.waiting
            or inline in self.changed
            or len(self.warming) >= 4
            or any(lane.active > 4 for lane in self.media)
            or "result" in m["state"]
            or "_contest" in m["state"]
        ):
            return
        key = self._page_key(m)
        if key in self.warming or key in self.warmed:
            return
        # Spend spare capacity only. A burst across rooms must keep all
        # ordinary delivery slots even before renderer backlog is visible.
        self.next_warm = now + 0.25
        self.warmed[key] = None
        if len(self.warmed) > 96:
            self.warmed.popitem(last=False)
        self.warming[key] = asyncio.create_task(self._warm_board(m, key))

    async def _warm_board(self, m, key):
        # Never reuse a personal page, its viewer, its image or its locale.
        # Staging alone cannot edit a message. Only the outbox owns publication.
        token = brand.variant.set(match_variant(m["id"]))
        try:
            with using(m.get("locale", "ru")), rendering.capture(self.renderer):
                page = await asyncio.to_thread(rooms.render, m, self.username, compact=True)
            jpeg = await self.fields.draw(m["id"], page.image, self.renderer)
            fid = await self.uploader.prepare(jpeg)
            return sha256(jpeg).digest(), fid
        except Exception as exc:  # noqa: BLE001 - optional work never breaks delivery
            log.info("public preparation skipped %s", type(exc).__name__)
            return None
        finally:
            self.warming.pop(key, None)
            brand.variant.reset(token)

    async def inline_screen(self, m, page, *, controls_sent=False, controls=None, busy=False):
        """Keep buttons responsive even if Telegram stalls downloading a JPEG.

        Only the owner of the target's outbox lease edits this message. Never
        abandon a live media request to race another media edit against it.
        While waiting, publish the caption and actual keyboard without the
        image fetch. A newer move stays queued until the old edit has settled.
        """
        inline_id = m["inline_id"]
        digest = sha256(page.image).digest()
        if self.last_frame.get(inline_id) == digest:
            if controls_sent or (controls and await controls):
                return
            # A new keyboard revision, e.g. after opening the reply composer.
            try:
                await self._caption(inline_id, page)
                return
            except TelegramBadRequest as exc:
                if "not modified" in exc.message.lower():
                    return
                self.last_frame.pop(inline_id, None)
        self.last_frame.pop(inline_id, None)
        edit = asyncio.create_task(self._publish_photo(m, page, controls_sent, controls))
        preview = None
        wake = self.changed.get(inline_id)
        pending_wake = None
        initial = self._revision(m)
        try:
            if controls:
                try:
                    controls_sent = await controls
                except Exception:
                    # A caption failure must not abandon a photo edit that
                    # Telegram might still apply after the next turn.
                    await asyncio.gather(edit, return_exceptions=True)
                    raise
            while not edit.done():
                wait_for = {edit}
                if wake is not None:
                    if pending_wake is None:
                        pending_wake = asyncio.create_task(wake.wait())
                    wait_for.add(pending_wake)
                # In a backlog a single edit can carry both the keyboard and
                # a staged photo. Still unblock players if the network stalls.
                delay = RECHECK_DELAY if controls_sent or preview is not None else PREVIEW_DELAY
                done, _ = await asyncio.wait(wait_for, timeout=delay, return_when=asyncio.FIRST_COMPLETED)
                if edit in done:
                    break
                if pending_wake in done:
                    wake.clear()
                    pending_wake = None
                # Only delayed edits use this path. Users may already have
                # played on the replacement buttons while the JPEG is pending.
                latest = await db.game_by_id(self.pool, m["id"])
                if not latest or latest["inline_id"] != inline_id or edit.done():
                    break
                revision = self._revision(latest)
                if revision == preview or (controls_sent and revision == initial):
                    continue
                if revision != initial:
                    with rendering.capture(self.renderer):
                        page = await asyncio.to_thread(
                            rooms.render, latest, self.username, controls_only=True
                        )
                if edit.done():
                    break
                try:
                    # A staged edit carries the exact same controls. Do not
                    # add a transient notice and a third edit on every busy turn.
                    if busy and revision == initial:
                        await self._caption(inline_id, page)
                        controls_sent = True
                    else:
                        await self._caption(inline_id, page, waiting=True)
                        preview = revision
                except TelegramRetryAfter as exc:
                    self.monitor.events["limited"] += 1
                    self.turns.throttle(time.monotonic(), exc.retry_after + 1)
                    break
                except WritePaused:
                    break
                except TelegramAPIError, TimeoutError:
                    # An invitation can still be a text message at this point.
                    break
            try:
                if await edit is False:
                    # The unserved URL was revoked and a newer turn is queued.
                    return False
            except TelegramBadRequest as exc:
                if not controls_sent and preview is None and "failed to get http" in exc.message.lower():
                    # A download can fail *before* the slow path fires. Update
                    # the controls now and let the outbox retry the latest state.
                    with suppress(TelegramBadRequest, TelegramNetworkError, TimeoutError):
                        await self._caption(inline_id, page, waiting=True)
                raise
        finally:
            if pending_wake is not None:
                pending_wake.cancel()
                await asyncio.gather(pending_wake, return_exceptions=True)
            if not edit.done():
                edit.cancel()
            await asyncio.gather(edit, return_exceptions=True)
        self.last_frame[inline_id] = digest
        if len(self.last_frame) > 2048:
            self.last_frame.popitem(last=False)
        if preview is not None:
            # The caption request can finish after the media request. Clear
            # the temporary notice, also restoring any newer keyboard.
            try:
                await self._caption(inline_id, page)
            except TelegramBadRequest as exc:
                if "not modified" not in exc.message.lower():
                    raise

        return True

    async def _publish_photo(self, m, page, controls_sent, controls=None):
        """Retry only if Telegram could not possibly apply the original image."""
        inline_id = m["inline_id"]
        if self.uploader.client is not None:
            pending = self.warming.get(self._page_key(m)) if self.warming else None
            staged = await asyncio.shield(pending) if pending else None
            if staged and staged[0] == sha256(page.image).digest():
                fid = staged[1]
            else:
                fid = await self.uploader.prepare(page.image)
            # Staging is side-effect free for the chat. A tap received while
            # staging makes it safe to discard this image before editing.
            if not await self._current(m):
                return False
            if fid:
                started = asyncio.get_running_loop().time()
                try:
                    result = await self._edit_photo(inline_id, page, fid)
                except TelegramBadRequest as exc:
                    if not any(
                        word in exc.message.lower()
                        for word in (
                            "file_id",
                            "file id",
                            "file identifier",
                            "file reference",
                            "file_reference",
                            "wrong type",
                            "media_empty",
                            "media invalid",
                        )
                    ):
                        raise
                    self.uploader.reject(page.image)
                    if not await self._current(m):
                        return False
                else:
                    log.info(
                        "photo file_id ms=%d", round(1000 * (asyncio.get_running_loop().time() - started))
                    )
                    return result
        elif controls_sent and self.on_turn_ready and not await self._current(m):
            # No staging in the HTTPS path. Check right before creating a URL.
            return False
        for attempt in range(2):
            try:
                with self.photos.publication(page.image) as url:
                    request = self._edit_photo(inline_id, page, url)
                    if attempt:
                        return await request
                    sending = asyncio.ensure_future(request)
                    try:
                        await asyncio.wait({sending}, timeout=FETCH_START_LIMIT)
                        now = asyncio.get_running_loop().time()
                        if sending.done() or now < self.next_rescue or not self.photos.revoke_unread(url):
                            return await sending
                        # Revoke before cancellation. Closing the Bot API HTTP
                        # request alone cannot stop an edit on Telegram's side.
                        self.next_rescue = now + 2.0
                    finally:
                        if not sending.done():
                            sending.cancel()
                            await asyncio.gather(sending, return_exceptions=True)
            except TelegramBadRequest as exc:
                if attempt or "failed to get http" not in exc.message.lower():
                    raise
                if not controls_sent and not (controls and await controls):
                    raise
                if not await self._current(m):
                    raise
                log.info("retrying rejected inline photo with live controls")
                continue
            if not await self._current(m):
                return False
            log.info("retrying unread inline photo")

    async def _edit_photo(self, inline_id, page, ref):
        self.turns.check_write()
        return await self.bot.edit_message_media(
            media=InputMediaPhoto(media=ref, caption=page.text, parse_mode="HTML"),
            inline_message_id=inline_id,
            reply_markup=page.keyboard,
            request_timeout=32,
        )

    async def _current(self, m):
        latest = await db.game_by_id(self.pool, m["id"])
        return (
            latest
            and latest["inline_id"] == m["inline_id"]
            and self._revision(latest) == self._revision(m)
        )

    async def _caption(self, inline_id, page, *, waiting=False):
        text = page.text
        note = t("\n\n⏳ Картинка догружается. Кнопки уже обновлены.")
        if waiting and len((text + note).encode("utf-16-le")) <= 2048:
            text += note
        self.turns.check_write()
        await self.bot.edit_message_caption(
            caption=text,
            parse_mode="HTML",
            inline_message_id=inline_id,
            reply_markup=page.keyboard,
            request_timeout=3,
        )

    async def screen(
        self,
        target,
        *,
        force_media=False,
        busy=False,
        frame=None,
        defer=False,
        snapshot=None,
        queued_s=0.0,
    ):
        prefix, key = target.split(":", 1)
        if prefix == "m":
            m = snapshot
            if m is None:
                m = (
                    await db.frame_match(self.pool, frame)
                    if frame
                    else await db.game_by_id(self.pool, key)
                )
            if not m:
                return
            if force_media:
                self.last_frame.pop(m["inline_id"], None)
            started = time.monotonic()
            with using(m.get("locale", "ru")):
                if defer:
                    if await self.quick_controls(m, waiting=True, due_at=started - queued_s):
                        return True
                    if self.outbound:
                        return True
                catchup = frame and frame["frame"] == "photo"
                if catchup:
                    # A repeated JPEG must still clear the waiting notice.
                    self.last_frame.pop(m["inline_id"], None)
                ready = await self.board(m, busy=busy, catchup=bool(catchup), due_at=started - queued_s)
            sent = time.monotonic()
            if ready is not None:
                self.monitor.timing("render", ready - started)
                self.monitor.timing("upload", sent - ready)
                self.monitor.timing("photo", queued_s + sent - started)
                log.info(
                    "inline board=%.3fs media=%.3fs game=%s cycle_ms=%d",
                    sent - started,
                    sent - ready,
                    m.get("game", "unknown"),
                    round(1000 * (queued_s + sent - started)),
                )
                if catchup and self.on_turn_ready:
                    log.info("photo cycle_ms=%d", round((frame["queued_s"] + sent - started) * 1000))
                if sent - started >= 3:
                    log.warning(
                        "slow inline edit render=%.2fs api=%.2fs",
                        ready - started,
                        sent - ready,
                    )
            return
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
            p = await self.pool.fetchrow(
                """SELECT p.*,u.preference,coalesce(u.preference,u.telegram_lang,'ru') AS lang,u.blocked
               FROM profiles p LEFT JOIN bot_users u USING(uid) WHERE p.uid=$1""",
                uid,
            )
        if not p or not p["can_message"]:
            return
        if p["blocked"] and not audience.admin(uid):
            return
        with using(p["lang"]):
            await self.panel(uid, p, queued_s=queued_s)

    async def panel(self, uid, p, *, queued_s=0.0):
        token = brand.variant.set(self.banners.choose(uid, p))
        try:
            started = time.monotonic()
            delivery = await self._render_panel(uid, p)
            if delivery is not None:
                sending, accepted = delivery
                elapsed = accepted - started
                self.monitor.timing("hand_prepare", sending - started)
                self.monitor.timing("hand_api", accepted - sending)
                self.monitor.timing("hand", queued_s + elapsed)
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

    async def _panel_page(self, uid, p):
        page = await rooms.panel(self.pool, p, self.username)
        sensitive = p["page"].startswith(("room.", "entry."))
        if p["page"] == "alerts":
            page = await asyncio.to_thread(reminders.screen, p)
        if p["page"] == "settings":
            page = await asyncio.to_thread(audience.settings, p)
        if p["page"].startswith("admin."):
            if audience.admin(uid):
                page = await admin.screen(self.pool, p)
                sensitive = True
            else:
                page = await asyncio.to_thread(ui.menu, dict(p, page="home"), self.username)
        hand = None
        if p["page"].startswith("hand."):
            m = p.get("position") or await db.game_by_id(self.pool, p["page"][5:])
            if personal.member(m, uid):
                hand = m
                if not p["card_notice"]:
                    self.warm_board(m)
                # Under load use the public drawing only for fully open fields.
                # The viewer, their hint and actions remain private. A new game
                # must explicitly opt in, and never contributes private artwork.
                shared = bool(
                    self.media
                    and self.renderer
                    and m.get("inline_id")
                    and m["game"] in OPEN_FIELDS
                    and "_contest" not in m["state"]
                    and "result" not in m["state"]
                    and not p["card_notice"]
                    and (
                        self.turns.active >= DIRECT_BOARDS
                        or time.monotonic() < max(self.turns.favor_turns_until, self.pressure_until)
                    )
                )
                # Tiny grid projections only build text and a drawing request.
                # Avoid hundreds of thread handoffs. More complex game views
                # and any synchronous Pillow fallback still use a worker.
                if self.renderer and m["game"] in {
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
                    page.image = await self.fields.draw(m["id"], page.image, self.renderer)
                page = await rooms.unlocks(self.pool, m, uid, page)
                sensitive = True
        if page is None and (p["page"].startswith(("cards", "hand.")) or p["page"] == "unavailable"):
            n = int(p["page"].partition(".")[2]) if p["page"].startswith("cards.") else 0
            active = await db.active_games(self.pool, uid, n * personal.PAGE_SIZE, personal.PAGE_SIZE + 1)
            if n and not active:
                n = 0
                active = await db.active_games(self.pool, uid, 0, personal.PAGE_SIZE + 1)
            page = await asyncio.to_thread(personal.listing, p, active, n)
        if p["page"].startswith("play."):
            m = await db.game_by_id(self.pool, p["page"][5:])
            if m and m["users"][0] == uid:
                page = await asyncio.to_thread(ui.match_screen, m)
        if p["page"] == "stats" or p["page"].startswith("stats."):
            from app.club.stats import profile

            page = await profile(self.pool, uid, p["page"])
        if page is None:
            page = await asyncio.to_thread(ui.menu, dict(p, is_admin=audience.admin(uid)), self.username)

        return page, sensitive, hand

    async def _render_panel(self, uid, p):
        with rendering.capture(self.renderer):
            page, sensitive, hand = await self._panel_page(uid, p)
        page.image = await rendering.resolve(page.image, self.renderer)
        if hand and not p["card_notice"]:
            # A page change or a newer move supersedes this drawing. Keep
            # its lease until the check completes, even on a pool failure.
            if self.media:
                valid = await self.media[1].current_hand(self.pool, uid, hand)
            else:
                valid = await self.pool.fetchval(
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
        image = self.file_ids.get(key) or upload()
        result = None
        # Editing does not deliver a new notification. Rotate the bot's own panel
        # once per invitation. Later moves edit the protected message in place.
        rotate = sensitive and (p["card_notice"] or not p["screen_protected"])
        sending = time.monotonic()
        if p["screen"] and not rotate:
            try:
                self.turns.check_write()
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
            # A user may have returned to the menu during image rendering.
            if sensitive and not await self.pool.fetchval(
                """SELECT true FROM profiles WHERE uid=$1 AND page=$2 AND can_message
                   AND card_notice IS NOT DISTINCT FROM $3""",
                uid,
                p["page"],
                p["card_notice"],
            ):
                return
            self.turns.check_write()
            result = await self.bot.send_photo(
                chat_id=uid,
                protect_content=sensitive,
                photo=image,
                caption=page.text,
                parse_mode="HTML",
                reply_markup=page.keyboard,
                request_timeout=16,
            )
            accepted = time.monotonic()
            await self.pool.execute(
                """UPDATE profiles SET screen=$2, screen_protected=$3,
                   card_notice=CASE WHEN card_notice=$4 THEN NULL ELSE card_notice END WHERE uid=$1""",
                uid,
                result.message_id,
                sensitive,
                p["card_notice"],
            )
            if rotate and p["screen"] and p["screen"] != result.message_id:
                # The replacement is delivered and persisted. Don't hold the
                # new card's delivery lease during cleanup of the old panel.
                await self.respond(self.retire_panel(uid, p["screen"], p["screen_protected"]))
        else:
            accepted = time.monotonic()
        if hand and result and not rotate and "result" not in hand["state"]:
            # Space edit starts, not the previous ACK plus another full second.
            # The delivery lease still serializes edits, even if the API stalls.
            self.card_edits[uid] = sending
            self.card_edits.move_to_end(uid)
            if len(self.card_edits) > 8192:
                self.card_edits.popitem(last=False)
        else:
            self.card_edits.pop(uid, None)
        if key and getattr(result, "photo", None):
            self.file_ids[key] = result.photo[-1].file_id
            self.file_ids.move_to_end(key)
            if len(self.file_ids) > 768:
                self.file_ids.popitem(last=False)
        return (sending, accepted) if hand is not None else None

    async def retire_panel(self, uid, message_id, protected):
        """Delete only a previous bot-owned dashboard, never a user's message."""
        started = time.monotonic()
        try:
            await self.bot.delete_message(uid, message_id, request_timeout=4)
        except TelegramAPIError, TimeoutError:
            # Telegram can reject deletion of older messages. Replace past secrets
            # with a neutral cover if possible. All old controls are invalidated.
            if protected:
                with rendering.capture(self.renderer):
                    image = await asyncio.to_thread(picture.cover, t("Мои партии"), t("Карточка закрыта"))
                image = await rendering.resolve(image, self.renderer)
                with suppress(TelegramAPIError, TimeoutError):
                    await self.bot.edit_message_media(
                        chat_id=uid,
                        message_id=message_id,
                        request_timeout=4,
                        media=InputMediaPhoto(
                            media=BufferedInputFile(image, filename="closed.jpg"),
                            caption=t("Карточка закрыта. Новая партия ниже."),
                        ),
                    )
        finally:
            self.monitor.timing("cleanup", time.monotonic() - started)

    def defer_turn(self, item, when):
        """An isolated move benefits from one combined edit even in a burst.
        Only collapse consecutive turns, unless the renderers themselves are full.
        Catch-up work cannot keep the system in reduced mode.
        """
        if item.get("frame") != "turn" or item["tries"] or item.get("repair_at") is not None:
            return False
        target = item["target"]
        last = self.turn_edits.pop(target, None)
        self.turn_edits[target] = when
        if len(self.turn_edits) > 8192:
            self.turn_edits.popitem(last=False)
        saturated = self.renderer is not None and self.renderer.waiting >= 2
        if saturated or item.get("queued_s", 0) >= FRAME_LAG:
            self.shed_until = when + FRAME_COOLDOWN
        rapid = item["seq"] > 1 or (last is not None and when - last <= RAPID_TURN)
        return saturated or (rapid and when < self.shed_until)

    async def deliver(self, item, *, interactive=False, controls_only=False):
        target = item["target"]
        retry = None
        now = time.monotonic()
        if item.get("queued_s", 0) > 0.4:
            self.pressure_until = now + 3.0
        if item.get("auto_card") and not item["tries"]:
            last = self.card_edits.get(int(target[2:]))
            interval = 2.5 if not self.media and now < self.pressure_until else 1.0
            if last is not None and (delay := last + interval - now) > 0.01:
                await db.defer_card(self.pool, item, delay)
                asyncio.get_running_loop().call_later(
                    delay, self.media[1].changed.set if self.media else self.signal.set
                )
                return
        if interactive and not item["id"]:
            await db.finish(self.pool, item)
            return
        if (delay := self.turns.blocked - time.monotonic()) > 0:
            await db.finish(self.pool, item, delay)
            return
        try:
            # Stay below the 65 s lease even when an inline download stalls.
            queued = item.get("queued_s", 0)
            busy = not interactive and queued >= 0.25 and self.uploader.client is not None
            if queued >= 1:
                log.info("delivery queue type=%s seconds=%.3f", target[:1], queued)
            frame = item.get("frame", "full")
            snapshot = dict(item) if interactive else None
            if item.get("position"):
                snapshot = item if item.get("auto_card") else dict(item["position"])
            deferred = await asyncio.wait_for(
                self.screen(
                    target,
                    force_media=item.get("repair_at") is not None,
                    busy=busy,
                    frame=item if frame != "full" else None,
                    defer=(interactive and self.outbound is not None)
                    or controls_only
                    or self.defer_turn(item, now),
                    snapshot=snapshot,
                    # Passive jobs can move their due time when taps coalesce.
                    # Include the age of the actual snapshot in the card timer,
                    # without treating intentional spacing as queue overload.
                    queued_s=max(queued, item.get("move_age_s") or 0),
                ),
                48,
            )
            if deferred:
                self.deferred_frames += 1
                delay = 0 if self.outbound else WEBHOOK_FRAME_DELAY if self.media else FRAME_DELAY
                if await self.turns.defer(self.pool, item, delay):
                    if self.outbound:
                        self.outbound("photo")
                        return
                    asyncio.get_running_loop().call_later(
                        delay, self.media[0].changed.set if self.media else self.signal.set
                    )
                else:
                    self.turns.changed.set()
                    self.signal.set()
                log.info("inline frame deferred queue=%.3fs", queued)
                return
        except WritePaused:
            retry = max(0, self.turns.blocked - time.monotonic())
        except TelegramRetryAfter as e:
            self.monitor.events["limited"] += 1
            retry = e.retry_after + 1
            log.warning("delivery rate limited type=%s retry=%ds", target[:1], retry)
            self.turns.throttle(time.monotonic(), retry)
        except TelegramForbiddenError:
            if target.startswith("p:"):
                await self.pool.execute(
                    "UPDATE profiles SET can_message=false,news=false,turn_alerts=false,weekly=false,challenges=false,card_notice=NULL WHERE uid=$1",
                    int(target[2:]),
                )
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
                self.monitor.events["error"] += 1
                log.warning("screen rejected %s reason=%s try=%d", target[:1], kind, item["tries"])
                if item["tries"] < 3 and "not found" not in info:
                    # A definite fetch rejection has no outstanding edit to
                    # race. Retry once immediately with a fresh URL, then back off.
                    fast_retry = (
                        kind == "failed to get http" and target.startswith("m:") and not item["tries"]
                    )
                    retry = 0 if fast_retry else 2 ** item["tries"]
        except TelegramNetworkError, TimeoutError:
            retry = min(40, 2 ** min(6, item["tries"]))
            self.monitor.events["timeout"] += 1
            log.warning("delivery network timeout type=%s retry=%ds", target[:1], retry)
            if target.startswith("m:"):
                # The server may still complete the upload after our timeout.
                # Both retries render the newest revision, never a saved frame.
                await db.finish(self.pool, item, retry, uncertain=True)
                return
        except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
            self.monitor.events["error"] += 1
            log.error("screen %s error %s at %s", target[:1], type(exc).__name__, location(exc))
            if item["tries"] < 5:
                retry = 3 + item["tries"] * 4
        if self.media and retry is None and item.get("position"):
            lane = self.media[int(item["auto_card"])]
            if await lane.settled(self.pool, item):
                return
        if await db.finish(self.pool, item, retry):
            if self.on_turn_ready:
                self.on_turn_ready()
            self.turns.changed.set()
            self.signal.set()
            self.wake_media()

    async def claim_panel(self, inline_only):
        # Never spend a rate-limit wait holding a board lease. Otherwise a
        # queued photo can pin the next keyboard behind every media worker.
        # Only admission is serialized, not rendering or sending.
        async with self.panel_slot:
            while (delay := max(self.turns.blocked, self.next_write) - time.monotonic()) > 0:
                await asyncio.sleep(delay)
            now = time.monotonic()
            pause = self.turns.head_start - now
            # A single broadcast wakes every legacy worker. Remember an
            # empty SELECT for the rest of this wake, never across a signal.
            if self.media:
                if self.signal.is_set():
                    self.empty_polls.clear()
                if now < self.empty_polls.get(inline_only, 0):
                    return None, pause
            self.signal.clear()
            item = await db.claim(
                self.pool,
                inline_only=inline_only,
                background=True,
                urgent_only=pause > 0,
                separate_media=bool(self.media),
            )
            if item:
                now = time.monotonic()
                interval = 1 / self.turns.media_rate(now)
                # Invitations and results arrive in pairs. Save one unused slot
                # during idle time so both recipients can start together. The
                # next claim still pays for the interval, under the same lock.
                if (
                    self.media
                    and item["target"].startswith("p:")
                    and not item["tries"]
                    and self.turns.limit == self.turns.max_active
                    and now
                    >= max(
                        self.pressure_until,
                        self.turns.recover,
                        self.turns.head_start,
                        self.turns.favor_turns_until,
                    )
                ):
                    self.next_write = max(self.next_write, now - interval) + interval
                else:
                    self.next_write = now + interval
            elif self.media:
                self.empty_polls[inline_only] = now + 0.05
            return item, pause

    async def worker(self, *, inline_only=False):
        while True:
            try:
                item, pause = await self.claim_panel(inline_only)
                if item:
                    await self.deliver(item)
                else:
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.signal.wait(), pause if pause > 0 else 1.4)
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
