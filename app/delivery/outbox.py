"""Claim leased work, pace deliveries and schedule safe retries."""

import asyncio
import logging
import time
from contextlib import suppress
from typing import TYPE_CHECKING

from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)

from app import db
from app.delivery.turn_queue import EditUnconfirmed, WritePaused

from .updates import location

if TYPE_CHECKING:
    from .telegram import Runtime

log = logging.getLogger("bot")

FRAME_LAG = 0.40
FRAME_COOLDOWN = 2.0
RAPID_TURN = 3.0
FRAME_DELAY = 0.85
WEBHOOK_FRAME_DELAY = 0.025


def defer_turn(rt: Runtime, item, when):
    """An isolated move benefits from one combined edit even in a burst.
    Only collapse consecutive turns, unless the renderers themselves are full.
    Catch-up work cannot keep the system in reduced mode.
    """
    if item.get("frame") != "turn" or item["tries"] or item.get("repair_at") is not None:
        return False
    target = item["target"]
    last = rt.turn_edits.pop(target, None)
    rt.turn_edits[target] = when
    if len(rt.turn_edits) > 8192:
        rt.turn_edits.popitem(last=False)
    saturated = rt.renderer is not None and rt.renderer.waiting >= 2
    if saturated or item.get("queued_s", 0) >= FRAME_LAG:
        rt.shed_until = when + FRAME_COOLDOWN
    rapid = item["seq"] > 1 or (last is not None and when - last <= RAPID_TURN)
    return saturated or (rapid and when < rt.shed_until)


