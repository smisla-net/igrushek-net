"""Timing and placement must not affect the delivery contract."""

import asyncio
import os
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.delivery import latency, media_worker
from app.delivery.telegram import Runtime
from app.management import admin
from app.model import Invalid


def test_one_second_boundary_and_weighted_percentiles():
    monitor = latency.Monitor()
    for delay in (0.0, 0.141, 0.9999, 1, 1.00001, 180):
        monitor.timing("photo", delay)
    histogram = monitor.hist["photo"]
    assert latency.slow(histogram) == 2
    assert histogram[1000] == 2 and max(histogram) == 60000
    assert latency.percentile(Counter({20: 95, 1210: 4, 1400: 1}), 95) == 20
    assert latency.percentile(Counter({20: 95, 1210: 4, 1400: 1}), 99) == 1210


async def test_admin_merges_process_histograms_and_expires_old_samples(sql, monkeypatch, caplog):
    monkeypatch.setenv("BOT_ADMIN_IDS", "11")
    await sql.execute("""INSERT INTO latency_samples VALUES
        (now()-interval '26 hours','media','{}');
        INSERT INTO delivery(target,due) VALUES('m:sample', now()-interval '3 seconds'),
                                              ('m:later', now()+interval '1 hour');
        INSERT INTO delivery(target,leased_until) VALUES('p:1234', now()+interval '1 minute')""")
    monitor = latency.Monitor()
    monitor.timing("controls", 0.17)
    monitor.events["timeout"] += 1
    await monitor.flush(sql, "receiver", cleanup=True)
    for value in (0.4, 0.4, 1.1):
        monitor.timing("photo", value)
    await monitor.flush(sql, "media")
    assert "slow=photo" in caplog.text and "queue" in caplog.text
    assert await sql.fetchval("SELECT count(*) FROM latency_samples") == 2
    stored = await sql.fetch("SELECT summary::text as raw FROM latency_samples")
    assert all("m:sample" not in row["raw"] and "1234" not in row["raw"] for row in stored)
    with pytest.raises(Invalid):
        await admin.screen(sql, {"uid": 12, "page": "admin.latency"})
    page = await admin.screen(sql, {"uid": 11, "page": "admin.latency"})
    assert "Кнопки  1 из 1" in page.text and "Поле  2 из 3" in page.text
    assert "400 / 1100 / 1100" in page.text and "Ждут отправки  1" in page.text
    assert "Таймауты  1" in page.text and len(page.text.encode("utf-16-le")) < 2048
    assert "a:hour" in [b.callback_data for row in page.keyboard.inline_keyboard for b in row]
    await sql.execute("UPDATE latency_samples SET sampled=sampled-interval '20 minutes'")
    assert "Пока нет" in await latency.report(sql, 15)
    assert "Поле  2 из 3" in await latency.report(sql, 60)


async def test_failed_flush_is_bounded_and_recoverable(sql, caplog):
    broken = AsyncMock()
    broken.execute.side_effect = TimeoutError("secret")
    watch = latency.Monitor()
    for _ in range(8):
        watch.timing("hand", 0.32)
        await watch.flush(broken, "media")
    assert len(watch.pending) == 6 and "secret" not in caplog.text
    await watch.flush(sql, "media")
    assert not watch.pending
    assert "Личная карта  6 из 6" in await latency.report(sql, 15)


async def test_stop_before_first_tick_flushes_pending_measurements():
    pool = AsyncMock()
    monitor = latency.Monitor()
    async with monitor.watch(pool, "media"):
        monitor.timing("hook", 0.05)
    pool.execute.assert_awaited_once()
    assert pool.execute.await_args.args[-1]["ms"]["hook"] == {50: 1}


async def test_background_collection_flushes_on_exit(sql, monkeypatch):
    watch = latency.Monitor()
    monkeypatch.setattr(latency, "PERIOD", 0.02)
    async with watch.watch(sql, "receiver"):
        watch.timing("hook", 0.05)
        async with asyncio.timeout(2):
            while not await sql.fetchval("SELECT count(*) FROM latency_samples"):
                await asyncio.sleep(0.01)
        watch.timing("hook", 0.22)
    assert await sql.fetchval("SELECT count(*) FROM latency_samples") == 2


@pytest.mark.parametrize("outcome", [True, False, None])
async def test_count_only_committed_media_edits(outcome, monkeypatch):
    app = Runtime(AsyncMock(), AsyncMock(), "https://example.invalid", webhook=True)
    app.inline_screen = AsyncMock(return_value=outcome)
    page = SimpleNamespace(image=b"field", text="", keyboard=None)
    monkeypatch.setattr("app.play.rooms.render", lambda *a, **kw: page)
    app.on_turn_ready = lambda: None
    item = {"inline_id": "inline", "id": "x", "state": {}, "version": 2, "users": [11, 12]}
    await app.screen("m:x", frame={"frame": "photo", "queued_s": 0.6}, snapshot=item, queued_s=0.6)
    assert app.monitor.events["stale"] == int(outcome is False)
    assert app.monitor.hist.get("photo", Counter()).total() == int(outcome is True)
    if outcome:
        assert min(app.monitor.hist["photo"]) >= 600


def test_placement_and_restore(monkeypatch):
    masks = {0: {2, 4, 6}, 82: {2, 4, 6}}
    monkeypatch.setattr(os, "sched_getaffinity", masks.__getitem__)
    monkeypatch.setattr(os, "sched_setaffinity", masks.__setitem__)
    monkeypatch.setenv("GAME_MEDIA_CPUS", "4,6")
    with pytest.raises(TimeoutError), media_worker.placement(82):
        assert masks[0] == {2} and masks[82] == {4, 6}
        raise TimeoutError
    assert masks[0] == {2, 4, 6}
    for value in ("1,6", "2,4,6", "bad"):
        monkeypatch.setenv("GAME_MEDIA_CPUS", value)
        with pytest.raises(ValueError), media_worker.placement(82):
            pytest.fail("invalid assignment accepted")
