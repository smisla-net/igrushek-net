"""End-to-end event boundaries without Telegram. Each SQL test gets its own empty schema."""

import asyncio
from types import SimpleNamespace as NS
from unittest.mock import create_autospec

import pytest
from aiogram import Bot

from app import db
from app.catalog import GAMES
from app.delivery.telegram import Runtime
from app.model import Invalid
from app.play import players, service, ui

ALICE = NS(id=101, first_name="Аня <a>&")
BOB = NS(id=102, first_name="Борис")
OTHER = NS(id=103, first_name="Варя")
INLINE = "card"
ROOM = "private-conversation"


def press(user, data, inline=INLINE, room=ROOM, message=None):
    return NS(from_user=user, data=data, inline_message_id=inline, chat_instance=room, message=message)


async def event(pool, callback, handler=service.callback):
    async with pool.acquire() as conn, conn.transaction():
        return await handler(conn, callback)


async def offer(pool, key):
    results = await service.inline(pool, NS(from_user=ALICE, query=key), {})
    invitation = results[0]
    assert "&lt;a&gt;&amp;" in invitation.input_message_content.message_text
    assert invitation.reply_markup.inline_keyboard[0][0].callback_data == invitation.id
    return invitation.id


async def room(pool, key):
    data = await offer(pool, key)
    await event(pool, press(BOB, data))
    return await db.game_by_id(pool, service.slot(INLINE))


def move(match, action, user=ALICE, **kwargs):
    return press(user, f"g:{match['id']}:{match['version']}:{action}", **kwargs)


@pytest.fixture
def no_graphics(monkeypatch):
    monkeypatch.setattr(ui.picture, "cover", lambda *_a, **_kw: b"cover")
    monkeypatch.setattr(ui.picture, "board", lambda *_a, **_kw: b"board")


def test_game_details_open_from_catalog_and_back(no_graphics):
    listing = ui.menu({"page": "cat.all.0", "fav": []}, "TestGameBot")
    target = listing.keyboard.inline_keyboard[0][0].callback_data.removeprefix("p:")
    card = ui.menu({"page": target, "fav": []}, "TestGameBot")
    key = target.partition("/")[0].removeprefix("game.")
    assert GAMES[key].title in card.text
    assert any(b.callback_data == "p:cat.all.0" for row in card.keyboard.inline_keyboard for b in row)


def test_favourites_second_page(no_graphics):
    fav = list(GAMES)[: ui.PER_PAGE + 1]
    first = ui.menu({"page": "fav", "fav": fav}, "TestGameBot")
    page = first.keyboard.inline_keyboard[-2][-1].callback_data.removeprefix("p:")
    last = ui.menu({"page": page, "fav": fav}, "TestGameBot")
    assert GAMES[fav[-1]].title in last.keyboard.inline_keyboard[0][0].text


def test_all_games_can_end_early_with_only_replay_actions(no_graphics):
    for game in GAMES.values():
        state = game.new()
        state.update(_retired=0, result=4 if game.category == "coop" else 1)
        screen = ui.match_screen(
            {
                "game": game.key,
                "id": "abcd1234abcd",
                "inline_id": INLINE,
                "names": [ALICE.first_name, BOB.first_name],
                "version": 2,
                "state": state,
                "replay": None,
            }
        )
        assert "&lt;a&gt;&amp;" in screen.text and "<a>" not in screen.text, game.key
        buttons = [b for row in screen.keyboard.inline_keyboard for b in row]
        assert [b.callback_data for b in buttons if b.callback_data] == [
            "g:abcd1234abcd:2:!again",
            "g:abcd1234abcd:2:!rules",
            "g:abcd1234abcd:2:!score",
        ], game.key


async def test_reject_malformed_callbacks_and_cross_profile_navigation(sql):
    for data in ("", "g:::!", "j:broken", "j::::", "g:abcdefghijkl:0:", "p:home", "r:missing"):
        with pytest.raises(Invalid):
            await event(sql, press(ALICE, data))
    msg = NS(message_id=41, chat=NS(type="private", id=ALICE.id))
    await sql.execute("INSERT INTO profiles(uid,name,screen) VALUES ($1,'Аня',41)", ALICE.id)
    profile = await sql.fetchrow("SELECT * FROM profiles")
    for user, page in (
        (BOB, "home"),
        (ALICE, "play.abcd1234abcd"),
        (ALICE, "cat.all.-1"),
        (ALICE, "train.unknown"),
        (ALICE, "fav.unknown"),
        (ALICE, "game.ttt//fav"),
    ):
        with pytest.raises(Invalid):
            await event(sql, press(user, "p:" + page, inline=None, message=msg))
    assert await sql.fetch("SELECT * FROM profiles") == [profile]
    for table in ("matches", "delivery"):
        assert await sql.fetchval(f"SELECT count(*) FROM {table}") == 0


