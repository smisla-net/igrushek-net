"""Party switching in two-player practice and isolation from competitive games."""

from types import SimpleNamespace as NS

import pytest

from app import db, service, ui
from app.catalog import GAMES, search
from app.model import Invalid

USERS = (NS(id=99, first_name="Alex"), NS(id=100, first_name="Alex"))


async def press(pool, actor, data, inline="deck"):
    c = NS(from_user=USERS[actor], inline_message_id=inline, message=None, chat_instance="two", data=data)
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(conn, c)


async def find(pool, q):
    return await service.inline(pool, NS(query=q, from_user=USERS[0]), {})


async def current(pool):
    return await db.game_by_id(pool, service.slot("deck"))


def action(m, suffix):
    return f"g:{m['id']}:{m['version']}:{suffix}"


@pytest.mark.parametrize("q", ["", "  ", "\u200b", "игры", "ВСЕ", "    все игры   "])
async def test_bare_username_shows_whole_catalog(sql, q):
    choices = await find(sql, q)
    assert [x.id.split(":")[-1] for x in choices] == [g.key for g in search("")]
    assert len(choices) == len(GAMES) and len(choices) <= 50
    assert all("Правила" in x.reply_markup.inline_keyboard[0][-1].text for x in choices)


async def test_all_sample_boards_on_one_card(sql):
    cards = await find(sql, "проба")
    assert len(cards) == len(GAMES)
    await press(sql, 1, cards[0].id)
    for i, game in enumerate(search("")):
        m = await current(sql)
        assert m["state"]["_practice"] and m["game"] == game.key
        screen = ui.match_screen(m)
        assert "Разминка" in screen.text
        assert "Alex · автор" in screen.text and "Alex · гость" in screen.text
        assert (await press(sql, 0, action(m, "!who")))[0].startswith("Вы играете за ①")
        assert (await press(sql, 1, action(m, "!who")))[0].startswith("Вы играете за ②")
        assert (await press(sql, 1, "r:" + game.key))[0] == game.rules
        assert sum(map(len, screen.keyboard.inline_keyboard)) <= 100
        await press(sql, i % 2, action(m, "!next"))
        with pytest.raises(Invalid):
            await press(sql, 1, action(m, "!prev"))
    assert (await current(sql))["game"] == search("")[0].key
    assert not await sql.fetchval("SELECT count(*) FROM scores")
    assert not await sql.fetchval("SELECT count(*) FROM match_history")
    assert await sql.fetchval("SELECT count(*) FROM matches") == 1


async def test_practice_finish_and_reuse_personal_offer(sql):
    (offer,) = await find(sql, "проба ttt")
    await press(sql, 1, offer.id)
    await press(sql, 1, offer.id, inline="second")
    assert await sql.fetchval("SELECT count(*) FROM matches") == 2
    for i, pos in enumerate(["a1", "b1", "a2", "b2", "a3"]):
        await press(sql, i % 2, action(await current(sql), pos))
    finished = await current(sql)
    assert finished["state"]["result"] == 0
    assert not await sql.fetchval("SELECT count(*) FROM scores")
    assert not await sql.fetchval("SELECT count(*) FROM match_history")
    await press(sql, 1, action(finished, "!reset"))
    assert "result" not in (await current(sql))["state"]
    assert (await db.game_by_id(sql, service.slot("second")))["version"] == 1


async def test_roles_survive_replay_and_score_is_personal(sql):
    (offer,) = await find(sql, "ttt")
    await press(sql, 1, offer.id)
    for cmd in ("!next", "!prev", "!reset"):
        with pytest.raises(Invalid):
            await press(sql, 0, action(await current(sql), cmd))
    for i, pos in enumerate(["a1", "b1", "a2", "b2", "a3"]):
        await press(sql, i % 2, action(await current(sql), pos))
    finish = await current(sql)
    assert "Победа · Alex · автор" in ui.match_screen(finish).text
    for i in [0, 1]:
        answer, alert = await press(sql, i, action(finish, "!score"))
        assert alert and f"Побед {1 - i}" in answer
    for i in [0, 1]:
        await press(sql, i, action(finish, "!again"))
    new = await current(sql)
    assert new["users"] == [100, 99]
    assert "① Alex · гость" in ui.match_screen(new).text
    assert "Вы отправили приглашение" in (await press(sql, 0, action(new, "!who")))[0]


async def test_whose_turn_when_names_match(sql):
    (offer,) = await find(sql, "ttt")
    await press(sql, 1, offer.id)
    for seat in [0, 1]:
        match = await current(sql)
        assert "Сейчас ваш ход." in (await press(sql, seat, action(match, "!who")))[0]
        other, popup = await press(sql, 1 - seat, action(match, "!who"))
        assert popup and other.endswith(f"Сейчас ход игрока {'①②'[seat]}.")
        await press(sql, seat, action(match, ["a1", "b2"][seat]))
