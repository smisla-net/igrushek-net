"""Privacy, fairness and recovery when private cards compete with the shared board."""

import asyncio
import time
from unittest.mock import AsyncMock

import pytest

from app import db
from app.catalog import GAMES
from app.delivery import outbox, telegram
from app.delivery.media_queue import MediaLane
from app.delivery.turn_queue import TurnQueue
from app.graphics import rendering
from app.locales import using
from app.play import personal, rooms, service


def match(key):
    return {
        "id": "demo",
        "game": key,
        "users": [11, 12],
        "names": ["Alex", "Alex"],
        "state": service.new_round(GAMES[key], 11) | {"_animals": ["bear", "fox"]},
        "version": 2,
        "inline_id": "inline",
        "room": "chat",
        "replay": None,
    }


async def test_media_leases_partition_and_keep_newer_move(sql):
    await sql.execute("""INSERT INTO delivery(target,frame,auto_card,tries)
        VALUES ('m:move','turn',false,0),('m:late','photo',false,0),
               ('m:retry','photo',false,1),('p:1','full',true,0),
               ('p:2','full',false,0),('p:3','full',true,2)""")
    regular = [await db.claim(sql, background=True, separate_media=True) for _ in range(3)]
    assert {row["target"] for row in regular} == {"m:retry", "p:2", "p:3"}
    assert not await db.claim(sql, background=True, separate_media=True)
    jobs = await asyncio.gather(*(db.claim_media(sql, 1, cards=c) for c in [True, False] * 3))
    claimed = {row["target"]: row for batch in jobs for row in batch}
    assert set(claimed) == {"p:1", "m:late"} and sum(map(len, jobs)) == 2
    await sql.execute("UPDATE delivery SET seq=seq+1,frame='turn' WHERE target='m:late'")
    assert await db.finish(sql, claimed["m:late"])
    assert {r["target"] for r in await db.claim_turns(sql, 5)} == {"m:move", "m:late"}


def test_both_media_readers_yield_to_controls_and_retry_after():
    turns = TurnQueue()
    for cards in (False, True):
        lane = MediaLane(turns, cards=cards)
        assert lane.available(10) == lane.capacity
        lane.active = lane.capacity
        assert not lane.available(10)
        lane.active = 0
        turns.head_start = 11
        assert lane.available(10.5) == 0
        turns.throttle(11, 4)
        assert not lane.available(14.99)
        assert lane.available(15) == 1
        turns = TurnQueue()


@pytest.mark.parametrize("key", sorted(telegram.OPEN_FIELDS))
def test_open_art_is_public_but_each_caption_and_keyboard_remain_personal(key):
    m = match(key)
    with rendering.capture(True):
        board = rooms.render(m, compact=True)
        for uid in m["users"]:
            normal = personal.screen(m, uid)
            fast = personal.screen(m, uid, public_field=True)
            assert fast.image == board.image
            assert fast.text == normal.text and fast.keyboard == normal.keyboard


@pytest.mark.parametrize("key", ["fleet", "radio", "mines", "bluff", "keys", "twenty", "cipher"])
async def test_private_fields_never_enter_public_draws(key, monkeypatch):
    m = match(key)
    runtime = telegram.Runtime(
        AsyncMock(), AsyncMock(), "https://example.invalid", renderer=AsyncMock(), webhook=True
    )
    runtime.pressure_until = time.monotonic() + 10
    runtime.fields.draw = AsyncMock()
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=m))
    with rendering.capture(True):
        for uid in m["users"]:
            page, sensitive, hand = await runtime._panel_page(
                uid, {"uid": uid, "page": "hand.demo", "card_notice": None}
            )
            assert sensitive and hand is m
            assert page.image == personal.screen(m, uid).image
    runtime.fields.draw.assert_not_called()


async def test_coalescing_never_reuses_another_revision_or_language():
    renderer = AsyncMock()
    renderer.draw.side_effect = [b"first", b"other", b"later", b"foreign"]
    cache = rendering.PublicFields()
    m = match("ttt")
    with rendering.capture(True):
        job = rooms.render(m, compact=True).image
        assert (
            await asyncio.gather(*(cache.draw("demo", job, renderer) for _ in range(3))) == [b"first"] * 3
        )
        assert await cache.draw("another", job, renderer) == b"other"
        m["names"] = ["User", "Alex"]
        assert await cache.draw("demo", rooms.render(m, compact=True).image, renderer) == b"later"
        with using("en"):
            assert await cache.draw("demo", rooms.render(m, compact=True).image, renderer) == b"foreign"


def test_webhook_sustained_edits_back_off_together():
    turns = TurnQueue(70, webhook=True)
    hands = MediaLane(turns, cards=True)
    assert turns.refill(10) >= 100
    for _ in range(10):
        turns.tap(10)
    assert hands.available(10.01) == 0
    assert hands.available(10.5) > 0
    turns.throttle(11, 5)
    assert not hands.available(15.99)
    assert turns.available(16) == hands.available(16) == 1
    assert turns.refill(16) == 2