async def test_private_training_button_bound_to_current_screen(sql):
    await sql.execute("INSERT INTO profiles(uid,name,screen) VALUES ($1,'Аня',21)", ALICE.id)
    msg = NS(message_id=21, chat=NS(type="private", id=ALICE.id))
    await event(sql, press(ALICE, "p:train.ttt", inline=None, message=msg))
    active = await sql.fetchval("SELECT page FROM profiles WHERE uid=$1", ALICE.id)
    match = await db.game_by_id(sql, active.removeprefix("play."))
    assert match["inline_id"] is None
    await event(sql, press(ALICE, "p:home", inline=None, message=msg))
    with pytest.raises(Invalid):
        await event(sql, move(match, "a3", inline=None, message=msg))
    assert (await db.game_by_id(sql, match["id"]))["version"] == 0


async def test_racing_joins_then_late_inline_feedback(sql):
    data = await offer(sql, "ttt")
    results = await asyncio.gather(
        *(event(sql, press(user, data)) for user in (BOB, OTHER)),
        return_exceptions=True,
    )
    assert sum(isinstance(res, Invalid) for res in results) == 1
    assert sum(isinstance(res, tuple) for res in results) == 1
    await event(sql, NS(result_id=data, inline_message_id=INLINE, from_user=ALICE), service.chosen)
    match = await db.game_by_id(sql, service.slot(INLINE))
    assert match["users"] in ([ALICE.id, BOB.id], [ALICE.id, OTHER.id])
    assert match["room"] == ROOM and match["version"] == 1
    assert await sql.fetchval("SELECT count(*) FROM matches") == 1


async def test_expired_offer_cannot_be_used(sql):
    data = await offer(sql, "ttt")
    await sql.execute("UPDATE offers SET created=now()-interval '73 hours'")
    with pytest.raises(Invalid):
        await event(sql, press(BOB, data))
    assert await sql.fetchval("SELECT count(*) FROM matches") == 0


async def test_wrong_room_actor_illegal_move_and_stale_turn(sql):
    m = await room(sql, "ttt")
    for callback in (
        move(m, "a3", OTHER),
        move(m, "a3", BOB),
        move(m, "a3", room="other chat"),
        move(m, "a3", inline="forwarded"),
        move(m, "z9"),
        move(m, "text:слово"),
        move(m, "!again"),
        move(m, "!give", OTHER),
    ):
        with pytest.raises(Invalid):
            await event(sql, callback)
    assert (await db.game_by_id(sql, m["id"]))["state"] == m["state"]
    await event(sql, move(m, "a3"))
    with pytest.raises(Invalid):
        await event(sql, move(m, "b3", BOB))
    assert (await db.game_by_id(sql, m["id"]))["state"]["moves"] == 1
    await sql.execute("UPDATE matches SET updated=now()-interval '73 hours'")
    with pytest.raises(Invalid):
        await event(sql, move(m, "!sync"))


async def test_hidden_fleet_bound_to_seat_and_room(sql):
    m = await room(sql, "fleet")
    for seat, user in enumerate((ALICE, BOB)):
        text, alert = await event(sql, move(m, "?fleet", user))
        assert alert and text == players.Players.of(m).translate(
            GAMES["fleet"].secret(m["state"], seat, "?fleet")
        )
        assert len(text) <= 200
    for callback in (
        move(m, "?fleet", OTHER),
        move(m, "?fleet", room="wrong"),
        move(m, "?dice"),
    ):
        with pytest.raises(Invalid):
            await event(sql, callback)
    assert await db.game_by_id(sql, m["id"]) == m


async def test_same_revision_simultaneous_choices_are_atomic(sql):
    m = await room(sql, "rps")
    await asyncio.gather(event(sql, move(m, "0")), event(sql, move(m, "1", BOB)))
    current = await db.game_by_id(sql, m["id"])
    assert current["version"] == m["version"] + 2
    assert current["state"]["rounds"] == 1
    assert current["state"]["pending"] == [None, None]
    with pytest.raises(Invalid):
        await event(sql, move(m, "2", BOB))
    await event(sql, move(current, "0"))
    changed = await db.game_by_id(sql, m["id"])
    with pytest.raises(Invalid):
        await event(sql, move(changed, "2"))
    assert (await db.game_by_id(sql, m["id"]))["state"]["pending"] == [0, None]


