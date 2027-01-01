"""Party switching in two-player practice and isolation from competitive games."""

from types import SimpleNamespace as NS

import pytest

from app import db
from app.catalog import GAMES, search
from app.model import Invalid
from app.play import players, service, ui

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
    keys = [x.id.split(":")[-1] for x in choices]
    assert keys[:4] == ["daily", "series", "party", "categories"]
    assert "Игра дня" in choices[0].title
    assert keys[4:] == [g.key for g in search("")]
    assert len({c.id for c in choices}) == len(choices) == len(GAMES) + 4 <= 50
    assert all("Правила" in x.reply_markup.inline_keyboard[0][-1].text for x in choices[:1] + choices[4:])


async def test_all_sample_boards_on_one_card(sql):
    cards = await find(sql, "проба")
    assert len(cards) == len(GAMES)
    await press(sql, 1, cards[0].id)
    for i, game in enumerate(search("")):
        m = await current(sql)
        assert m["state"]["_practice"] and m["game"] == game.key
        screen = ui.match_screen(m)
        assert "Разминка" in screen.text
        pair = players.Players.of(m)
        assert pair.icons[0] != pair.icons[1]
        assert pair.names == ["Alex · автор", "Alex · гость"]
        assert pair.headline(m["state"]) in screen.text
        for seat in (0, 1):
            assert (await press(sql, seat, action(m, "!who")))[0].startswith("Ты " + pair.label(seat))
        assert (await press(sql, 1, "r:" + game.key))[0] == players.public_rules(game.rules)
        rules, alert = await press(sql, 1, action(m, "!rules"))
        assert alert and rules == service.match_rules(m)
        # Longer rules use a protected ephemeral message instead of a short alert.
        assert rules.strip() and len(rules.encode("utf-16-le")) < 2 * 4096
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
    assert finished["state"]["_mini"] == "rich"
    assert not await sql.fetchval("SELECT count(*) FROM scores")
    assert not await sql.fetchval("SELECT count(*) FROM match_history")
    await press(sql, 1, action(finished, "!reset"))
    reset = await current(sql)
    assert "result" not in reset["state"]
    assert reset["state"]["_mini"] == "rich"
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
    winner = players.Players.of(finish).label(0)
    assert "Победа · " + winner in ui.match_screen(finish).text
    for i in [0, 1]:
        answer, alert = await press(sql, i, action(finish, "!score"))
        assert alert and f"Побед {1 - i}" in answer
    for i in [0, 1]:
        await press(sql, i, action(finish, "!again"))
    new = await current(sql)
    assert new["users"] == [100, 99]
    assert players.Players.of(new).icons == players.Players.of(finish).icons[::-1]
    assert players.Players.of(new).label(0) in ui.match_screen(new).text
    assert winner in (await press(sql, 0, action(new, "!who")))[0]


async def test_whose_turn_when_names_match(sql):
    (offer,) = await find(sql, "ttt")
    await press(sql, 1, offer.id)
    for seat in [0, 1]:
        match = await current(sql)
        assert "Сейчас твой ход." in (await press(sql, seat, action(match, "!who")))[0]
        other, popup = await press(sql, 1 - seat, action(match, "!who"))
        assert popup and other.endswith(f"Сейчас ходит {players.Players.of(match).label(seat)}.")
        await press(sql, seat, action(match, ["a1", "b2"][seat]))


async def profile_press(sql, actor, key, message_id=72):
    user = USERS[actor]
    msg = NS(chat=NS(type="private", id=user.id), message_id=message_id)
    async with sql.acquire() as conn, conn.transaction():
        return await service.callback(conn, NS(message=msg, from_user=user, data="p:" + key))


