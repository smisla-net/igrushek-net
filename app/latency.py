"""Bounded timing histograms. No player, room, content or request labels."""

import asyncio
import logging
import math
from collections import Counter, defaultdict, deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

log = logging.getLogger("bot")
PERIOD = 10
NAMES = {
    "hook": "Вебхук",
    "controls": "Кнопки",
    "photo": "Поле",
    "hand": "Личная карта",
    "hand_prepare": "Подготовка карты",
    "hand_api": "Отправка карты",
    "render": "Рисование",
    "upload": "Отправка",
    "cleanup": "Уборка старой карты",
}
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

    lines = [f"⏱ <b>Задержки за {minutes} мин</b>", ""]
    if hist:
        lines.append("Медиана / p95 / p99 · мс")
        for key, name in NAMES.items():
            if data := hist.get(key):
                values = " / ".join(str(percentile(data, p)) for p in (50, 95, 99))
                lines.append(f"{name}  <b>{values}</b>")
        if any(hist.get(k) for k in ("controls", "photo", "hand")):
            lines.extend(["", "⚡ <b>За секунду</b>"])
        for key in ("controls", "photo", "hand"):
            if data := hist.get(key):
                lines.append(f"{NAMES[key]}  {data.total() - slow(data)} из {data.total()}")
    else:
        lines.append("Пока нет замеров.")
    lines.extend(
        [
            "",
            f"📥 Ждут отправки  {jobs} · пик {max(jobs, peak)}",
            f"Старейшее задание  {age:.1f} с" if jobs else "",
            f"Ошибки  {events['error']} · Таймауты  {events['timeout']} · 429  {events['limited']}",
            f"Пропущено устаревших полей  {events['stale']}",
            f"⚠️ Сводок с предупреждениями  {alarms}" if alarms else "",
            "",
            "<i>p95 показывает, за сколько успели 95% обновлений. Учитываем очередь и ответ Telegram. Данные обновляются каждые 10 с.</i>",
        ]
    )
    return "\n".join(lines).replace("\n\n\n", "\n\n")
