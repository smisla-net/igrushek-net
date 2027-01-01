"""Shared boards: immediate controls, staged JPEGs and protection against obsolete edits."""

import asyncio
import json
import logging
import time
from contextlib import suppress
from hashlib import sha256
from typing import TYPE_CHECKING

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import InputMediaPhoto

from app import db
from app.delivery import mini_covers
from app.delivery.turn_queue import EditUnconfirmed, WritePaused
from app.graphics import brand, rendering
from app.locales import msg, using
from app.play import mini, mini_photo, rooms

if TYPE_CHECKING:
    from .telegram import Runtime

log = logging.getLogger("bot")

PREVIEW_DELAY = 0.16
RECHECK_DELAY = 1.0
# A normal complete photo edit takes about 0.5 s. Only a still-unread
# one-off URL can be retired safely if the download hasn't even begun.
FETCH_START_LIMIT = 1.35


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


async def show(rt: Runtime, key, *, force_media, busy, frame, defer, snapshot, queued_s):
    m = snapshot
    if m is None:
        m = await db.frame_match(rt.pool, frame) if frame else await db.game_by_id(rt.pool, key)
    if not m or m.get("bot_id", 0) != rt.source_id:
        return
    if force_media:
        rt.last_frame.pop(m["inline_id"], None)
    started = time.monotonic()
    with using(m.get("locale", "ru")):
        if mini.enabled(m):
            if len(m["users"]) != 2:
                return
            field = mini_photo.wants_image(m)
            if field and rt.outbound:
                # Only the media process owns the Telegram upload session.
                # Pass the lease on without first publishing an empty board.
                return True
            shown = await _mini_board(rt, m, frame=frame)
            if shown is None:
                return
            elapsed = queued_s + time.monotonic() - started
            rt.monitor.timing("controls", elapsed)
            if shown:
                rt.monitor.timing("photo", elapsed)
            return
        if defer:
            if await rt.quick_controls(m, waiting=True, due_at=started - queued_s):
                return True
            if rt.outbound:
                return True
        catchup = frame and frame["frame"] == "photo"
        if catchup:
            # A repeated JPEG must still clear the waiting notice.
            rt.last_frame.pop(m["inline_id"], None)
        ready = await rt.board(m, busy=busy, catchup=bool(catchup), due_at=started - queued_s)
    sent = time.monotonic()
    if ready is not None:
        rt.monitor.timing("render", ready - started)
        rt.monitor.timing("upload", sent - ready)
        rt.monitor.timing("photo", queued_s + sent - started)
        log.info(
            "inline board=%.3fs media=%.3fs game=%s cycle_ms=%d",
            sent - started,
            sent - ready,
            m.get("game", "unknown"),
            round(1000 * (queued_s + sent - started)),
        )
        if catchup and rt.on_turn_ready:
            log.info("photo cycle_ms=%d", round((frame["queued_s"] + sent - started) * 1000))
        if sent - started >= 3:
            log.warning(
                "slow inline edit render=%.2fs api=%.2fs",
                ready - started,
                sent - ready,
            )


async def _mini_board(rt: Runtime, m, *, frame=None):
    """Return whether a live field was published, or None for a stale frame."""
    field = mini_photo.wants_image(m)
    pilot = m["game"] in mini_photo.GAMES
    rich = pilot or m["state"]["_mini"] == "rich"
    slide = None
    if field:
        # Only public fields may be staged. Rich inline edits require an
        # existing file ID and let the same message switch back to plain keys.
        started = time.monotonic()
        with rendering.capture(rt.renderer):
            page = await asyncio.to_thread(mini.render, m, rt.username)
        primary = rt.fields.draw(m["id"], page.image, rt.renderer)
        if page.slide:
            jpeg, second = await asyncio.gather(
                primary, rt.fields.draw(m["id"] + ":2", page.slide, rt.renderer)
            )
        else:
            jpeg = await primary
        ready = time.monotonic()
        rt.monitor.timing("render", ready - started)
        if page.slide:
            fid, slide = await asyncio.gather(
                rt.uploader.prepare(jpeg, field=True), rt.uploader.prepare(second, field=True)
            )
        else:
            fid = await rt.uploader.prepare(jpeg, field=True)
        rt.monitor.timing("upload", time.monotonic() - ready)
        if not fid:
            rich = False
            page = mini.render(m, rt.username, fallback=True)
    else:
        fid = None
        page = mini.render(m, rt.username)
    refreshed = False
    # The edit only carries text, button data and previously staged file IDs.
    # Bound the first round trip only. Never repeat the game action itself.
    first_edit = (
        m["game"] in mini_photo.GAMES
        and frame is not None
        and not frame.get("tries")
        and not frame.get("repair_at")
    )
    while True:
        if field and frame and not await db.frame_match(rt.pool, frame):
            rt.monitor.events["stale"] += 1
            return None
        rt.turns.check_write()
        try:
            await rt.bot.edit_message_text(
                inline_message_id=m["inline_id"],
                text=None if rich else page.text,
                rich_message=mini_covers.message(
                    page.text,
                    fid,
                    field=field,
                    slide=slide,
                    after_header=field and m["game"] in mini_photo.BELOW_TITLE,
                )
                if rich
                else None,
                parse_mode=None if rich else "HTML",
                reply_markup=page.keyboard,
                request_timeout=1.5 if first_edit else 4,
            )
            return field and rich
        except TelegramNetworkError, TimeoutError:
            if first_edit:
                raise EditUnconfirmed from None
            raise
        except TelegramBadRequest as exc:
            problem = exc.message.lower()
            if "not modified" in problem:
                return field and rich
            if not rich or "message to edit not found" in problem or "can't be edited" in problem:
                raise
            if slide:
                # Older Rich parsers may accept an image but reject a slideshow.
                # Keep the primary field, controls and round summary together.
                if "file reference" in problem.replace("_", " "):
                    rt.uploader.discard(slide)
                slide = None
                continue
            if field:
                rt.uploader.discard(fid)
                if not refreshed and "file reference" in problem.replace("_", " "):
                    refreshed = True
                    fresh = await rt.uploader.prepare(jpeg, field=True)
                    if fresh and fresh != fid:
                        fid = fresh
                        continue
                fid = None
            log.warning("Rich board rejected, using text controls game=%s", m["game"])
            page = mini.render(m, rt.username, fallback=True)
            rich = False


