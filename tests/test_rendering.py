"""Image process isolation, coalescing and last-frame recovery."""

import asyncio
import os
from unittest.mock import AsyncMock

import pytest

from app import db, locales
from app.catalog import GAMES
from app.club import contests
from app.delivery import telegram
from app.graphics import brand, discovery_art, picture, rendering, reward_art
from app.model import Record
from app.play import personal, rooms, service

BASE = "https://example.invalid"


def match(key="ttt"):
    return {
        "id": "board",
        "inline_id": "public",
        "room": "room",
        "game": key,
        "names": ["Alex", "Alex"],
        "users": [10, 11],
        "state": service.new_round(GAMES[key], 10) | {"_animals": ["bear", "fox"]},
        "version": 1,
        "replay": None,
    }


async def test_spawned_artwork_matches_local_pixels_and_resets_language_and_pose():
    renderer = rendering.Renderer()
    fleet, series = match("fleet"), match()
    contests.start(
        series,
        "series",
        [
            {"uid": 10, "name": "Alex", "animal": "fox"},
            {"uid": 11, "name": "Alex", "animal": "bear"},
        ],
    )

    def samples():
        return [
            rooms.render(fleet, compact=True).image,
            personal.screen(fleet, 11).image,
            rooms.render(series, compact=True).image,
            picture.cover(locales.t("Мои партии")),
            discovery_art.club(GAMES["ttt"]),
            reward_art.week("Week", "01-07", Record(2, 1, 1), [1, 1, 0, 0, 0, 0, 0]),
            picture.chart("Alex", Record(5, 4)),
        ]

    jobs, originals = [], []
    try:
        for variant, language in enumerate(("zh", "en", "ru")):
            token = brand.variant.set(variant)
            try:
                with locales.using(language):
                    originals.extend(samples())
                    with rendering.capture(renderer):
                        jobs.extend(await asyncio.to_thread(samples))
            finally:
                brand.variant.reset(token)
        assert all(isinstance(job, rendering.Artwork) for job in jobs)
        assert await asyncio.gather(*(renderer.draw(job) for job in jobs)) == originals
        assert renderer.pids and os.getpid() not in renderer.pids
        assert renderer.completed == len(originals) and renderer.waiting == 0
    finally:
        await renderer.aclose()
    assert renderer.pids.isdisjoint(child.pid for child in rendering.multiprocessing.active_children())


async def create(sql):
    m = match()
    await sql.execute(
        """INSERT INTO matches(id,game,users,names,inline_id,room,state,version)
        VALUES('board','ttt',$1,$2,'public','room',$3,1)""",
        m["users"],
        m["names"],
        m["state"],
    )
    return telegram.Runtime(AsyncMock(), sql, BASE)


async def play(sql, action):
    async with sql.acquire() as conn, conn.transaction():
        m = await db.game_by_id(conn, "board", lock=True)
        state = m["state"]
        GAMES["ttt"].play(state, state["turn"], action)
        state["_step"] += 1
        await db.persist(conn, m, "result" in state)


async def slow_turn(runtime):
    await runtime.pool.execute("UPDATE delivery SET due=now()-interval '1 second'")
    item = await db.claim(runtime.pool)
    assert item["frame"] == "turn"
    runtime.turn_edits["m:board"] = asyncio.get_running_loop().time()
    await runtime.deliver(item)


async def due(sql):
    await sql.execute("UPDATE delivery SET due=now()")
    return await db.claim(sql)


async def test_burst_collapses_to_latest_photo_across_restart(sql, monkeypatch):
    app = await create(sql)
    await play(sql, "a3")
    with monkeypatch.context() as patch:
        patch.setattr(picture, "board", lambda *a, **kw: pytest.fail("rendered intermediate frame"))
        await slow_turn(app)
        assert not await db.claim(sql)
        await play(sql, "a2")
        await app.deliver(await db.claim(sql))
        app.bot.edit_message_media.assert_not_called()
    assert app.deferred_frames == app.bot.edit_message_caption.await_count == 2
    expected = app.bot.edit_message_caption.await_args.kwargs
    assert "⏳" in expected["caption"]
    item = await due(sql)
    assert item["frame"] == "photo"
    restarted = telegram.Runtime(AsyncMock(), sql, BASE)
    await restarted.deliver(item)
    restarted.bot.edit_message_caption.assert_not_called()
    sent = restarted.bot.edit_message_media.await_args.kwargs
    assert "⏳" not in sent["media"].caption
    assert sent["reply_markup"] == expected["reply_markup"]
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


async def test_race_during_caption_and_claimed_photo(sql):
    app = await create(sql)
    await play(sql, "a3")

    async def advance(**kwargs):
        await play(sql, "a2")

    app.bot.edit_message_caption.side_effect = advance
    await slow_turn(app)
    app.bot.edit_message_caption.side_effect = None
    item = await db.claim(sql)
    assert item["frame"] == "turn"
    await app.deliver(item)
    older = await due(sql)
    assert older["frame"] == "photo"
    await play(sql, "b3")
    await app.deliver(older)
    app.bot.edit_message_media.assert_not_called()
    app.shed_until = 0
    await app.deliver(await db.claim(sql))
    app.bot.edit_message_media.assert_awaited_once()
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


async def test_manual_and_final_bypass_shedding(sql):
    app = await create(sql)
    await play(sql, "a3")
    await slow_turn(app)
    await db.notify(sql, await db.game_by_id(sql, "board"))
    manual = await db.claim(sql)
    assert manual["frame"] == "full"
    await app.deliver(manual)
    app.bot.edit_message_media.assert_awaited_once()
    for action in ("a2", "b3", "b2"):
        await play(sql, action)
        await slow_turn(app)
    await play(sql, "c3")
    final = await db.claim(sql)
    assert final["frame"] == "full"
    await app.deliver(final)
    assert app.bot.edit_message_media.await_count == 2
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


async def test_rejected_caption_falls_back_to_media(sql):
    app = await create(sql)
    app.bot.edit_message_caption.side_effect = TimeoutError
    await play(sql, "a1")
    await slow_turn(app)
    app.bot.edit_message_media.assert_awaited_once()
    assert app.deferred_frames == 0
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


def test_adaptive_mode_distinguishes_an_isolated_tap_and_recovers():
    app = telegram.Runtime(AsyncMock(), None, BASE)
    first = {"target": "m:one", "frame": "turn", "tries": 0, "seq": 1, "queued_s": 0.6}
    assert not app.defer_turn(first, 10)
    assert not app.defer_turn(first | {"target": "m:two"}, 10.1)
    quick = first | {"queued_s": 0}
    assert app.defer_turn(quick, 10.3)
    assert not app.defer_turn(quick | {"tries": 1}, 10.4)
    assert not app.defer_turn(quick | {"frame": "photo"}, 10.5)
    assert not app.defer_turn(quick | {"repair_at": True}, 10.6)
    assert not app.defer_turn(quick, 12.4)
    app.renderer = AsyncMock(waiting=2)
    assert app.defer_turn(quick | {"target": "m:three"}, 14)


def test_compact_card_keeps_identical_pixels_after_entropy_optimization():
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(personal.screen(match("fifth"), 10).image)) as card:
        pixels = card.convert("RGB")
    previous = BytesIO()
    pixels.save(previous, format="JPEG", quality=73, subsampling=2)
    optimized = brand.compact_jpeg(pixels)
    with Image.open(previous) as old, Image.open(BytesIO(optimized)) as new:
        assert new.tobytes() == old.tobytes()
        assert len(optimized) < len(previous.getvalue())
