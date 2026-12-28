"""Bounded readers for existing game messages. No invitation or broadcast traffic."""

import asyncio
import logging
import time
from contextlib import suppress

from app import db

log = logging.getLogger("bot")


class MediaLane:
    """Claim only work we can start now. Share the keyboard queue's flood circuit."""

    def __init__(self, turns, *, cards):
        self.turns = turns
        self.cards = cards
        self.changed = asyncio.Event()
        # One public and up to two private edits per turn. These are local
        # ceilings, not guaranteed Bot API quotas. Reserve independent slots.
        self.capacity = min(turns.max_active, 62 if cards else 48)
        self.rate = 220 if cards else 110
        self.active = 0
        self.updated = 0.0
        self.credit = self.capacity
        self.settling = []
        self.checks = []

    async def current_hand(self, pool, uid, hand):
        group = self.checks
        future = asyncio.get_running_loop().create_future()
        group.append(((uid, hand["id"], hand["version"]), future))
        if len(group) == 1:
            try:
                if self.active >= 8:
                    await asyncio.sleep(0.012)
                self.checks = []
                valid = await db.current_hands(pool, [check for check, _ in group])
                for i, (_, waiter) in enumerate(group):
                    if not waiter.done():
                        waiter.set_result(i in valid)
            except BaseException:
                # A failed check must retry the delivery, never count as stale.
                if self.checks is group:
                    self.checks = []
                for _, waiter in group[1:]:
                    if not waiter.done():
                        waiter.set_exception(RuntimeError("card validation unavailable"))
                raise
        return await future

    async def settled(self, pool, item):
        """Group successful writes under load, leaving retries to the normal path."""
        if self.active < 8:
            return False
        group = self.settling
        future = asyncio.get_running_loop().create_future()
        group.append((item, future))
        if len(group) == 1:
            try:
                await asyncio.sleep(0.012)
                self.settling = []
                done = await db.finish_media(pool, [row for row, _ in group])
                for row, waiter in group:
                    if not waiter.done():
                        waiter.set_result(row["target"] in done)
            finally:
                if self.settling is group:
                    self.settling = []
                for _, waiter in group:
                    if not waiter.done():
                        waiter.set_result(False)
        return await future

    def available(self, now):
        if self.turns.on_block and self.turns.limit < self.turns.max_active:
            self.turns.available(now)
        if now < max(self.turns.blocked, self.turns.head_start):
            self.credit = 1
            self.updated = max(self.turns.blocked, self.turns.head_start)
            return 0
        # A retry_after drops both concurrency and replenishment. TurnQueue
        # restores them gradually even if there are no new taps.
        limit = min(self.capacity, self.turns.limit)
        if now < self.turns.congested_until:
            # Bound work before leasing. Intermediate drawings can coalesce,
            # but both streams retain slots even during a continuous burst.
            limit = min(limit, 14 if self.cards else 10)
        rate = min(self.rate, limit * 4)
        self.credit = min(limit, self.credit + max(0, now - self.updated) * rate)
        self.updated = now
        return max(0, min(int(self.credit), limit - self.active))

    async def _deliver(self, deliver, item):
        try:
            await deliver(item)
        except Exception as exc:  # noqa: BLE001 - an interrupted lease is recoverable.
            log.error("media delivery %s", type(exc).__name__)
        finally:
            # Empty slots were already checked by the reader. Only wake it
            # when a full lane becomes available, or a new job is published.
            if (
                self.active >= min(self.capacity, self.turns.limit)
                or time.monotonic() < self.turns.congested_until
            ):
                self.changed.set()
            self.active -= 1

    async def run(self, pool, deliver):
        async with asyncio.TaskGroup() as group:
            while True:
                if self.active >= 8 and self.changed.is_set():
                    # Combine simultaneous commits into one bounded lease query.
                    await asyncio.sleep(0.012)
                self.changed.clear()
                now = time.monotonic()
                slots = self.available(now)
                if slots:
                    try:
                        batch = await db.claim_media(pool, slots, cards=self.cards)
                    except Exception as exc:  # noqa: BLE001 - retry transient DB failures.
                        log.error("media claim %s", type(exc).__name__)
                        await asyncio.sleep(1)
                        continue
                    self.active += len(batch)
                    self.credit -= len(batch)
                    for item in batch:
                        group.create_task(self._deliver(deliver, item))
                    if len(batch) == slots:
                        continue
                pause = max(self.turns.blocked, self.turns.head_start) - now
                if pause > 0:
                    await asyncio.sleep(pause)
                elif self.credit < 1:
                    await asyncio.sleep((1 - self.credit) / min(self.rate, self.turns.limit * 4))
                else:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self.changed.wait(), 0.35)
