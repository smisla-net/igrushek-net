"""Persistent player milestones and Moscow summaries, including pre-history profiles."""

import asyncio
import re
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from app import db
from app.clock import MSK
from app.club import rewards
from app.locales import using
from app.model import Invalid
from app.play import players, service

MONDAY = datetime(2026, 12, 28, tzinfo=MSK)


async def played(sql, index, result, game="ttt", peer=12, *, uid=11, when=None, mid="board"):
    await sql.execute(
        """INSERT INTO match_history(match_id,version,game,player_a,player_b,result,played_at)
           VALUES($1,$2,$3,$4,$5,$6,$7)""",
        mid,
        index,
        game,
        uid,
        peer,
        result,
        when or MONDAY + timedelta(minutes=index),
    )


async def card(sql, page, animal=None, uid=11):
    return await rewards.screen(sql, {"uid": uid, "page": page, "fav": [], "animal": animal})


def actions(page):
    return {b.callback_data for row in page.keyboard.inline_keyboard for b in row}


async def test_locked_animals_can_only_be_assigned_when_unlocked(sql):
    assert set(players.RARE_ANIMALS) == {g.pet for g in rewards.GOALS}
    assert players.ANIMALS.keys().isdisjoint(players.RARE_ANIMALS)
    assert await rewards.can_equip(sql, 11, "cat")
    assert await rewards.can_equip(sql, 11, "random")
    assert not await rewards.can_equip(sql, 11, "bad")
    assert not await rewards.can_equip(sql, 11, "owl")
    assert "p:animal.owl" not in actions(await card(sql, "collection"))
    assert "p:collection" in actions(await card(sql, "animal"))
    for _ in range(6):
        choices = await players.assign(sql, [11, 12])
        assert len(set(choices)) == 2 and all(k in players.ANIMALS for k in choices)
    await played(sql, 1, 0)
    assert await rewards.can_equip(sql, 11, "owl")
    assert not await rewards.can_equip(sql, 12, "owl")
    assert "p:animal.owl" in actions(await card(sql, "collection"))
    await played(sql, 2, 1)
    await sql.execute("INSERT INTO profiles(uid,name,animal) VALUES(11,'A','owl'),(12,'B','owl')")
    chosen = await players.assign(sql, [11, 12])
    assert chosen[0] == "owl" and chosen[1] in players.ANIMALS
    match = {"id": "m", "names": ["A", "B"], "users": [11, 12], "state": {"_animals": chosen}}
    assert players.Players.of(match).icons[0] == "🦉"
    await sql.execute("UPDATE profiles SET animal='cat' WHERE uid=11")
    assert players.Players.of(match).icons[0] == "🦉"  # identity belongs to a round
    assert await players.assign(sql, [11, 12]) == ["cat", "owl"]
    assert "✓ 🦉" in str((await card(sql, "collection", "owl")).keyboard)


async def test_forged_collectible_button_and_stale_screens(sql):
    await sql.execute("INSERT INTO profiles(uid,name,screen) VALUES(11,'A',101)")

    async def tap(mid):
        msg = NS(message_id=mid, chat=NS(type="private", id=11))
        cb = NS(message=msg, from_user=NS(id=11, first_name="A"), data="p:animal.owl")
        async with sql.acquire() as conn, conn.transaction():
            return await service.callback(conn, cb)

    with pytest.raises(Invalid):
        await tap(101)
    assert await sql.fetchval("SELECT animal FROM profiles WHERE uid=11") is None
    await played(sql, 1, 0)
    with pytest.raises(Invalid):
        await tap(100)
    with using("zh"):
        assert await tap(101) == ("🦉 猫头鹰", False)
        ordinary = await card(sql, "animal", "owl")
        assert "🦉 猫头鹰" in ordinary.text
        assert "p:collection" in actions(ordinary)
    assert tuple(await sql.fetchrow("SELECT animal,page FROM profiles WHERE uid=11")) == (
        "owl",
        "collection",
    )