async def test_claimed_card_snapshot_is_recipient_bound(sql):
    m = match("fleet")
    await sql.execute(
        """INSERT INTO matches(id,game,users,names,state,inline_id,version)
        VALUES ('demo','fleet','{11,12}','{Alex,Alex}',$1,'inline',2)""",
        m["state"],
    )
    await sql.execute("""INSERT INTO profiles(uid,name,page,screen,screen_protected)
        VALUES (11,'Alex','hand.demo',1,true), (13,'Alex','hand.demo',2,true)""")
    await sql.execute("INSERT INTO delivery(target,auto_card) VALUES ('p:11',true),('p:13',true)")
    await sql.execute("UPDATE matches SET updated=now()-interval '700 milliseconds' WHERE id='demo'")
    rows = {r["target"]: r for r in await db.claim_media(sql, 4, cards=True)}
    own = rows["p:11"]
    assert own["move_age_s"] >= 0.7
    assert own["position"]["state"] == m["state"]
    assert rows["p:13"]["position"] is None
    rt = telegram.Runtime(AsyncMock(), sql, "https://example.invalid", webhook=True)
    rt.panel = AsyncMock()
    with pytest.raises(ValueError, match="wrong hand"):
        await rt.screen("p:12", snapshot=own)
    await rt.screen("p:11", snapshot=own)
    rt.panel.assert_awaited_once()
    assert rt.panel.await_args.args[0] == 11


@pytest.mark.parametrize("changed", [False, True])
async def test_reuse_only_exact_public_page(changed, monkeypatch):
    m = match("ttt")
    rt = telegram.Runtime(
        AsyncMock(), AsyncMock(), "https://example.invalid", renderer=AsyncMock(), webhook=True
    )
    rt.renderer.draw.return_value = b"board"
    rt.inline_screen = AsyncMock()
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=m))
    original = rooms.render
    calls = []

    def count(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(rooms, "render", count)
    assert await rt.quick_controls(m, waiting=True)
    if changed:
        m["names"][0] = "New name"
    await rt.board(m, catchup=True)
    assert rt.monitor.hist["controls"].total() == 1
    assert len(calls) == 1 + int(changed)
    assert not rt.prepared
    assert ("New name" in rt.inline_screen.await_args.args[1].text) == changed


async def test_batched_ack_keeps_concurrent_update_and_replacement_lease(sql):
    await sql.execute("""INSERT INTO delivery(target,frame)
        VALUES ('m:first','photo'),('m:later','photo'),('m:newlease','photo')""")
    rows = await db.claim_media(sql, 3, cards=False)
    await sql.execute("UPDATE delivery SET seq=seq+1,frame='turn' WHERE target='m:later'")
    await sql.execute(
        "UPDATE delivery SET leased_until=now()+interval '1 minute' WHERE target='m:newlease'"
    )
    lane = MediaLane(TurnQueue(), cards=False)
    lane.active = 9
    done = await asyncio.gather(*(lane.settled(sql, item) for item in rows))
    assert {r["target"] for r, ok in zip(rows, done, strict=True) if ok} == {"m:first"}
    assert await sql.fetchval("SELECT count(*) FROM delivery") == 2


def test_busy_reader_keeps_both_lanes_moving_and_recovers():
    turns = TurnQueue(70, webhook=True)
    turns.congested_until = 11
    for cards in (False, True):
        lane = MediaLane(turns, cards=cards)
        slots = lane.available(10)
        assert 0 < slots < lane.capacity
        lane.active = slots
        assert not lane.available(10.1)
        lane.active = 0
        assert lane.available(12) == lane.capacity


async def test_ack_batch_does_not_wait_for_an_incoming_move(sql):
    await sql.execute("""INSERT INTO delivery(target,frame)
        VALUES ('m:locked','photo'),('m:free','photo')""")
    rows = await db.claim_media(sql, 2, cards=False)
    async with sql.acquire() as writer, writer.transaction():
        await writer.execute("UPDATE delivery SET seq=seq+1,frame='turn' WHERE target='m:locked'")
        assert await asyncio.wait_for(db.finish_media(sql, rows), 2) == {"m:free"}
    locked = next(r for r in rows if r["target"] == "m:locked")
    assert await db.finish(sql, locked)
    assert [r["target"] for r in await db.claim_turns(sql, 2)] == ["m:locked"]


async def test_idle_webhook_admits_one_pair_then_charges_regular_spacing(monkeypatch):
    from types import SimpleNamespace

    runtime = telegram.Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    now = 100.0
    monkeypatch.setattr(outbox, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(db, "claim", AsyncMock(return_value={"target": "p:1", "tries": 0}))
    gap = 1 / runtime.turns.media_rate(now)
    await runtime.claim_panel(False)
    assert runtime.next_write == pytest.approx(now)
    await runtime.claim_panel(False)
    assert runtime.next_write == pytest.approx(now + gap)
    now += gap
    await runtime.claim_panel(False)
    assert runtime.next_write == pytest.approx(now + gap)


@pytest.mark.parametrize("case", ["pressure", "retry", "board", "recover", "polling"])
async def test_no_extra_slot_on_retry_pressure_or_other_routes(monkeypatch, case):
    runtime = telegram.Runtime(AsyncMock(), None, "https://example.invalid", webhook=case != "polling")
    now = time.monotonic()
    if case == "pressure":
        runtime.pressure_until = now + 1
    if case == "recover":
        runtime.turns.recover = now + 1
    target = "m:room" if case == "board" else "p:1"
    monkeypatch.setattr(
        db, "claim", AsyncMock(return_value={"target": target, "tries": int(case == "retry")})
    )
    await runtime.claim_panel(False)
    assert runtime.next_write >= now + 1 / runtime.turns.media_rate(now)
