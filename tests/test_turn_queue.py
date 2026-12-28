"""Live keyboard delivery must stay independent of JPEG traffic, not of SQL ordering."""

import asyncio
import time
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import EditMessageCaption

from app import db
from app.catalog import GAMES
from app.delivery import telegram
from app.delivery.turn_queue import MAX_ACTIVE, TurnQueue
from app.play import service


async def seed(sql, count=1):
    games = []
    for index in range(count):
        state = service.new_round(GAMES["ttt"], 11) | {"_animals": ["fox", "bear"]}
        games.append((f"game{index}", f"inline{index}", state))
    await sql.executemany(
        """INSERT INTO matches(id,inline_id,state,users,names,game,room,version)
        VALUES($1,$2,$3,'{11,12}','{Alex,Alex}','ttt','room',1)""",
        games,
    )
    for mid, _, _ in games:
        await play(sql, mid, "a3")


async def play(sql, mid, action):
    async with sql.acquire() as conn, conn.transaction():
        m = await db.game_by_id(conn, mid, lock=True)
        state = m["state"]
        GAMES["ttt"].play(state, state["turn"], action)
        state["_step"] += 1
        await db.persist(conn, m)
        return m


def test_respects_full_flood_wait_and_recovers_gradually():
    queue = TurnQueue()
    assert queue.available(10) == MAX_ACTIVE
    queue.throttle(10, 31)
    queue.throttle(11, 3)
    assert queue.available(40.999) == 0
    assert queue.available(41) == 1
    queue.credit = 0
    assert queue.available(41.4) == 0
    assert queue.available(43) == 2
    assert queue.available(45) == 4
    queue.active = 4
    assert queue.available(45) == 0
    queue.active = 0
    assert queue.available(47) == 8


def test_burst_window_does_not_slide_during_continuous_activity():
    queue = TurnQueue()
    for i in range(10):
        queue.tap(i * 0.1)
    assert queue.head_start == 0
    for _ in range(10):
        queue.tap(10)
    assert queue.head_start == 10.85
    for i in range(1, 1000):
        queue.tap(10 + i * 0.005)
    assert queue.head_start == 10.85
    queue.tap(15)
    assert queue.head_start == 15.85


def test_sustained_load_reallocates_capacity_without_starving_photos():
    queue = TurnQueue()
    assert (queue.refill(0), queue.media_rate(0)) == (24, 23)
    for i in range(250):
        now = i / 10
        assert queue.available(now) >= 5
        queue.reserve(now, 5)
        assert queue.refill(now) + queue.media_rate(now) == 47
        assert queue.media_rate(now) >= 6
    assert queue.media_rate(25) == 6
    assert queue.media_rate(26) == 23
    queue.reserve(30, 40)
    queue.throttle(30, 5)
    assert queue.available(34) == 0
    assert queue.media_rate(35) == 23
    assert queue.refill(35) == 2


async def test_burst_only_holds_automatic_cards_and_photos(sql):
    await sql.execute("""INSERT INTO delivery(target,frame,auto_card)
        VALUES ('m:done','full',false),('m:late','photo',false),
               ('p:1','full',true),('p:2','full',false)""")
    now = [await db.claim(sql, background=True, urgent_only=True) for _ in range(2)]
    assert {row["target"] for row in now} == {"m:done", "p:2"}
    assert not await db.claim(sql, background=True, urgent_only=True)
    later = [await db.claim(sql, background=True) for _ in range(2)]
    assert {row["target"] for row in later} == {"m:late", "p:1"}