def test_tournament_seats_are_not_labelled_as_organizers():
    m = {
        "id": "card",
        "users": [1, 2],
        "state": {"_animals": ["dino", "dolphin"], "_host": 3, "_contest": {"kind": "party"}},
        "names": ["Sam", "Sam"],
    }
    pair = players.Players.of(m)
    assert pair.names == ["Sam", "Sam"] and pair.label(0) != pair.label(1)
    m["state"]["_host"] = 1
    assert players.Players.of(m).names == ["Sam", "Sam"]
    m["state"].pop("_contest")
    assert players.Players.of(m).names == ["Sam · автор", "Sam · гость"]


async def test_same_rival_comeback_and_multiple_unlocks_are_round_specific(sql):
    await played(sql, 1, 1)
    await played(sql, 2, 0, peer=13)
    assert "🦉" in await rewards.new_unlocks(sql, 11, "board", 2)
    assert not await rewards.can_equip(sql, 11, "wolf")
    await played(sql, 3, 3, "radio")
    assert not await rewards.can_equip(sql, 11, "wolf")  # separate co-op timeline
    await played(sql, 4, 0, "rps")
    assert "🐺" in await rewards.new_unlocks(sql, 11, "board", 4)
    assert not await rewards.new_unlocks(sql, 11, "board", 3)
    assert not await rewards.new_unlocks(sql, 11, "board", 999)
    assert not await rewards.new_unlocks(sql, 99, "board", 4)
    assert not await rewards.new_unlocks(sql, 12, "board", 4)
    # Multiple rounds with identical timestamps are ordered by card and version.
    await played(sql, 5, 1, when=MONDAY + timedelta(days=1), uid=77)
    await played(sql, 6, 0, when=MONDAY + timedelta(days=1), uid=77)
    await played(sql, 7, 0, when=MONDAY + timedelta(days=1), uid=77)
    toast = await rewards.new_unlocks(sql, 77, "board", 6)
    assert "🦉" in toast and "🐺" in toast
    assert not await rewards.new_unlocks(sql, 77, "board", 7)


async def test_draw_breaks_both_run_and_rematch(sql):
    for i, r in enumerate([1, 2, 0, 0, 0, 0, 2, 0, 0, 0, 0]):
        await played(sql, i, r)
    assert not await rewards.can_equip(sql, 11, "dino")
    assert not await rewards.can_equip(sql, 11, "wolf")
    await played(sql, 11, 0)
    assert await rewards.can_equip(sql, 11, "dino")
    assert "🦖" in await rewards.new_unlocks(sql, 11, "board", 11)
    await played(sql, 12, 1)
    assert await rewards.can_equip(sql, 11, "dino")


async def test_legacy_totals_but_no_invented_streak_or_duplicate_credits(sql):
    await sql.execute(
        "INSERT INTO scores(uid,game,played,wins,draws) VALUES(11,'ttt',21,12,0),(11,'radio',2,2,0)"
    )
    await played(sql, 1, 0)
    await played(sql, 2, 3, "radio")
    counts = await rewards._counts(sql, 11)
    assert counts["wins"] == 14 and counts["played"] == 23 and counts["together"] == 2
    assert counts["streak"] == 2 and counts["kinds"] == 2
    assert not await rewards.can_equip(sql, 11, "dolphin")
    assert not await rewards.new_unlocks(sql, 11, "board", 1)
    assert not await rewards.new_unlocks(sql, 11, "board", 2)
    await played(sql, 3, 3, "radio")
    await played(sql, 4, 0, "ttt")
    await sql.execute("UPDATE scores SET played=played+1, wins=wins+1")
    assert "🐬" in await rewards.new_unlocks(sql, 11, "board", 3)
    assert "🦄" in await rewards.new_unlocks(sql, 11, "board", 4)
    assert await rewards.can_equip(sql, 11, "dolphin") and await rewards.can_equip(sql, 11, "unicorn")
    assert not await rewards.can_equip(sql, 11, "dino")


async def test_diversity_counts_completed_games_not_win_types(sql):
    for i, key in enumerate(
        ("ttt", "ttt", "fleet", "rps", "radio", "ferry", "tttfive", "cipher", "mines", "trail")
    ):
        await played(sql, i, 4 if key == "radio" else 2, key)
    assert not await rewards.can_equip(sql, 11, "octopus")
    await played(sql, 11, 1, "chess")
    assert "🐙" in await rewards.new_unlocks(sql, 11, "board", 11)
    assert await rewards.can_equip(sql, 11, "octopus")