def _page_key(m):
    # Include same-version edits (rematch, names, choices) without keeping
    # raw game secrets in the public page cache.
    fields = ("id", "game", "users", "names", "version", "locale", "state", "replay", "direct")
    return sha256(json.dumps([m.get(k) for k in fields], sort_keys=True).encode()).digest()


async def quick_controls(rt: Runtime, m, started_edit=None, *, waiting=False, page=None, due_at=None):
    """Publish the turn before Telegram even starts fetching the board."""
    started = time.monotonic()
    try:
        if page is None:
            with rendering.capture(rt.renderer):
                if waiting and rt.renderer and rt.media and m.get("game") in OPEN_FIELDS:
                    # Capture just the drawing instructions alongside the
                    # keyboard. No Pillow work before the button edit.
                    token = brand.variant.set(match_variant(m["id"]))
                    try:
                        page = await asyncio.to_thread(rooms.render, m, rt.username, compact=True)
                    finally:
                        brand.variant.reset(token)
                    key = m["inline_id"]
                    rt.prepared[key] = (started, _page_key(m), page)
                    rt.prepared.move_to_end(key)
                    if len(rt.prepared) > 96:
                        rt.prepared.popitem(last=False)
                else:
                    page = await asyncio.to_thread(rooms.render, m, rt.username, controls_only=True)
    finally:
        if started_edit:
            started_edit.set()
    try:
        if m.get("version") == 1 and m["inline_id"] not in rt.last_frame:
            # A guest can join a text invitation before its first photo.
            rt.turns.check_write()
            await rt.bot.edit_message_text(
                text=page.text,
                parse_mode="HTML",
                inline_message_id=m["inline_id"],
                reply_markup=page.keyboard,
                request_timeout=3,
            )
        else:
            await _caption(rt, m["inline_id"], page, waiting=waiting)
    except TelegramBadRequest as exc:
        if "not modified" not in exc.message.lower():
            rt.monitor.events["error"] += 1
            return False
    except TelegramNetworkError, TimeoutError:
        rt.monitor.events["timeout"] += 1
        return False
    # Both the separate keyboard lane and edits overlapping a JPEG finish
    # here. Record the clock before waiting for the image in either case.
    finished = time.monotonic()
    elapsed = finished - (started if due_at is None else due_at)
    rt.monitor.timing("controls", elapsed)
    log.info("inline controls=%.3fs cycle_ms=%d", finished - started, round(1000 * elapsed))
    return True


