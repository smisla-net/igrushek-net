"""Club integration using actual PostgreSQL, authenticated callbacks and normal public actions."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from app import db
from app import locales as loc
from app.club import reminders
from app.management import audience
from app.model import Invalid
from app.play import personal, rooms, service, ui


def who(uid):
    return NS(id=uid, first_name="Alex", language_code="ru")


async def navigate(pool, uid, page):
    async with pool.acquire() as conn, conn.transaction():
        await audience.visit(conn, who(uid), "Alex")
        await service.navigate(conn, who(uid), page)
        await conn.execute("UPDATE profiles SET screen=100 WHERE uid=$1", uid)


async def callback(pool, uid, data, *, card=None, chat="chat", screen=100):
    message = None if card else NS(chat=NS(id=uid, type="private"), message_id=screen)
    cb = NS(data=data, from_user=who(uid), message=message, inline_message_id=card, chat_instance=chat)
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(conn, cb)


async def profile(pool, uid):
    return await pool.fetchrow("SELECT * FROM profiles WHERE uid=$1", uid)


async def mid(pool, uid):
    path = (await profile(pool, uid))["page"]
    assert path.startswith("room.")
    return path[5:]


async def match(pool):
    for uid in [1, 2]:
        await navigate(pool, uid, "quick")
        await callback(pool, uid, "c:find.ttt")
    return await mid(pool, 1)


async def move(pool, code, uid, action, card=None):
    m = await db.game_by_id(pool, code)
    return await callback(pool, uid, f"g:{code}:{m['version']}:{action}", card=card)


async def finish(pool, code):
    for uid, action in [(1, "a1"), (2, "b1"), (1, "a2"), (2, "b2"), (1, "a3")]:
        await move(pool, code, uid, action)


async def test_direct_match_stats_rights_replay(sql):
    code = await match(sql)
    assert code == await mid(sql, 2)
    await navigate(sql, 3, "room." + code)
    assert (await profile(sql, 3))["page"] == "unavailable"
    with pytest.raises(Invalid):
        await move(sql, code, 3, "a1")
    with pytest.raises(Invalid):
        await move(sql, code, 1, "a1", "somewhere")
    assert "ход" in (await move(sql, code, 1, "!who"))[0]
    other = await rooms.panel(sql, await profile(sql, 2), "test")
    assert "гость" in other.text and "Тренировка" not in other.text
    await finish(sql, code)
    assert await sql.fetchval("SELECT count(*) FROM match_history") == 1
    assert await sql.fetchval("SELECT wins FROM scores WHERE uid=1") == 1
    page = await rooms.panel(sql, await profile(sql, 1), "test")
    assert "🥇" in page.text
    await move(sql, code, 2, "!again")
    await move(sql, code, 1, "!again")
    assert (await db.game_by_id(sql, code))["users"] == [2, 1]
    assert await sql.fetchval("SELECT count(*) FROM match_history") == 1
    assert not await sql.fetchval("SELECT 1 FROM delivery WHERE target LIKE 'm:%'")


async def test_wait_cancel_expire_and_compete(sql, monkeypatch):
    monkeypatch.setenv("BOT_ADMIN_IDS", "6,7")
    for uid in range(1, 8):
        await navigate(sql, uid, "quick")
    with pytest.raises(Invalid):
        await callback(sql, 1, "c:test.ttt")
    await callback(sql, 6, "c:test.ttt")
    await callback(sql, 1, "c:find.ttt")
    with pytest.raises(Invalid):
        await callback(sql, 1, "c:find.ttt")
    await callback(sql, 1, "c:stop")
    await callback(sql, 2, "c:find.any")
    await callback(sql, 2, "p:home")
    assert await sql.fetchval("SELECT count(*) FROM matchmaking") == 1
    await asyncio.gather(*(callback(sql, uid, "c:find.ttt") for uid in [3, 4, 5]))
    assert await sql.fetchval("SELECT count(*) FROM matches") == 1
    await callback(sql, 7, "c:test.ttt")
    assert await mid(sql, 6) == await mid(sql, 7)
    await reminders.schedule(sql, datetime.now(UTC) + timedelta(minutes=6))
    assert not await sql.fetchval("SELECT 1 FROM matchmaking")


@pytest.mark.parametrize("kind,count", [("series", 2), ("party", 5)])
async def test_direct_bracket_end_to_end(sql, kind, count):
    await navigate(sql, 1, kind)
    await callback(sql, 1, "c:make." + kind)
    code = await mid(sql, 1)
    assert (await rooms.panel(sql, await profile(sql, 1), "bot")).image
    for uid in range(2, count + 1):
        await navigate(sql, uid, "entry." + code)
        await callback(sql, uid, "l:" + code + ":join")
    if kind == "party":
        with pytest.raises(Invalid):
            await callback(sql, 2, "l:" + code + ":start")
        await callback(sql, 1, "l:" + code + ":start")
    played = 0
    for _ in range(6):
        m = await db.game_by_id(sql, code)
        a, b = m["users"]
        for viewer in {a, b, 1, count}:
            page = await rooms.panel(sql, await profile(sql, viewer), "bot")
            assert page.keyboard.inline_keyboard and "<b>" in page.text
            if viewer not in m["users"]:
                assert not any(
                    (btn.callback_data or "").endswith(":!tip")
                    for row in page.keyboard.inline_keyboard
                    for btn in row
                )
        loser = b if a == 1 else a
        with pytest.raises(Invalid):
            await move(sql, code, a, "!advance")
        await move(sql, code, loser, "!give")
        await move(sql, code, loser, "!give")
        played += 1
        m = await db.game_by_id(sql, code)
        assert m["state"]["_contest"]["closed"]
        with pytest.raises(Invalid):
            await move(sql, code, a, "!again")
        if m["state"]["_contest"]["winner"] is not None:
            break
        listed = await db.active_games(sql, count, 0, 10)
        panel = personal.listing(dict(await profile(sql, count), page="cards"), listed)
        assert panel.keyboard.inline_keyboard[0][0].switch_inline_query_current_chat == "#партии "
        assert panel.keyboard.inline_keyboard[1][0].callback_data == f"p:room.{code}"
        label = panel.text
        assert "Дальше" in label
        if kind == "series":
            assert f"{played} : 0" in label
        else:
            assert f"{played}/{count - 1}" in label
        await move(sql, code, 1, "!advance")
        with pytest.raises(Invalid):
            await callback(sql, 1, f"g:{code}:{m['version']}:!advance")
    assert played == (3 if kind == "series" else count - 1)
    assert await sql.fetchval("SELECT count(*) FROM match_history") == played
    assert await sql.fetchval("SELECT sum(played) FROM scores") == played * 2
    assert not await db.active_games(sql, 1, 0, 10)
    async with sql.acquire() as c:
        await db.setup(c)
    assert await sql.fetchval("SELECT count(*) FROM match_history") == played


@pytest.mark.parametrize("kind", ["party", "series"])
async def test_inline_lobby(sql, kind):
    item = (await service.inline(sql, NS(query=kind, from_user=who(1)), {}))[0]
    await service.chosen(sql, NS(from_user=who(1), result_id=item.id, inline_message_id="board"))
    code = service.slot("board")
    start = rooms.render(await db.game_by_id(sql, code), "bot")
    assert start.image
    await callback(sql, 2, item.id, card="board")
    if kind == "party":
        with pytest.raises(Invalid):
            await callback(sql, 3, "l:" + code + ":join", card="board", chat="other")
        await callback(sql, 3, "l:" + code + ":join", card="board")
        await callback(sql, 1, "l:" + code + ":start", card="board")
    m = await db.game_by_id(sql, code)
    assert m["state"]["_contest"]["kind"] == kind
    assert await sql.fetchval("SELECT count(*) FROM profiles") == 0
    assert rooms.render(m, "Bot").image
    await move(sql, code, m["users"][0], "!give", "board")
    await move(sql, code, m["users"][0], "!give", "board")
    assert await sql.fetchval("SELECT count(*) FROM match_history") == 1
    if kind == "party":
        await move(sql, code, 1, "!advance", "board")


async def test_notices_superseded_opt_out_and_once(sql):
    code = await match(sql)
    bot = AsyncMock()
    await sql.execute("UPDATE matches SET updated=now()-interval '2 hours'")
    now = datetime.now(UTC)
    await reminders.schedule(sql, now)
    assert await reminders.deliver(sql, bot) is None
    await sql.execute("UPDATE profiles SET turn_alerts=true")
    await reminders.schedule(sql, now)
    await reminders.schedule(sql, now)
    assert await sql.fetchval("SELECT count(*) FROM club_notices") == 1
    await move(sql, code, 1, "a1")
    await reminders.deliver(sql, bot)
    bot.send_message.assert_not_awaited()
    await sql.execute("UPDATE matches SET updated=now()-interval '2 hours'")
    await reminders.schedule(sql, now)
    await reminders.deliver(sql, bot)
    assert bot.send_message.await_args.kwargs["chat_id"] == 2
    await callback(sql, 2, "n:off.turn", screen=123)
    assert not (await profile(sql, 2))["turn_alerts"]
    assert await reminders.deliver(sql, bot) is None


async def test_weekly_delivery_and_challenge(sql, monkeypatch):
    from app.club import reminders as worker
    from app.club import stats

    code = await match(sql)
    await finish(sql, code)
    await navigate(sql, 2, "alerts")
    await callback(sql, 2, "n:weekly.1")
    await callback(sql, 2, "n:invite.1")
    monday = datetime.now(UTC) + timedelta(days=7 - datetime.now(UTC).weekday())
    monday = monday.replace(hour=10)

    class Monday(datetime):
        @classmethod
        def now(cls, tz):
            return monday

    monkeypatch.setattr(worker, "datetime", Monday)
    await reminders.schedule(sql, monday)
    bot = AsyncMock()
    await reminders.deliver(sql, bot)
    assert bot.send_photo.await_args.kwargs["chat_id"] == 2
    await reminders.schedule(sql, monday)
    assert await reminders.deliver(sql, bot) is None
    token = await sql.fetchval(f"SELECT {stats._PAIR_TOKEN} FROM pair_stats WHERE uid=1")
    await navigate(sql, 1, "challenge." + token)
    await callback(sql, 1, "c:vs." + token + ".ttt")
    await reminders.deliver(sql, bot)
    assert bot.send_message.await_args.kwargs["chat_id"] == 2
    code = await mid(sql, 1)
    await callback(sql, 2, "n:open." + code, screen=99)
    await callback(sql, 2, "l:" + code + ":join")
    assert (await db.game_by_id(sql, code))["users"] == [1, 2]


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
async def test_navigation(sql, lang):
    await navigate(sql, 1, "home")
    with loc.using(lang):
        page = ui.menu(await profile(sql, 1), "bot")
        assert any(b.callback_data == "p:club" for row in page.keyboard.inline_keyboard for b in row)
        await callback(sql, 1, "p:club")
        club = await rooms.panel(sql, await profile(sql, 1), "bot")
        for row in club.keyboard.inline_keyboard[:-1]:
            for button in row:
                await callback(sql, 1, button.callback_data)
                p = await profile(sql, 1)
                card = reminders.screen(p) if p["page"] == "alerts" else await rooms.panel(sql, p, "bot")
                if card is None:
                    card = personal.listing(p, []) if p["page"] == "cards" else ui.menu(p, "bot")
                assert card.image and len(card.text.encode("utf-16-le")) <= 2048
                await callback(sql, 1, "p:club")
        assert (await service.inline(sql, NS(query="daily", from_user=who(1)), {}))[0].id.startswith("j:")