async def test_preferences_are_private_and_only_affect_new_games(sql):
    for i, user in enumerate(USERS):
        await sql.execute(
            "INSERT INTO profiles(uid,name,screen) VALUES ($1,$2,72)", user.id, user.first_name
        )
        await profile_press(sql, i, "animal.fox")
    with pytest.raises(Invalid):
        await profile_press(sql, 1, "animal.tiger", message_id=30)
    with pytest.raises(Invalid):
        await profile_press(sql, 1, "animal.unknown")
    (offer,) = await find(sql, "ttt")
    await press(sql, 1, offer.id)
    old = await current(sql)
    assert old["state"]["_animals"][0] == "fox" and old["state"]["_animals"][1] != "fox"
    await profile_press(sql, 1, "animal.frog")
    assert await current(sql) == old
    await press(sql, 1, offer.id, inline="another")
    other = await db.game_by_id(sql, service.slot("another"))
    assert other["state"]["_animals"] == ["fox", "frog"]
    assert (
        await sql.fetchval("SELECT page FROM profiles WHERE uid=$1", USERS[1].id) == "hand." + other["id"]
    )
    await profile_press(sql, 1, "animal")
    pref = dict(await sql.fetchrow("SELECT * FROM profiles WHERE uid=$1", USERS[1].id))
    card = ui.menu(pref, "testbot")
    assert card.cache_key is None and "🐸 Лягушка" in card.text
    await profile_press(sql, 1, "train.ttt")
    page = await sql.fetchval("SELECT page FROM profiles WHERE uid=$1", USERS[1].id)
    training = await db.game_by_id(sql, page[5:])
    assert "🐸 Твой ход" in ui.match_screen(training).text
    await profile_press(sql, 1, "animal.random")
    assert await sql.fetchval("SELECT animal FROM profiles WHERE uid=$1", USERS[1].id) is None


async def test_hit_after_stand_updates_public_card_count_and_only_reveals_total_to_actor(sql):
    (offer,) = await find(sql, "twenty")
    await press(sql, 1, offer.id)
    m = await current(sql)
    m["state"].update(hands=[["К♦", "Д♠"], ["7♣", "7♦"]], deck=["К♣", "Т♥"])
    await sql.execute("UPDATE matches SET state=$1 WHERE id=$2", m["state"], m["id"])
    await press(sql, 0, action(m, "stand"))
    m = await current(sql)
    before = ui.match_screen(m, controls_only=True).text
    toast, alert = await press(sql, 1, action(m, "hit"))
    assert not alert and "15 из 21" in toast and "Продолжай" in toast
    current_hand = await current(sql)
    after = ui.match_screen(current_hand, controls_only=True).text
    assert before != after and "Карт " in after and "15" not in after and "Т♥" not in after
    assert "Т♥" not in (await press(sql, 0, action(current_hand, "?hand")))[0]
    with pytest.raises(Invalid):
        await press(sql, 1, action(m, "hit"))
    assert len((await current(sql))["state"]["hands"][1]) == 3
    toast, _ = await press(sql, 1, action(current_hand, "hit"))
    assert "Твои карты" not in toast and (await current(sql))["state"]["rounds"] == 1


async def test_fast_input_is_bound_to_a_single_attempt_and_preserves_secret(sql):
    (offer,) = await find(sql, "cipher")
    await press(sql, 1, offer.id)
    start = await current(sql)
    start["state"].update(codes=["412", "312"], _animals=["bear", "fox"])
    await sql.execute("UPDATE matches SET state=$1 WHERE id=$2", start["state"], start["id"])
    for seat, code in [(0, "461"), (1, "236"), (0, "146")]:
        m = await current(sql)
        for digit in code:
            toast, alert = await press(sql, seat, action(m, digit))
            assert not alert
        assert code in toast and "Одна цифра есть, но стоит не там" in toast
        with pytest.raises(Invalid, match="Сейчас ходит"):
            await press(sql, seat, action(m, "5"))
    m = await current(sql)
    text = ui.match_screen(m).text
    assert "Сейчас ходит 🦊 Alex · гость" in text and "🐻 146" in text
    assert "412" not in text and "312" not in text
    assert "Сейчас твой ход" in (await press(sql, 1, action(m, "!who")))[0]
    assert "412" in (await press(sql, 0, action(m, "?notes")))[0]  # available off turn
    await press(sql, 1, action(m, "5"))
    with pytest.raises(Invalid):
        await press(sql, 1, action(start, "2"))
    await press(sql, 1, action(await current(sql), "undo"))
    with pytest.raises(Invalid):
        await press(sql, 1, action(m, "2"))
    assert (await current(sql))["state"]["draft"] == ""


@pytest.mark.parametrize("partial", ["", "12", "4612"])
def test_legacy_cipher_resignation_and_stable_icons(partial):
    state = GAMES["cipher"].new() | {"codes": ["412", "312"]}
    for digit in partial:
        GAMES["cipher"].play(state, state["turn"], digit)
    m = {
        "id": "oldcard",
        "game": "cipher",
        "inline_id": "shared",
        "version": 2,
        "state": state,
        "names": ["Alex", "Alex"],
        "replay": None,
    }
    pair = players.Players.of(m)
    m["version"] += 1
    assert players.Players.of(m) == pair and pair.icons[0] != pair.icons[1]
    state.update(_retired=0, result=1)
    card = ui.match_screen(m)
    assert card.image.startswith(b"\xff\xd8") and "412" not in card.text and "312" not in card.text
    assert pair.label(0) in card.text and pair.label(1) in card.text