async def board(rt: Runtime, m, *, busy=False, catchup=False, due_at=None):
    # Only one worker holds this target's lease. A later commit increments
    # delivery.seq, so skipping an obsolete render cannot lose the new turn.
    inline_id = m["inline_id"]
    token = brand.variant.set(match_variant(m["id"]))
    wake = rt.changed[inline_id] = asyncio.Event()
    controls = None
    try:
        direct = not catchup and not busy and len(m.get("users", [])) == 2
        prepared = rt.prepared.pop(inline_id, None)
        if direct and not rt.renderer:
            started_edit = asyncio.Event()
            controls = asyncio.create_task(rt.quick_controls(m, started_edit, due_at=due_at))
        if catchup and prepared and time.monotonic() - prepared[0] < 2 and prepared[1] == _page_key(m):
            page = prepared[2]
        else:
            with rendering.capture(rt.renderer):
                page = await asyncio.to_thread(rooms.render, m, rt.username, compact=True)
        if direct and rt.renderer:
            started_edit = asyncio.Event()
            controls = asyncio.create_task(rt.quick_controls(m, started_edit, page=page, due_at=due_at))
        if rt.media and rt.renderer and (rt.on_turn_ready or m.get("game") in OPEN_FIELDS):
            page.image = await rt.fields.draw(m["id"], page.image, rt.renderer)
        else:
            page.image = await rendering.resolve(page.image, rt.renderer)
        if controls:
            # Start the caption first but overlap its network round trip
            # with the photo carrying exactly the same controls.
            await started_edit.wait()
            if controls.done():
                controls.result()
        # The separate owner validates the revision at upload time.
        # Local delivery still validates deferred work here.
        if wake.is_set() or (catchup and rt.on_turn_ready is None):
            latest = await db.game_by_id(rt.pool, m["id"])
            if latest and _revision(latest) != _revision(m):
                rt.monitor.events["stale"] += 1
                return
        ready = time.monotonic()
        applied = await rt.inline_screen(m, page, controls=controls, busy=busy, controls_sent=catchup)
        if applied is False:
            rt.monitor.events["stale"] += 1
            return
        if applied is None:
            return
        return ready
    finally:
        rt.changed.pop(inline_id, None)
        brand.variant.reset(token)
        if controls:
            await asyncio.gather(controls, return_exceptions=True)


def _revision(m):
    return m.get("version"), m.get("state", {}).get("_choice")


def warm_board(rt: Runtime, m):
    """Use a committed card snapshot to prepare the public JPEG during the keyboard edit."""
    inline = m.get("inline_id")
    now = time.monotonic()
    if (
        not inline
        or mini.enabled(m)
        or not rt.on_turn_ready
        or now < max(rt.pressure_until, rt.next_warm, rt.turns.blocked)
        or not rt.renderer
        or rt.uploader.client is None
        or rt.renderer.waiting
        or inline in rt.changed
        or len(rt.warming) >= 4
        or any(lane.active > 4 for lane in rt.media)
        or "result" in m["state"]
        or "_contest" in m["state"]
    ):
        return
    key = _page_key(m)
    if key in rt.warming or key in rt.warmed:
        return
    # Spend spare capacity only. A burst across rooms must keep all
    # ordinary delivery slots even before renderer backlog is visible.
    rt.next_warm = now + 0.25
    rt.warmed[key] = None
    if len(rt.warmed) > 96:
        rt.warmed.popitem(last=False)
    rt.warming[key] = asyncio.create_task(_warm_board(rt, m, key))


async def _warm_board(rt: Runtime, m, key):
    # Never reuse a personal page, its viewer, its image or its locale.
    # Staging alone cannot edit a message. Only the outbox owns publication.
    token = brand.variant.set(match_variant(m["id"]))
    try:
        with using(m.get("locale", "ru")), rendering.capture(rt.renderer):
            page = await asyncio.to_thread(rooms.render, m, rt.username, compact=True)
        jpeg = await rt.fields.draw(m["id"], page.image, rt.renderer)
        fid = await rt.uploader.prepare(jpeg)
        return sha256(jpeg).digest(), fid
    except Exception as exc:  # noqa: BLE001 - optional work never breaks delivery
        log.info("public preparation skipped %s", type(exc).__name__)
        return None
    finally:
        rt.warming.pop(key, None)
        brand.variant.reset(token)