async def test_word_preview_never_publishes_choice_and_commit_is_idempotent(sql, no_graphics):
    m = await room(sql, "wave")
    word = "путеводитель"
    phrase = f"ход {m['id']} {m['version']} {word}"
    (suggestion,) = await service.inline(sql, NS(from_user=ALICE, query=phrase), {})
    assert word not in suggestion.input_message_content.message_text.lower()
    assert await db.game_by_id(sql, m["id"]) == m
    chosen = NS(query=phrase, from_user=ALICE, result_id=suggestion.id, inline_message_id=None)
    await event(sql, chosen, service.chosen)
    current = await db.game_by_id(sql, m["id"])
    assert current["state"]["pending"] == [word, None]
    screen = ui.match_screen(current)
    assert word not in screen.text.lower()
    assert word not in screen.keyboard.model_dump_json().lower()
    for user in (ALICE, OTHER):
        chosen.from_user = user
        with pytest.raises(Invalid):
            await event(sql, chosen, service.chosen)
    chosen.from_user = BOB
    (other,) = await service.inline(sql, NS(from_user=BOB, query=phrase), {})
    chosen.result_id = other.id
    await event(sql, chosen, service.chosen)
    assert (await db.game_by_id(sql, m["id"]))["state"]["result"] == 3
    assert await sql.fetchval("SELECT sum(wins) FROM scores") == 2


async def test_surrender_replay_requires_both_players_and_scores_once(sql, no_graphics):
    m = await room(sql, "ttt")
    await event(sql, move(m, "!give"))
    assert await sql.fetchval("SELECT count(*) FROM scores") == 0
    await event(sql, move(m, "!give"))
    done = await db.game_by_id(sql, m["id"])
    assert done["state"]["result"] == 1
    assert BOB.first_name in ui.match_screen(done).text
    await event(sql, move(done, "!again"))
    with pytest.raises(Invalid):
        await event(sql, move(done, "!again"))
    await event(sql, move(done, "!again", BOB))
    restarted = await db.game_by_id(sql, m["id"])
    assert restarted["users"] == [BOB.id, ALICE.id]
    assert "result" not in restarted["state"]
    assert await sql.fetchval("SELECT sum(played) FROM scores") == 2
    assert await sql.fetchval("SELECT sum(wins) FROM scores") == 1


async def test_changed_board_during_edit_gets_a_second_delivery(sql):
    await db.enqueue(sql, "m:table")
    first = await db.claim(sql)
    await db.enqueue(sql, "m:table")
    assert await db.claim(sql) is None
    await db.finish(sql, first)
    latest = await db.claim(sql)
    assert latest["seq"] > first["seq"]
    await db.finish(sql, latest)
    assert await db.claim(sql) is None


async def test_newer_move_during_retry_preserves_latest_and_delayed_verification(sql):
    await db.enqueue(sql, "m:board")
    failure = await db.claim(sql)
    await db.finish(sql, failure, 0, uncertain=True)
    retry = await db.claim(sql)
    await db.enqueue(sql, "m:board")
    assert not await db.claim(sql)
    await db.finish(sql, retry)
    newer = await db.claim(sql)
    assert newer["seq"] > retry["seq"] and newer["repair_at"] == retry["repair_at"]
    await db.finish(sql, newer)
    assert not await db.claim(sql)
    await sql.execute("UPDATE delivery SET repair_at=now(),due=now()")
    repair = await db.claim(sql)
    assert repair["repair_at"] and not repair["pending_repair"]
    await db.finish(sql, repair)
    assert not await sql.fetchval("SELECT count(*) FROM delivery")


@pytest.mark.parametrize("retry", [None, 5])
async def test_expired_worker_cannot_finish_or_delay_new_worker(sql, retry):
    await db.enqueue(sql, "m:lease")
    expired = await db.claim(sql)
    await sql.execute("UPDATE delivery SET leased_until=now()-interval '1 second'")
    current = await db.claim(sql)
    before = await sql.fetchrow("SELECT * FROM delivery")
    await db.finish(sql, expired, retry)
    assert await sql.fetchrow("SELECT * FROM delivery") == before
    await db.finish(sql, current)
    assert await sql.fetchval("SELECT count(*) FROM delivery") == 0


