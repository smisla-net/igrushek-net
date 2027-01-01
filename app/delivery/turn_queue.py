"""Concurrent inline edits for independent turns, with durable PostgreSQL leases."""

import asyncio
import logging
import time
from collections import deque
from contextlib import suppress

from app import db

log = logging.getLogger("bot")

# Leave room in the shared Bot API session for answers, media and polling.
# This is a local traffic budget for interactive edits, not a Telegram quota.
MAX_ACTIVE = 48
BURST = 300
REFILL = 24
MEDIA_RATE = 23
TRANSFER = 17
DIRECT_BOARDS = 5


class WritePaused(Exception):
    """Another request received a retry_after while this job was preparing."""


class EditUnconfirmed(TimeoutError):
    """The first edit of a leased Mini board lost its Telegram response."""


class TurnQueue:
    def __init__(self, max_active=MAX_ACTIVE, *, webhook=False):
        self.webhook = webhook
        self.on_block = None
        self.changed = asyncio.Event()
        self.active = 0
        self.peak = 0
        self.max_active = self.limit = max_active
        self.credit = BURST
        self.updated = 0.0
        self.blocked = 0.0
        self.recover = 0.0
        self.congested_until = 0.0
        self.taps = deque(maxlen=10)
        self.head_start = 0.0
        self.starts = deque(maxlen=36)
        self.favor_turns_until = 0.0
        self.settling = []

    async def defer(self, pool, item, seconds):
        if self.active <= DIRECT_BOARDS:
            return await db.defer_photo(pool, item, seconds)
        # Group completed sends, never the edits themselves. An interrupted
        # group keeps its ordinary leases so recovery can replay the edits.
        group = self.settling
        future = asyncio.get_running_loop().create_future()
        group.append((item, future))
        if len(group) == 1:
            try:
                await asyncio.sleep(0.002)
                self.settling = []
                done = await db.defer_photos(pool, [row for row, _ in group], seconds)
                for row, waiter in group:
                    if not waiter.done():
                        waiter.set_result(row["target"] in done)
            finally:
                if self.settling is group:
                    self.settling = []
                for _, waiter in group:
                    if not waiter.done():
                        waiter.cancel()
        return await future

    def reserve(self, now, count):
        """Under sustained demand lend part of the media budget to keyboards."""
        self.credit = max(0, self.credit - count)
        self.starts.extend([now] * count)
        if len(self.starts) == self.starts.maxlen and now - self.starts[0] <= 1:
            self.favor_turns_until = now + 1

    def media_rate(self, now):
        return MEDIA_RATE - TRANSFER if now < self.favor_turns_until else MEDIA_RATE

    def refill(self, now):
        # Webhook turns have separate readers for hands and photos. The
        # legacy shared write budget would stall keyboards after one burst.
        if self.webhook:
            return min(110, self.limit * 2)
        return min(REFILL + MEDIA_RATE - self.media_rate(now), self.limit * 2)

    def tap(self, now):
        """Reserve the start of a burst for controls, including the first batch.

        Cap this pause at 850 ms in any five seconds so sustained play cannot
        indefinitely starve catch-up images and automatic hands.
        """
        self.taps.append(now)
        if (
            len(self.taps) == self.taps.maxlen
            and now - self.taps[0] <= 0.05
            and (not self.head_start or now >= self.head_start + (4.88 if self.webhook else 4.15))
        ):
            self.head_start = now + (0.12 if self.webhook else 0.85)

    def throttle(self, now, delay, *, remote=False):
        """Observe the complete retry_after, including for previously reserved slots."""
        self.blocked = max(self.blocked, now + delay)
        self.limit = 1
        self.credit = 1
        self.starts.clear()
        self.favor_turns_until = 0.0
        self.updated = self.blocked
        self.recover = self.blocked + 2
        if self.on_block and not remote:
            self.on_block(self.blocked)
        self.changed.set()

    def check_write(self):
        if self.blocked and self.blocked > time.monotonic():
            raise WritePaused

    def available(self, now):
        if now < self.blocked:
            return 0
        if self.limit < self.max_active and now >= self.recover:
            self.limit = min(self.max_active, self.limit * 2)
            self.recover = now + 2
        self.credit = min(BURST, self.credit + max(0, now - self.updated) * self.refill(now))
        self.updated = now
        return max(0, min(int(self.credit), self.limit - self.active))

    async def _send(self, deliver, item, controls_only):
        try:
            await deliver(item, interactive=True, controls_only=controls_only)
        except Exception as exc:  # noqa: BLE001 - A database failure leaves the lease recoverable.
            log.error("turn delivery %s", type(exc).__name__)
        finally:
            if self.active >= self.limit:
                self.changed.set()
            self.active -= 1

    async def run(self, pool, deliver):
        # One reader claims a batch without a polling storm from idle workers.
        # Never prefetch work that cannot start immediately.
        async with asyncio.TaskGroup() as group:
            while True:
                self.changed.clear()
                now = time.monotonic()
                slots = self.available(now)
                if slots:
                    try:
                        batch = await db.claim_turns(pool, slots)
                    except Exception as exc:  # noqa: BLE001 - Keep polling after a transient DB failure.
                        log.error("turn claim %s", type(exc).__name__)
                        await asyncio.sleep(1)
                        continue
                    if batch:
                        self.reserve(time.monotonic(), len(batch))
                        self.active += len(batch)
                        self.peak = max(self.peak, self.active)
                        # A backlog of leased media can otherwise keep the
                        # loop too busy to admit the next round of controls.
                        if self.active >= 24 or batch[0]["queued_s"] > 0.10:
                            self.congested_until = time.monotonic() + 0.8
                        busy = self.active > DIRECT_BOARDS or time.monotonic() < self.head_start
                        for item in batch:
                            group.create_task(self._send(deliver, item, busy))
                        if len(batch) == slots:
                            continue
                if now < self.blocked:
                    await asyncio.sleep(self.blocked - now)
                elif self.credit < 1:
                    await asyncio.sleep((1 - self.credit) / self.refill(now))
                else:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self.changed.wait(), 0.5)