async def test_same_message_game_change_requires_the_other_user_and_keeps_history(sql):
    # Switching to a different photo game in the same message is a classic control.
    await sql.execute(
        "INSERT INTO profiles(uid,name,classic_boards,auto_cards) VALUES($1,$2,true,false)",
        USERS[0].id,
        USERS[0].first_name,
    )
    (entry,) = await find(sql, "ttt")
    await press(sql, 1, entry.id)
    for i, pos in enumerate(["a1", "b1", "a2", "b2", "a3"]):
        await press(sql, i % 2, action(await current(sql), pos))
    end = await current(sql)
    original = players.Players.of(end)
    key = action(end, "!pick.0")
    assert any(
        b.callback_data == key
        for row in ui.match_screen(end, "DemoBot").keyboard.inline_keyboard
        for b in row
    )
    await press(sql, 0, key)
    for invalid in ("!pick.123", "!accept.any", "!offer.unknown", "!again"):
        with pytest.raises(Invalid):
            await press(sql, 1, action(end, invalid))
    await press(sql, 0, action(end, "!pick.1"))
    await press(sql, 0, action(end, "!pick.0"))
    await press(sql, 0, action(end, "!offer.wave"))
    proposal = await current(sql)
    assert proposal["version"] == end["version"]
    card = ui.match_screen(proposal, "DemoBot")
    assert "На одной волне" in card.text and "на счёт" in card.text
    accept = card.keyboard.inline_keyboard[0][0].callback_data
    with pytest.raises(Invalid):
        await press(sql, 0, accept)
    await press(sql, 1, action(end, "!close"))
    assert await current(sql) == end
    await press(sql, 0, key)
    await press(sql, 1, action(end, "!offer.wave"))
    with pytest.raises(Invalid):
        await press(sql, 0, accept)
    async with sql.acquire() as conn:
        await db.setup(conn)
    assert await sql.fetchval("select count(*) from match_history") == 1
    new_button = (
        ui.match_screen(await current(sql), "DemoBot").keyboard.inline_keyboard[0][0].callback_data
    )
    await press(sql, 0, new_button)
    new = await current(sql)
    assert new["version"] == end["version"] + 1 and new["game"] == "wave"
    assert new["users"] == end["users"][::-1]
    assert players.Players.of(new).icons == original.icons[::-1]
    assert not new["state"]["_practice"] and new["state"]["_step"] == 0
    answer = next(w for w in ("дом", "дым", "да") if w not in new["state"]["pair"])
    for user in [0, 1]:
        for action_name in ["~" + c for c in answer] + ["~ok"]:
            await press(sql, user, action(await current(sql), action_name))
    assert await sql.fetchval("select count(*) from match_history") == 2
    assert await sql.fetchval("select sum(played) from scores") == 4


async def test_incomplete_clue_preserves_turn_and_draft_from_both_keyboards(sql):
    (entry,) = await find(sql, "clues")
    await press(sql, 1, entry.id)
    m = await current(sql)
    answer = m["state"]["cards"][0][0]
    draft = answer[:-1]
    for letter in draft:
        await press(sql, 0, action(m, "~" + letter))
    before = await current(sql)
    with pytest.raises(Invalid, match="Попытка сохранена"):
        await press(sql, 0, action(m, "~ok"))
    match = service.ANSWER.fullmatch(f"ход {m['id']} {m['version']} {draft}")
    async with sql.acquire() as conn, conn.transaction():
        for commit in (False, True):
            with pytest.raises(Invalid, match="Попытка сохранена"):
                await service.text_result(conn, USERS[0], match, commit)
    assert await current(sql) == before
    await press(sql, 0, action(m, "~" + answer[-1]))
    await press(sql, 0, action(m, "~ok"))
    assert (await current(sql))["state"]["cleared"] == [True]


@pytest.mark.parametrize("query", ["бот fleet", "bot fleet", "练习 fleet"])
async def test_localized_training_prefix(sql, query):
    choices = await find(sql, query)
    assert [row.id.split(":")[-1] for row in choices] == ["fleet"]
    assert choices[0].title.endswith("С ботом")
