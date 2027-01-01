"""Telegram is mocked. Exercise both seats and the PostgreSQL outbox with no Telegram sessions."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, create_autospec

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendPhoto

from app import db, locales
from app.catalog import ALL, GAMES
from app.delivery.telegram import Runtime
from app.model import Invalid
from app.play import personal, service, ui

A, B, C = [NS(id=i, first_name="Alex") for i in (11, 12, 13)]


def example(game):
    return {
        "id": "example12345",
        "users": [11, 12],
        "names": ["Alex", "Alex"],
        "inline_id": "inline123",
        "state": game.new() | {"_animals": ["bear", "fox"]},
        "version": 1,
        "game": game.key,
        "replay": None,
    }


@pytest.mark.parametrize("game", ALL, ids=lambda g: g.key)
def test_personal_screen_is_recipient_bound_and_covers_both_seats(game):
    m = example(game)
    before = deepcopy(m)
    for uid, identity in [(11, "🐻 Alex · автор"), (12, "🦊 Alex · гость")]:
        private = personal.screen(m, uid)
        assert private.cache_key is None and private.image.startswith(b"\xff\xd8")
        assert "Ты  " + identity in private.text
        assert len(private.text.encode("utf-16-le")) <= 2048
        ready = "turn" not in m["state"] or m["state"]["turn"] == m["users"].index(uid)
        assert (locales.msg("ui.card_play") in private.text) == ready
        assert (locales.msg("ui.card_wait") in private.text) != ready
        popup = personal.popup(m, uid)
        assert identity in popup
        assert not set("—①②").intersection(popup + private.text)
    assert m == before
    with pytest.raises(Invalid):
        personal.screen(m, C.id)
    with pytest.raises(Invalid):
        personal.popup(m, C.id)


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
@pytest.mark.parametrize("first", (0, 1))
def test_secret_choice_waits_for_the_other_seat_only(lang, first):
    m = example(GAMES["bullets"])
    m["state"]["_mini"] = "rich"
    GAMES["bullets"].play(m["state"], first, "load")
    with locales.using(lang):
        waiting = personal.screen(m, m["users"][first]).text
        active = personal.screen(m, m["users"][1 - first]).text
        assert locales.msg("ui.card_wait") in waiting
        assert locales.msg("ui.card_play") not in waiting
        assert locales.msg("ui.card_play") in active
        assert locales.msg("ui.card_wait") not in active
        GAMES["bullets"].play(m["state"], 1 - first, "guard")
        for uid in m["users"]:
            assert locales.msg("ui.card_play") in personal.screen(m, uid).text


@pytest.fixture
def app(sql):
    bot = create_autospec(Bot, instance=True, spec_set=True)
    bot.send_photo.side_effect = lambda **kwargs: NS(message_id=100 + kwargs["chat_id"], photo=[])
    bot.send_rich_message.side_effect = lambda **kwargs: NS(message_id=200 + kwargs["chat_id"])
    bot.edit_message_text.return_value = True
    bot.edit_message_media.return_value = True
    runtime = Runtime(bot, sql, "https://example.invalid")
    runtime.username = "DemoBot"
    return runtime


async def opened(pool, *users):
    for user in users:
        await pool.execute("INSERT INTO profiles(uid,name,screen) VALUES($1,'Alex',42)", user.id)


async def join(pool, key="cipher", inline="board"):
    entry = await service.inline(pool, NS(from_user=A, query=key), {})
    async with pool.acquire() as conn, conn.transaction():
        await service.invite(conn, inline, entry[0].id, B, "group")
    mid = service.slot(inline)
    m = await db.game_by_id(pool, mid)
    if key == "cipher":
        m["state"].update(codes=["412", "563"])
        await pool.execute("UPDATE matches SET state=$2 WHERE id=$1", mid, m["state"])
    return m


async def act(pool, m, user, command):
    async with pool.acquire() as conn, conn.transaction():
        current = await db.game_by_id(conn, m["id"], True)
        return await service.move(conn, current, user, current["version"], command)


async def drain(runtime):
    targets = []
    async with asyncio.timeout(8):
        while True:
            item = await db.claim(runtime.pool)
            if item:
                targets.append(item["target"])
                assert len(targets) < 12
                await runtime.deliver(item)
            elif await runtime.pool.fetchval(
                "SELECT EXISTS (SELECT 1 FROM delivery WHERE auto_card AND tries=0 AND due<=now()+interval '3 seconds')"
            ):
                await asyncio.sleep(0.05)
            else:
                break
    assert await runtime.pool.fetchval("SELECT count(*) FROM delivery") == 0
    return set(targets)


async def navigate(pool, user, data):
    mid = await pool.fetchval("SELECT screen FROM profiles WHERE uid=$1", user.id)
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(
            conn,
            NS(
                from_user=user, data=data, message=NS(message_id=mid, chat=NS(id=user.id, type="private"))
            ),
        )


@pytest.mark.parametrize("classic", [False, True])
async def test_both_get_a_protected_new_card_then_edits_and_no_secret_goes_inline(app, classic):
    await opened(app.pool, A, B)
    if not classic:
        app.uploader.prepare = AsyncMock(return_value="card")
    await app.pool.execute("UPDATE profiles SET classic_boards=$2 WHERE uid=$1", A.id, classic)
    m = await join(app.pool)
    assert await drain(app) == {"m:" + m["id"], "p:11", "p:12"}
    if classic:
        shared = app.bot.edit_message_media.await_args.kwargs
        link = next(b.url for r in shared["reply_markup"].inline_keyboard for b in r if b.url)
        assert link == "https://t.me/DemoBot?start=match_" + m["id"]
        body = shared["media"].caption
        public = ui.match_screen(m, compact=True).image
        assert app.photos.size == len(public) < len(ui.match_screen(m).image)
        assert [data for _, data in app.photos._data.values()] == [public]
    else:
        shared = app.bot.edit_message_text.await_args.kwargs
        body = shared["rich_message"].html
        assert "https://t.me/DemoBot?start=match_" + m["id"] in body
        assert app.photos.size == 0
    assert shared["inline_message_id"] == "board"
    assert "412" not in body and "563" not in body
    assert app.bot.send_photo.await_count == 2 and app.bot.delete_message.await_count == 2
    for call in app.bot.send_photo.await_args_list:
        args = call.kwargs
        own, other = ("412", "563") if args["chat_id"] == 11 else ("563", "412")
        assert args["protect_content"] and "Твой код " + own in args["caption"]
        assert (
            other not in args["caption"]
            and args["photo"].data == personal.screen(m, args["chat_id"]).image
        )
    assert await app.pool.fetchval(
        "SELECT bool_and(card_notice IS NULL AND screen_protected) FROM profiles"
    )
    await act(app.pool, m, A, "1")
    await drain(app)
    assert app.bot.send_photo.await_count == 2
    media_chats = {c.kwargs.get("chat_id") for c in app.bot.edit_message_media.await_args_list}
    assert media_chats == ({11, 12, None} if classic else {11, 12})
    await navigate(app.pool, A, "p:home")
    await drain(app)
    await act(app.pool, m, A, "2")
    assert await drain(app) == {"m:" + m["id"], "p:12"}


async def test_link_checks_membership_and_late_start_and_never_delivers_to_spectator(app):
    m = await join(app.pool)
    assert await drain(app) == {"m:" + m["id"]}
    assert not app.bot.send_photo.await_count
    for user in (C, B):
        async with app.pool.acquire() as conn, conn.transaction():
            await service.private_message(conn, NS(from_user=user, text="/start match_" + m["id"]))
        await drain(app)
        sent = (app.bot.send_rich_message if user == C else app.bot.send_photo).await_args.kwargs
        assert sent["chat_id"] == user.id
        if user == C:
            assert "недоступна" in sent["rich_message"].html and "563" not in sent["rich_message"].html
            with pytest.raises(Invalid):
                await navigate(app.pool, C, "hr:" + m["id"])
        else:
            assert "Твой код 563" in sent["caption"] and sent["protect_content"]
            rules, visible = await navigate(app.pool, B, "hr:" + m["id"])
            assert visible and rules == service.match_rules(m) and "7 попыток" in rules
            assert "412" not in rules and "563" not in rules
    assert "Твой код 412" in (await act(app.pool, m, A, "!who"))[0]
    with pytest.raises(Invalid):
        await act(app.pool, m, C, "!who")


async def test_mute_manual_open_switch_rematch_and_finish(app):
    await opened(app.pool, A, B)
    await navigate(app.pool, A, "p:cards.off")
    await drain(app)
    m = await join(app.pool, "ttt")
    assert await drain(app) == {"m:" + m["id"], "p:12"}
    await navigate(app.pool, A, "p:cards")
    await drain(app)
    assert (
        "hand." + m["id"] in app.bot.edit_message_text.await_args.kwargs["reply_markup"].model_dump_json()
    )
    await navigate(app.pool, A, "p:hand." + m["id"])
    await drain(app)
    assert app.bot.send_photo.await_count == 2
    for i, action in enumerate(["a1", "b1", "a2", "b2", "a3"]):
        await act(app.pool, m, (A, B)[i % 2], action)
    assert await drain(app) == {"m:" + m["id"], "p:11", "p:12"}
    last = app.bot.edit_message_media.await_args.kwargs
    assert "3 в ряд" in last["media"].caption
    assert ("Твоя победа" if last["chat_id"] == A.id else "Победа соперника") in last["media"].caption
    await act(app.pool, m, A, "!again")
    await drain(app)
    assert app.bot.send_photo.await_count == 2
    await act(app.pool, m, B, "!again")
    await drain(app)
    assert app.bot.send_photo.await_count == 3 and app.bot.send_photo.await_args.kwargs["chat_id"] == 12
    await navigate(app.pool, A, "p:cards.on")
    await drain(app)
    other = await join(app.pool, "проба ttt", "other")
    await drain(app)
    assert app.bot.send_photo.await_count == 5
    await act(app.pool, other, A, "!next")
    await drain(app)
    assert app.bot.send_photo.await_count == 5


async def test_blocked_recipient_cannot_delay_board_or_other_participant(app):
    await opened(app.pool, A, B)

    def send(**kwargs):
        if kwargs["chat_id"] == 11:
            raise TelegramForbiddenError(method=SendPhoto(chat_id=11, photo="dummy"), message="blocked")
        return NS(message_id=22, photo=[])

    app.bot.send_photo.side_effect = send
    m = await join(app.pool)
    await drain(app)
    assert not await app.pool.fetchval("SELECT can_message FROM profiles WHERE uid=11")
    await act(app.pool, m, A, "1")
    assert await drain(app) == {"m:" + m["id"], "p:12"}
    assert "412" in (await act(app.pool, m, A, "!who"))[0]


@pytest.mark.parametrize("key", ["cipher", "fleet", "radio", "bluff", "twenty", "keys"])
def test_hidden_layers_never_change_the_other_recipients_photo_or_caption(key):
    from app.catalog import GAMES

    m = example(GAMES[key])
    for i, uid in enumerate(m["users"]):
        other = deepcopy(m)
        s = other["state"]
        if key == "radio":
            if i == 0:
                s["drift"] = []
            else:
                s["mines"] = []
        elif key == "keys":
            s["hints"][1 - i] = "Чужое"
            s["positions"][1 - i] = 999
        else:
            name = {"cipher": "codes", "fleet": "ships", "bluff": "dice", "twenty": "hands"}[key]
            s[name][1 - i] = None
        assert personal.screen(m, uid) == personal.screen(other, uid)


async def test_disabled_before_first_delivery_and_expired_match_clear_sensitive_panels(app):
    await opened(app.pool, A, B)
    m = await join(app.pool)
    await navigate(app.pool, A, "p:cards.off")
    await drain(app)
    assert app.bot.send_photo.await_count == 1
    assert app.bot.send_photo.await_args.kwargs["chat_id"] == B.id
    await app.pool.execute("UPDATE matches SET updated=now()-interval '73 hours' WHERE id=$1", m["id"])
    await db.cleanup(app.pool)
    assert await drain(app) == {"p:12"}
    closed = app.bot.send_rich_message.await_args.kwargs["rich_message"].html
    assert app.bot.delete_message.await_args.args[0] == B.id
    assert "недоступна" in closed and "563" not in closed
    assert app.bot.send_photo.await_count == 1


async def test_private_training_exposes_hint_only_in_the_open_training(app):
    await opened(app.pool, A)
    await navigate(app.pool, A, "p:train.cipher")
    assert await drain(app) == {"p:11"}
    m = await app.pool.fetchrow("SELECT * FROM matches")
    key = f"g:{m['id']}:0:!who"
    hint, alert = await navigate(app.pool, A, key)
    assert alert and "Твой код " + m["state"]["codes"][0] in hint
    await navigate(app.pool, A, "p:home")
    with pytest.raises(Invalid):
        await navigate(app.pool, A, key)
    assert not app.bot.send_photo.await_count


async def test_card_picker_distinguishes_turn_and_progress_without_fetching_answers(app):
    await opened(app.pool, A, B)
    first = await join(app.pool, "ttt", "first")
    second = await join(app.pool, "ttt", "second")
    simultaneous = await join(app.pool, "rps", "third")
    await act(app.pool, first, A, "a1")
    await act(app.pool, simultaneous, A, "0")
    for player in (A, B):
        games = await db.active_games(app.pool, player.id, 0, 7)
        assert len(games) == 3 and all("state" not in row for row in games)
        screen = personal.listing({"uid": player.id, "auto_cards": True, "page": "cards"}, games)
        labels = {
            b.callback_data.split(".")[-1]: b.text
            for row in screen.keyboard.inline_keyboard
            for b in row
            if "hand." in (b.callback_data or "")
        }
        assert labels[first["id"]].startswith("🟢") == (player == B)
        assert labels[second["id"]].startswith("🟢") == (player == A)
        assert labels[simultaneous["id"]].startswith("🟢") == (player == B)
        number = labels[first["id"]].split()[-1]
        line = next(line for line in screen.text.splitlines() if line.startswith(number + ". "))
        assert line.endswith("· 1")
        assert len(screen.keyboard.inline_keyboard) <= 4
        assert screen.keyboard.inline_keyboard[0][0].switch_inline_query_current_chat == "#партии "


async def test_multiple_fast_taps_defer_only_passive_updates_and_flush_on_final(app):
    import time

    await opened(app.pool, A, B)
    m = await join(app.pool, "ttt")
    await drain(app)
    await act(app.pool, m, A, "a3")
    await app.deliver(await db.claim(app.pool, inline_only=True))
    app.pressure_until = time.monotonic() + 10
    for uid in (11, 12):
        app.card_edits[uid] = time.monotonic()
    for _ in range(2):
        pending = await db.claim(app.pool)
        assert pending["auto_card"]
        await app.deliver(pending)
    assert await db.claim(app.pool) is None
    assert (
        await app.pool.fetchval("SELECT count(*) FROM delivery WHERE due > now() + interval '1 second'")
        == 2
    )
    await act(app.pool, m, B, "a2")
    await app.deliver(await db.claim(app.pool, inline_only=True))
    assert await db.claim(app.pool) is None
    await navigate(app.pool, A, "p:hand." + m["id"])
    manual = await db.claim(app.pool)
    assert not manual["auto_card"] and manual["target"] == "p:11"
    await app.deliver(manual)
    await act(app.pool, m, A, "b3")
    await act(app.pool, m, B, "b2")
    await act(app.pool, m, A, "c3")
    assert await drain(app) == {"m:" + m["id"], "p:11", "p:12"}
    sent = {
        c.kwargs["chat_id"]: c.kwargs["media"].caption
        for c in app.bot.edit_message_media.await_args_list
        if "chat_id" in c.kwargs
    }
    assert "Твоя победа" in sent[11] and "Победа соперника" in sent[12]