async def test_turn_batch_does_not_claim_finals_retries_or_another_lease(sql):
    await seed(sql, 4)
    await db.enqueue(sql, "m:game3")
    await sql.execute("UPDATE delivery SET tries=1 WHERE target='m:game2'")
    await sql.execute("UPDATE delivery SET repair_at=now() WHERE target='m:game1'")
    rows = await db.claim_turns(sql, 8)
    assert [row["id"] for row in rows] == ["game0"]
    assert not await db.claim_turns(sql, 8)
    rest = [await db.claim(sql, background=True) for _ in range(3)]
    assert {row["target"] for row in rest} == {"m:game1", "m:game2", "m:game3"}
    assert not await db.claim(sql)
    await play(sql, "game0", "a2")
    assert not await db.claim_turns(sql, 1)
    assert await db.finish(sql, rows[0])
    (newer,) = await db.claim_turns(sql, 1)
    assert newer["version"] == 3 and newer["seq"] == rows[0]["seq"] + 1
    await db.finish(sql, rows[0])
    assert not await db.claim_turns(sql, 1)
    await db.finish(sql, newer)


async def test_saved_turn_queues_only_its_own_open_panels_and_cannot_replay(sql):
    await sql.execute("""INSERT INTO profiles(uid,name,page,screen_protected)
        VALUES(11,'A','hand.game0',true),(12,'B','home',true),(13,'C','hand.game0',true)""")
    await seed(sql)
    (item,) = await db.claim_turns(sql, 1)
    assert item["version"] == 2
    assert await sql.fetchval("SELECT count(*) FROM delivery") == 2
    card = await db.claim(sql, background=True)
    assert card["target"] == "p:11" and card["auto_card"]
    await db.finish(sql, card)
    await db.finish(sql, item)
    stale = dict(item, version=1)
    await db.persist(sql, stale)
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


async def test_caption_flood_wait_requeues_and_stops_other_edits(sql):
    await seed(sql, 2)
    bot = AsyncMock()
    app = telegram.Runtime(bot, sql, "https://test.invalid")
    first, second = await db.claim_turns(sql, 2)
    bot.edit_message_caption.side_effect = TelegramRetryAfter(
        method=EditMessageCaption.model_construct(), message="Too many requests", retry_after=20
    )
    started = time.monotonic()
    await app.deliver(first, interactive=True, controls_only=True)
    assert app.turns.blocked >= started + 20
    await app.deliver(second, interactive=True, controls_only=True)
    bot.edit_message_caption.assert_awaited_once()
    bot.edit_message_media.assert_not_called()
    assert await sql.fetchval("SELECT count(*) FROM delivery WHERE due>now()+interval '18 seconds'") == 2
    assert not await db.claim(sql)


async def test_peak_is_bounded_and_controls_bypass_waiting_photos(sql):
    await seed(sql, 10)
    app = telegram.Runtime(AsyncMock(), sql, "https://test.invalid")
    app.next_write = time.monotonic() + 30
    app.turns.limit = 6
    app.turns.recover = time.monotonic() + 30
    barrier = asyncio.Event()
    seen = set()

    async def edit(inline_message_id, **kw):
        assert inline_message_id not in seen
        seen.add(inline_message_id)
        if len(seen) == 6:
            barrier.set()
        await barrier.wait()

    app.bot.edit_message_caption.side_effect = edit
    task = asyncio.create_task(app.turns.run(sql, app.deliver))
    try:
        async with asyncio.timeout(5):
            while len(seen) < 10 or app.turns.active:
                await asyncio.sleep(0.01)
        assert app.turns.peak == 6
        assert len(seen) == 10
        assert not await db.claim_turns(sql, 10)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_next_turn_preempts_photo_while_media_is_rate_limited(sql):
    await seed(sql, 1)
    (item,) = await db.claim_turns(sql, 1)
    assert await db.defer_photo(sql, item, 0)
    app = telegram.Runtime(AsyncMock(), sql, "https://test.invalid", webhook=True)
    app.next_write = time.monotonic() + 30
    media = asyncio.create_task(app.claim_panel(True))
    try:
        async with asyncio.timeout(2):
            while not app.panel_slot.locked():
                await asyncio.sleep(0.001)
        assert not media.done()
        assert await sql.fetchval("SELECT leased_until<now() FROM delivery")
        await play(sql, item["id"], "a2")
        (latest,) = await db.claim_turns(sql, 1)
        assert latest["target"] == item["target"]
        assert latest["version"] == item["version"] + 1
    finally:
        media.cancel()
        await asyncio.gather(media, return_exceptions=True)