async def test_guest_training_and_unranked_are_excluded(sql):
    for i, (users, inline, practice) in enumerate(
        (([11, 0], None, False), ([11, 12], "practice", True), ([11, 12], "ranked", False))
    ):
        await sql.execute(
            """INSERT INTO matches(id,game,users,names,state,inline_id)
            VALUES($1,'ttt',$2,ARRAY['A','B'],$3,$4)""",
            str(i),
            users,
            {"result": 0, "_practice": practice},
            inline,
        )
    async with sql.acquire() as conn:
        await db.setup(conn)
        await db.setup(conn)
    assert (await rewards._counts(sql, 11))["played"] == 1


async def test_monday_msk_boundaries_and_user_isolation(sql):
    assert rewards.week_start(date(2027, 1, 3)) == MONDAY.date()
    assert rewards.week_start(date(2027, 1, 4)) == date(2027, 1, 4)
    await played(sql, 1, 1, when=MONDAY - timedelta(microseconds=1))
    await played(sql, 2, 0, when=MONDAY)
    await played(sql, 3, 3, "radio", when=MONDAY + timedelta(days=1))
    await played(sql, 4, 2, when=MONDAY + timedelta(days=7) - timedelta(microseconds=1))
    await played(sql, 5, 1, when=MONDAY + timedelta(days=7))
    await played(sql, 6, 0, uid=44)
    with using("en"):
        page = await rewards.week_screen(sql, 11, MONDAY.date())
        assert "3</b> / 7" in page.text and "28 Dec" in page.text and "3 Jan 2027" in page.text
        assert (
            "Wins <b>2</b>" in page.text
            and "Draws <b>1</b>" in page.text
            and "Losses <b>0</b>" in page.text
        )
        back = "week" if rewards.week_start() == MONDAY.date() else "week.prev"
        assert f"p:game.ttt/{back}" in actions(page)
        assert "No ranked games" in (await rewards.week_screen(sql, 55, MONDAY.date())).text
    with pytest.raises(ValueError):
        await rewards.week_screen(sql, 11, date(2027, 1, 3))


@pytest.mark.parametrize("page", ["awards", "collection", "animal", "week", "week.prev"])
async def test_all_languages_and_real_renderers(sql, page):
    await played(sql, 1, 0, when=datetime.now(UTC))

    async def build(language):
        with using(language):
            result = await card(sql, page, "owl" if page == "collection" else "cat")
            assert result.cache_key is None and len(result.text.encode("utf-16-le")) <= 2048
            assert all(len(k.encode()) <= 64 for k in actions(result) if k)
            with Image.open(BytesIO(result.image)) as image:
                assert image.width == 960 and 400 <= image.height <= 900
                image.verify()
            if language != "ru":
                assert not re.search("[А-Яа-яЁё]", result.text)
                assert not re.search(
                    "[А-Яа-яЁё]", "".join(b.text for row in result.keyboard.inline_keyboard for b in row)
                )
            return result.image

    images = await asyncio.gather(*(build(lang) for lang in ("ru", "en", "zh")))
    assert len(set(images)) == 3


async def test_goals_crossed_at_most_once_over_long_card_history(sql):
    # One shared board can be reused for many rounds, with unrelated games in between.
    await sql.execute("""INSERT INTO match_history(match_id,version,game,player_a,player_b,result,played_at)
       SELECT 'repeat',i, CASE WHEN i%7=0 THEN 'radio' ELSE 'ttt' END, 11,12,
        CASE WHEN i%7=0 THEN 3 WHEN i%6=0 THEN 1 ELSE 0 END,
        now()-interval '5 days'+i*interval '10 seconds'
       FROM generate_series(1,10000) AS i""")
    counts = await rewards._counts(sql, 11)
    assert counts["played"] == 10000 and counts["kinds"] == 2 and counts["together"] == 10000 // 7
    assert counts["streak"] == 11
    assert await rewards.new_unlocks(sql, 11, "repeat", 1) == "🥇 Первая победа  ·  🦉"
    assert "🐺" in await rewards.new_unlocks(sql, 11, "repeat", 8)
    assert "🦄" in await rewards.new_unlocks(sql, 11, "repeat", 25)
    assert await rewards.new_unlocks(sql, 11, "repeat", 10000) == ""
