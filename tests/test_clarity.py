"""Specific UI and privacy regressions. No live accounts or Telegram calls."""

from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest

from app import db
from app.catalog import GAMES
from app.delivery.telegram import Runtime
from app.games.tactics import mines
from app.model import Invalid
from app.play import personal, service, ui


def match(key, **overrides):
    return {
        "game": key,
        "id": "abcdefghijkl",
        "inline_id": "board",
        "version": 7,
        "users": [11, 12],
        "names": ["Alex", "Alex"],
        "replay": None,
        "state": GAMES[key].new() | {"_animals": ["bird", "lion"], "_step": 3} | overrides,
    }


def sample():
    return match(
        "mines",
        turn=0,
        scores=[2, 1],
        log="② Б4 · чисто, +1.",
        open=[6, 7, 8, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 24, 25, 26, 27, 28, 30, 31],
        mines=[0, 9, 17, 23, 29, 32],
    )


def test_visible_board_and_counts():
    m = sample()
    s = m["state"]
    grid = mines.view(s).grid
    assert grid[2] == ["", "", "1", "1", "3", "·"]
    assert grid[3] == ["", "", "", "", "3", "·"]
    assert grid[4] == ["", "1", "1", "1", "2", "·"]
    assert "Е3, Е4, Е5" in mines.explain(s, 22)
    assert "В каждой" in mines.explain(s, 22)
    assert "Г2" in mines.explain(s, 14) and "В этой клетке мина" in mines.explain(s, 14)
    assert "Е4, Е5" in mines.explain(s, 28)
    assert "уже открыта" in mines.explain(s, 12)
    assert "уже взорвалась" in mines.explain(s | {"open": s["open"] + [17]}, 17)
    assert "Уже взорвалось 1" in mines.explain(s | {"open": s["open"] + [17]}, 22)
    # Neither a player's guess nor any particular hidden layout can change the deduction.
    assert mines.explain(s, 22) == mines.explain(s | {"flags": [17]}, 22)
    other = s | {"open": [22], "mines": [15, 16, 17, 0, 1, 2]}
    assert mines.explain(s | {"open": [22]}, 22) == mines.explain(other, 22)
    for i in range(36):
        assert len(mines.explain(s, i).encode("utf-16-le")) <= 390
    with pytest.raises(Invalid):
        mines.explain(s, 36)


async def test_number_popup_and_flag_not_a_move(sql):
    user = NS(id=11, first_name="Alex")
    other = NS(id=12, first_name="Alex")
    (invitation,) = await service.inline(sql, NS(query="mines", from_user=user), {})

    async def press(sender, data):
        cb = NS(
            from_user=sender, inline_message_id="board", message=None, chat_instance="test", data=data
        )
        async with sql.acquire() as conn, conn.transaction():
            return await service.callback(conn, cb)

    await press(other, invitation.id)
    mid = service.slot("board")
    await sql.execute("UPDATE matches SET state=$2 WHERE id=$1", mid, sample()["state"])

    async def current():
        return await db.game_by_id(sql, mid)

    async def button(suffix):
        m = await current()
        rows = ui.match_screen(m, "DemoBot").keyboard.inline_keyboard
        return next(
            b.callback_data for row in rows for b in row if (b.callback_data or "").endswith(":" + suffix)
        )

    before = await current()
    clue = await button("!cell22")
    text, alert = await press(other, clue)
    assert alert and "Е3, Е4, Е5" in text and await current() == before
    with pytest.raises(Invalid):
        await press(NS(id=33, first_name="Guest"), clue)
    stale = await button("c9")
    await press(user, await button("flag"))
    with pytest.raises(Invalid):
        await press(user, stale)
    with pytest.raises(Invalid):
        await press(other, await button("c9"))
    await press(user, await button("c9"))
    marked = await current()
    assert marked["state"]["flags"] == [9] and marked["version"] == before["version"] + 2
    assert (await press(other, await button("!cell9")))[1]
    for action in ("flag", "cancel", "flag", "c9"):
        await press(user, await button(action))
    assert (await current())["state"] == before["state"]
    assert await sql.fetchval("SELECT count(*) FROM scores") == 0
    await press(user, await button("c9"))
    after = (await current())["state"]
    assert (after["_step"], after["turn"], after["scores"]) == (4, 1, [0, 1])


async def test_cipher_owner_only_and_out_of_turn():
    m = match("cipher", codes=["412", "563"])
    pristine = deepcopy(m)
    public = ui.match_screen(m, "DemoBot")
    buttons = {b.text: b.callback_data for row in public.keyboard.inline_keyboard for b in row}
    assert buttons["🔐 Мой код"].endswith(":?code")
    assert buttons["📋 Попытки"].endswith(":?notes")
    assert buttons["💡 Подсказка"].endswith(":!tip")
    for a in ("?code", "?notes", "!tip", "!who"):
        for uid, code, other in ((11, "412", "563"), (12, "563", "412")):
            body, alert = await service.move(None, m, NS(id=uid), 7, a)
            assert alert and code in body and other not in body
            assert code not in public.text and code not in personal.screen(m, 23 - uid).text
        with pytest.raises(Invalid):
            await service.move(None, m, NS(id=55), 7, a)
    assert m == pristine


def test_spacing_and_legacy_rules():
    offer = ui.invitation(GAMES["wave"], "A<&>")
    assert "A&lt;&amp;&gt;" in offer and len(offer.split("\n\n")) == 4
    wave = match("wave", pair=["собака", "трава"])
    card = ui.match_screen(wave, "DemoBot")
    title, turn, topic, question, action = card.text.split("\n\n")
    assert "На одной волне" in title and "тайно" in turn
    assert "собака" in topic and question.endswith("?") and "Подтвердить" in action
    assert "</b>\n\nТы" in personal.screen(wave, 11).text
    m = match("nim")
    assert "от 1 до 3" in service.match_rules(m)
    m["state"] = {"turn": 0, "piles": [2, 5, 6]}
    assert "любое число" in service.match_rules(m)
    assert "от 1 до 3" not in ui.match_screen(m).text


@pytest.mark.parametrize("key", ["mines", "dig", "trail", "capture", "stars", "fleet"])
def test_grid_buttons_reflect_cells_without_coordinates(key):
    m = sample() if key == "mines" else match(key)
    board = GAMES[key].view(m["state"])
    buttons = ui.match_screen(m, "DemoBot").keyboard.inline_keyboard
    for y, cells in enumerate(board.grid):
        for x, cell in enumerate(cells):
            b = buttons[y][x]
            assert b.text == (cell or "\u2800")
            if board.rows[y][x][1] == "-":
                if key == "mines":
                    assert b.callback_data.endswith(f":!cell{y * 6 + x}")
                else:
                    assert b.disabled is not None and b.callback_data is None
            else:
                assert b.callback_data.endswith(f":c{y * len(cells) + x}")


async def test_rules_confirmation_after_ephemeral_delivery():
    bot = AsyncMock()
    app = Runtime(bot, None, "https://example.invalid")
    cb = NS(id="mine", data="g:abcdefghijkl:7:!rules")
    await app.answer(cb, GAMES["mines"].rules, True)
    params = bot.send_message.await_args.kwargs
    assert (
        params["chat_id"] is None and params["ephemeral_message_parameters"].callback_query_id == "mine"
    )
    assert params["protect_content"]
    assert "только тебе" in bot.answer_callback_query.await_args.kwargs["text"]
    bot.reset_mock()
    await app.answer(cb, GAMES["nim"].rules, True)
    bot.send_message.assert_not_awaited()
    assert bot.answer_callback_query.await_args.kwargs["show_alert"]