async def test_duplicate_delivery_does_not_confirm_surrender(sql):
    bot = create_autospec(Bot, instance=True, spec_set=True)
    runtime = Runtime(bot, sql, "https://example.invalid")
    m = await room(sql, "ttt")
    user = NS(**vars(ALICE), is_bot=False)
    cb = move(m, "!give", user)
    cb.id = "test"
    update = NS(
        update_id=41, callback_query=cb, message=None, chosen_inline_result=None, inline_query=None
    )
    await asyncio.gather(runtime.act(update), runtime.act(update))
    assert await sql.fetchval("SELECT count(*) FROM receipts") == 1
    assert "result" not in (await db.game_by_id(sql, m["id"]))["state"]
    assert await sql.fetchval("SELECT count(*) FROM scores") == 0
    bot.answer_callback_query.assert_awaited_once()


async def test_rules_fit_alert_or_use_private_ephemeral_reply():
    bot = create_autospec(Bot, instance=True, spec_set=True)
    runtime = Runtime(bot, None, "https://example.invalid")
    game = max(GAMES.values(), key=lambda g: len(g.rules))
    cb = press(ALICE, "r:" + game.key)
    cb.id = "test"
    text, alert = await service.callback(None, cb)
    await runtime.answer(cb, text, alert)
    bot.answer_callback_query.assert_awaited_once()
    answer = bot.answer_callback_query.await_args.kwargs.get("text") or ""
    assert len(answer) <= 200
    if bot.send_message.await_count:
        params = bot.send_message.await_args.kwargs["ephemeral_message_parameters"]
        assert params.callback_query_id == cb.id
        assert params.receiver_user_id is None
    else:
        assert answer


async def test_secret_typing_by_both_users_after_stale_update(sql):
    m = await room(sql, "wave")
    original = ui.match_screen(m)
    for ch in "ёжик":
        for user in (ALICE, BOB):
            hint, alert = await event(sql, move(m, "~" + ch, user))
            assert not alert and hint.endswith(ch.upper())
    assert (await event(sql, move(m, "~show", BOB))) == ("Ваше слово · ЁЖИК", True)
    after = await db.game_by_id(sql, m["id"])
    assert ui.match_screen(after) == original
    await event(sql, move(m, "~ok"))
    with pytest.raises(Invalid):
        await event(sql, move(m, "~show"))
    current = await db.game_by_id(sql, m["id"])
    assert "ёжик" not in ui.match_screen(current).text.lower()
    assert current["state"]["_drafts"] == ["", "ёжик"]
    await event(sql, move(m, "~ok", BOB))
    final = await db.game_by_id(sql, m["id"])
    assert final["state"]["result"] == 3 and "_drafts" not in final["state"]
    assert await sql.fetchval("SELECT sum(wins) FROM scores") == 2


async def test_letter_bank_and_invalid_guess_preserve_draft(sql):
    m = await room(sql, "letters")
    with pytest.raises(Invalid):
        await event(sql, move(m, "~а"))
    await event(sql, move(m, "~open"))
    m = await db.game_by_id(sql, m["id"])
    with pytest.raises(Invalid):
        await event(sql, move(m, "~а", BOB))
    await event(sql, move(m, "~я"))
    with pytest.raises(Invalid):
        await event(sql, move(m, "~ok"))
    await event(sql, move(m, "~del"))
    word = m["state"]["word"]
    for c in word:
        await event(sql, move(m, "~" + c.lower()))
    await event(sql, move(m, "~ok"))
    assert (await db.game_by_id(sql, m["id"]))["state"]["result"] == 0


async def test_every_registration_accepts_an_invitation_and_a_move(sql):
    offers = await service.inline(sql, NS(from_user=ALICE, query=""), {})
    offers = [card for card in offers if card.id.split(":")[-1] in GAMES]
    assert len(offers) == len(GAMES)
    for result in offers:
        key = result.id.split(":")[-1]
        inline = "table-" + key
        await event(
            sql, NS(result_id=result.id, inline_message_id=inline, from_user=ALICE), service.chosen
        )
        await event(sql, press(BOB, result.id, inline=inline))
        m = await db.game_by_id(sql, service.slot(inline))
        options = [
            a
            for row in GAMES[key].view(m["state"]).rows
            for _, a in row
            if a != "-" and not a.startswith("?")
        ]
        for action in options:
            try:
                who = (ALICE, BOB)[m["state"].get("turn", 0)]
                if action == "input":
                    word = m["state"]["cards"][0][0] if key == "clues" else m["state"].get("word", "дом")
                    for ch in "щ" * len(word):
                        await event(sql, move(m, "~" + ch, who, inline=inline))
                    action = "~ok"
                await event(sql, move(m, action, who, inline=inline))
            except Invalid:
                continue
            break
        else:
            pytest.fail("No initial move for " + key)
        assert (await db.game_by_id(sql, m["id"]))["version"] == 2, key
    assert await sql.fetchval("SELECT count(*) FROM delivery") == len(GAMES)