async def deliver(rt: Runtime, item, *, interactive=False, controls_only=False):
    target = item["target"]
    retry = None
    now = time.monotonic()
    if item.get("queued_s", 0) > 0.4:
        rt.pressure_until = now + 3.0
    if item.get("auto_card") and not item["tries"]:
        last = rt.card_edits.get(int(target[2:]))
        interval = 2.5 if not rt.media and now < rt.pressure_until else 1.0
        if last is not None and (delay := last + interval - now) > 0.01:
            await db.defer_card(rt.pool, item, delay)
            asyncio.get_running_loop().call_later(
                delay, rt.media[1].changed.set if rt.media else rt.signal.set
            )
            return
    if interactive and not item["id"]:
        await db.finish(rt.pool, item)
        return
    if (delay := rt.turns.blocked - time.monotonic()) > 0:
        await db.finish(rt.pool, item, delay)
        return
    try:
        if rt.mirrors:
            destination = await rt.mirrors.destination(rt.pool, item)
            if destination is None:
                # Missing games or offline mirrors must never fall back to another login.
                await db.finish(rt.pool, item)
                return
            rt = destination
        # Stay below the 65 s lease even when an inline download stalls.
        queued = item.get("queued_s", 0)
        busy = not interactive and queued >= 0.25 and rt.uploader.client is not None
        if queued >= 1:
            log.info("delivery queue type=%s seconds=%.3f", target[:1], queued)
        frame = item.get("frame", "full")
        snapshot = dict(item) if interactive else None
        if item.get("position"):
            snapshot = item if item.get("auto_card") else dict(item["position"])
        deferred = await asyncio.wait_for(
            rt.screen(
                target,
                force_media=item.get("repair_at") is not None,
                busy=busy,
                frame=item if frame != "full" else None,
                defer=(interactive and rt.outbound is not None)
                or controls_only
                or rt.defer_turn(item, now),
                snapshot=snapshot,
                # Passive jobs can move their due time when taps coalesce.
                # Include the age of the actual snapshot in the card timer,
                # without treating intentional spacing as queue overload.
                queued_s=max(queued, item.get("move_age_s") or 0),
            ),
            48,
        )
        if deferred:
            rt.deferred_frames += 1
            delay = 0 if rt.outbound else WEBHOOK_FRAME_DELAY if rt.media else FRAME_DELAY
            if await rt.turns.defer(rt.pool, item, delay):
                if rt.outbound:
                    rt.outbound("photo")
                    return
                asyncio.get_running_loop().call_later(
                    delay, rt.media[0].changed.set if rt.media else rt.signal.set
                )
            else:
                rt.turns.changed.set()
                rt.signal.set()
            log.info("inline frame deferred queue=%.3fs", queued)
            return
    except WritePaused:
        retry = max(0, rt.turns.blocked - time.monotonic())
    except TelegramRetryAfter as e:
        rt.monitor.events["limited"] += 1
        retry = e.retry_after + 1
        log.warning("delivery rate limited type=%s retry=%ds", target[:1], retry)
        rt.turns.throttle(time.monotonic(), retry)
    except TelegramForbiddenError:
        if target.startswith("p:"):
            await rt.pool.execute(
                "UPDATE profiles SET can_message=false,news=false,turn_alerts=false,weekly=false,challenges=false,card_notice=NULL WHERE uid=$1 AND bot_id=$2",
                int(target[2:]),
                rt.source_id,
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
            rt.monitor.events["error"] += 1
            log.warning("screen rejected %s reason=%s try=%d", target[:1], kind, item["tries"])
            if item["tries"] < 3 and "not found" not in info:
                # A definite fetch rejection has no outstanding edit to
                # race. Retry once immediately with a fresh URL, then back off.
                fast_retry = (
                    kind == "failed to get http" and target.startswith("m:") and not item["tries"]
                )
                retry = 0 if fast_retry else 2 ** item["tries"]
    except (TelegramNetworkError, TimeoutError) as exc:
        immediate = isinstance(exc, EditUnconfirmed) and not item["tries"]
        retry = 0 if immediate else min(40, 2 ** min(6, item["tries"]))
        rt.monitor.events["timeout"] += 1
        log.warning("delivery network timeout type=%s retry=%ds", target[:1], retry)
        if target.startswith("m:"):
            # The server may still complete the upload after our timeout.
            # Both retries render the newest revision, never a saved frame.
            await db.finish(rt.pool, item, retry, uncertain=True)
            if immediate:
                # A retry is no longer a fresh turn. Wake the regular outbox
                # in its owning process, preserving the lease and repair timer.
                if rt.outbound:
                    rt.outbound("commit", None, False, False)
                else:
                    rt.signal.set()
            return
    except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
        rt.monitor.events["error"] += 1
        log.error("screen %s error %s at %s", target[:1], type(exc).__name__, location(exc))
        if item["tries"] < 5:
            retry = 3 + item["tries"] * 4
    if rt.media and retry is None and item.get("position"):
        lane = rt.media[int(item["auto_card"])]
        if await lane.settled(rt.pool, item):
            return
    if await db.finish(rt.pool, item, retry):
        if rt.on_turn_ready:
            rt.on_turn_ready()
        rt.turns.changed.set()
        rt.signal.set()
        rt.wake_media()


async def claim_panel(rt: Runtime, inline_only):
    # Never spend a rate-limit wait holding a board lease. Otherwise a
    # queued photo can pin the next keyboard behind every media worker.
    # Only admission is serialized, not rendering or sending.
    async with rt.panel_slot:
        while (delay := max(rt.turns.blocked, rt.next_write) - time.monotonic()) > 0:
            await asyncio.sleep(delay)
        now = time.monotonic()
        pause = rt.turns.head_start - now
        # A single broadcast wakes every legacy worker. Remember an
        # empty SELECT for the rest of this wake, never across a signal.
        if rt.media:
            if rt.signal.is_set():
                rt.empty_polls.clear()
            if now < rt.empty_polls.get(inline_only, 0):
                return None, pause
        rt.signal.clear()
        item = await db.claim(
            rt.pool,
            inline_only=inline_only,
            background=True,
            urgent_only=pause > 0,
            separate_media=bool(rt.media),
        )
        if item:
            now = time.monotonic()
            interval = 1 / rt.turns.media_rate(now)
            # Invitations and results arrive in pairs. Save one unused slot
            # during idle time so both recipients can start together. The
            # next claim still pays for the interval, under the same lock.
            if (
                rt.media
                and item["target"].startswith("p:")
                and not item["tries"]
                and rt.turns.limit == rt.turns.max_active
                and now
                >= max(
                    rt.pressure_until,
                    rt.turns.recover,
                    rt.turns.head_start,
                    rt.turns.favor_turns_until,
                )
            ):
                rt.next_write = max(rt.next_write, now - interval) + interval
            else:
                rt.next_write = now + interval
        elif rt.media:
            rt.empty_polls[inline_only] = now + 0.05
        return item, pause


async def worker(rt: Runtime, *, inline_only=False):
    while True:
        try:
            item, pause = await rt.claim_panel(inline_only)
            if item:
                await rt.deliver(item)
            else:
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(rt.signal.wait(), pause if pause > 0 else 1.4)
        except Exception as exc:  # noqa: BLE001 - isolate a failed Telegram operation without logging secrets
            log.error("delivery %s", type(exc).__name__)
            await asyncio.sleep(2)
