"""Bounded timing histograms. No player, room, content or request labels."""

import asyncio
import logging
import math
from collections import Counter, defaultdict, deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

from app.locales import msg

log = logging.getLogger("bot")
PERIOD = 10
METRICS = ("hook", "controls", "photo", "hand", "hand_prepare", "hand_api", "render", "upload", "cleanup")
QUEUE = """SELECT count(*) AS jobs,
    coalesce(max(extract(epoch FROM (now()-due))),0)::float AS age
    FROM delivery WHERE due <= now() AND leased_until < now()"""


def percentile(hist, rank):
    threshold = math.ceil(hist.total() * rank / 100)
    for ms, count in sorted(hist.items()):
        threshold -= count
        if threshold <= 0:
            return ms
    return 0


def slow(hist):
    return sum(n for ms, n in hist.items() if ms > 1000)


class Monitor:
    def __init__(self):
        self.hist = defaultdict(Counter)
        self.events = Counter()
        self.pending = deque(maxlen=6)

    def timing(self, key, seconds):
        # Upper bounds. Keep the one-second threshold exact.
        ms = max(0, math.ceil(seconds * 1000))
        step = 10 if ms <= 2000 else 100
        self.hist[key][min(60000, (ms + step - 1) // step * step)] += 1

    def collect(self, source, jobs=0, age=0):
        hist, events = self.hist, self.events
        self.hist, self.events = defaultdict(Counter), Counter()
        if not (hist or events or jobs):
            return
        reasons = []
        for key, data in hist.items():
            if max(data) >= 3000 or (data.total() >= 3 and percentile(data, 95) > 1000):
                reasons.append(key)
        if age >= 2:
            reasons.append("queue")
        reasons.extend(key for key in ("error", "timeout", "limited") if events[key])
        if reasons:
            log.warning(
                "delivery latency source=%s slow=%s jobs=%d age_s=%.2f",
                source,
                ",".join(reasons),
                jobs,
                age,
            )
        if len(self.pending) == self.pending.maxlen:
            log.warning("latency buffer full, retiring oldest summary")
        self.pending.append(
            (
                datetime.now(UTC),
                source,
                {
                    "ms": dict(hist),
                    "events": events,
                    "jobs": jobs,
                    "age": round(age, 2),
                    "alert": bool(reasons),
                },
            )
        )

    async def flush(self, pool, source, *, cleanup=False):
        # Only this coroutine does I/O. Recording a tap never acquires a connection.
        try:
            async with asyncio.timeout(2):
                jobs, age = (0, 0) if source == "media" else await pool.fetchrow(QUEUE)
                self.collect(source, jobs, age)
                while self.pending:
                    await pool.execute(
                        """INSERT INTO latency_samples(sampled,source,summary)
                           VALUES($1,$2,$3) ON CONFLICT DO NOTHING""",
                        *self.pending[0],
                    )
                    self.pending.popleft()
                if cleanup:
                    await pool.execute(
                        "DELETE FROM latency_samples WHERE sampled < now()-interval '24 hours'"
                    )
        except Exception as exc:  # noqa: BLE001 - monitoring cannot stop game delivery
            log.warning("latency storage %s", type(exc).__name__)

    @asynccontextmanager
    async def watch(self, pool, source):
        stop = asyncio.Event()

        async def loop():
            ticks = 0
            while not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), PERIOD)
                except TimeoutError:
                    pass
                await self.flush(pool, source, cleanup=source != "media" and ticks % 360 == 0)
                ticks += 1

        task = asyncio.create_task(loop())
        try:
            yield
        finally:
            stop.set()
            await task
            # The loop may exit before its first tick or mid-write, with
            # newer measurements left behind after the histogram swap.
            if self.hist or self.events or self.pending:
                await self.flush(pool, source)


async def report(pool, minutes):
    jobs, age = await pool.fetchrow(QUEUE)
    rows = await pool.fetch(
        "SELECT summary FROM latency_samples WHERE sampled >= now()-$1::interval",
        timedelta(minutes=minutes),
    )
    hist = defaultdict(Counter)
    events = Counter()
    peak = alarms = 0
    for row in rows:
        summary = row["summary"]
        for key, data in summary["ms"].items():
            hist[key].update({int(ms): n for ms, n in data.items()})
        events.update(summary["events"])
        peak = max(peak, summary["jobs"])
        alarms += int(summary["alert"])

    lines = [msg("admin.latency_heading", minutes=minutes), ""]
    if hist:
        lines.append(msg("admin.latency_percentiles"))
        for key in METRICS:
            if data := hist.get(key):
                values = " / ".join(str(percentile(data, p)) for p in (50, 95, 99))
                lines.append(f"{msg('admin.metric_' + key)}  <b>{values}</b>")
        if any(hist.get(k) for k in ("controls", "photo", "hand")):
            lines.extend(["", msg("admin.latency_second")])
        for key in ("controls", "photo", "hand"):
            if data := hist.get(key):
                lines.append(
                    msg(
                        "admin.latency_ratio",
                        metric=msg("admin.metric_" + key),
                        fast=data.total() - slow(data),
                        total=data.total(),
                    )
                )
    else:
        lines.append(msg("admin.latency_empty"))
    lines.extend(
        [
            "",
            msg("admin.queue", jobs=jobs, peak=max(jobs, peak)),
            msg("admin.oldest", age=age) if jobs else "",
            msg(
                "admin.errors",
                errors=events["error"],
                timeouts=events["timeout"],
                limited=events["limited"],
            ),
            msg("admin.stale", count=events["stale"]),
            msg("admin.alarms", count=alarms) if alarms else "",
            "",
            msg("admin.latency_hint"),
        ]
    )
    return "\n".join(lines).replace("\n\n\n", "\n\n")