async def inline_screen(rt: Runtime, m, page, *, controls_sent=False, controls=None, busy=False):
    """Keep buttons responsive even if Telegram stalls downloading a JPEG.

    Only the owner of the target's outbox lease edits this message. Never
    abandon a live media request to race another media edit against it.
    While waiting, publish the caption and actual keyboard without the
    image fetch. A newer move stays queued until the old edit has settled.
    """
    inline_id = m["inline_id"]
    digest = sha256(page.image).digest()
    if rt.last_frame.get(inline_id) == digest:
        if controls_sent or (controls and await controls):
            return
        # A new keyboard revision, e.g. after opening the reply composer.
        try:
            await _caption(rt, inline_id, page)
            return
        except TelegramBadRequest as exc:
            if "not modified" in exc.message.lower():
                return
            rt.last_frame.pop(inline_id, None)
    rt.last_frame.pop(inline_id, None)
    edit = asyncio.create_task(_publish_photo(rt, m, page, controls_sent, controls))
    preview = None
    wake = rt.changed.get(inline_id)
    pending_wake = None
    initial = _revision(m)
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
            latest = await db.game_by_id(rt.pool, m["id"])
            if not latest or latest["inline_id"] != inline_id or edit.done():
                break
            revision = _revision(latest)
            if revision == preview or (controls_sent and revision == initial):
                continue
            if revision != initial:
                with rendering.capture(rt.renderer):
                    page = await asyncio.to_thread(rooms.render, latest, rt.username, controls_only=True)
            if edit.done():
                break
            try:
                # A staged edit carries the exact same controls. Do not
                # add a transient notice and a third edit on every busy turn.
                if busy and revision == initial:
                    await _caption(rt, inline_id, page)
                    controls_sent = True
                else:
                    await _caption(rt, inline_id, page, waiting=True)
                    preview = revision
            except TelegramRetryAfter as exc:
                rt.monitor.events["limited"] += 1
                rt.turns.throttle(time.monotonic(), exc.retry_after + 1)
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
                    await _caption(rt, inline_id, page, waiting=True)
            raise
    finally:
        if pending_wake is not None:
            pending_wake.cancel()
            await asyncio.gather(pending_wake, return_exceptions=True)
        if not edit.done():
            edit.cancel()
        await asyncio.gather(edit, return_exceptions=True)
    rt.last_frame[inline_id] = digest
    if len(rt.last_frame) > 2048:
        rt.last_frame.popitem(last=False)
    if preview is not None:
        # The caption request can finish after the media request. Clear
        # the temporary notice, also restoring any newer keyboard.
        try:
            await _caption(rt, inline_id, page)
        except TelegramBadRequest as exc:
            if "not modified" not in exc.message.lower():
                raise

    return True


async def _publish_photo(rt: Runtime, m, page, controls_sent, controls=None):
    """Retry only if Telegram could not possibly apply the original image."""
    inline_id = m["inline_id"]
    if rt.uploader.client is not None:
        pending = rt.warming.get(_page_key(m)) if rt.warming else None
        staged = await asyncio.shield(pending) if pending else None
        if staged and staged[0] == sha256(page.image).digest():
            fid = staged[1]
        else:
            fid = await rt.uploader.prepare(page.image)
        # Staging is side-effect free for the chat. A tap received while
        # staging makes it safe to discard this image before editing.
        if not await _current(rt, m):
            return False
        if fid:
            started = asyncio.get_running_loop().time()
            try:
                result = await _edit_photo(rt, inline_id, page, fid)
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
                rt.uploader.reject(page.image)
                if not await _current(rt, m):
                    return False
            else:
                log.info(
                    "photo file_id ms=%d", round(1000 * (asyncio.get_running_loop().time() - started))
                )
                return result
    elif controls_sent and rt.on_turn_ready and not await _current(rt, m):
        # No staging in the HTTPS path. Check right before creating a URL.
        return False
    for attempt in range(2):
        try:
            with rt.photos.publication(page.image) as url:
                request = _edit_photo(rt, inline_id, page, url)
                if attempt:
                    return await request
                sending = asyncio.ensure_future(request)
                try:
                    await asyncio.wait({sending}, timeout=FETCH_START_LIMIT)
                    now = asyncio.get_running_loop().time()
                    if sending.done() or now < rt.next_rescue or not rt.photos.revoke_unread(url):
                        return await sending
                    # Revoke before cancellation. Closing the Bot API HTTP
                    # request alone cannot stop an edit on Telegram's side.
                    rt.next_rescue = now + 2.0
                finally:
                    if not sending.done():
                        sending.cancel()
                        await asyncio.gather(sending, return_exceptions=True)
        except TelegramBadRequest as exc:
            if attempt or "failed to get http" not in exc.message.lower():
                raise
            if not controls_sent and not (controls and await controls):
                raise
            if not await _current(rt, m):
                raise
            log.info("retrying rejected inline photo with live controls")
            continue
        if not await _current(rt, m):
            return False
        log.info("retrying unread inline photo")


async def _edit_photo(rt: Runtime, inline_id, page, ref):
    rt.turns.check_write()
    return await rt.bot.edit_message_media(
        media=InputMediaPhoto(media=ref, caption=page.text, parse_mode="HTML"),
        inline_message_id=inline_id,
        reply_markup=page.keyboard,
        request_timeout=32,
    )


async def _current(rt: Runtime, m):
    latest = await db.game_by_id(rt.pool, m["id"])
    return latest and latest["inline_id"] == m["inline_id"] and _revision(latest) == _revision(m)


async def _caption(rt: Runtime, inline_id, page, *, waiting=False):
    text = page.text
    note = msg("ui.image_loading_buttons_are_ready")
    if waiting and len((text + note).encode("utf-16-le")) <= 2048:
        text += note
    rt.turns.check_write()
    await rt.bot.edit_message_caption(
        caption=text,
        parse_mode="HTML",
        inline_message_id=inline_id,
        reply_markup=page.keyboard,
        request_timeout=3,
    )
