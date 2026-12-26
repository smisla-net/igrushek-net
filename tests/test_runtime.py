"""Telegram's JSON update format through PostgreSQL and back to aiogram requests."""

from types import SimpleNamespace as NS
from unittest.mock import Mock, create_autospec

import pytest
from aiogram import Bot
from aiogram.types import Update
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app import db, service, telegram
from app.media import Photos
from app.telegram import Runtime

USER = {"id": 10, "is_bot": False, "first_name": "Аня"}
FRIEND = {"id": 11, "is_bot": False, "first_name": "Боря"}
CARD = "inline-message-id"
CHAT = {"id": USER["id"], "type": "private"}
BASE = "https://example.invalid"


def update(uid, **parts):
    return Update.model_validate(dict(update_id=uid, **parts))


def message(uid, text, **parts):
    m = {"message_id": uid, "date": 1234567, "chat": CHAT, "from": USER, "text": text}
    return update(uid, message=m | parts)


def button(uid, data, user=USER):
    return update(
        uid,
        callback_query={
            "id": str(uid),
            "from": user,
            "chat_instance": "room",
            "inline_message_id": CARD,
            "data": data,
        },
    )


@pytest.fixture
def live(sql):
    bot = create_autospec(Bot, instance=True, spec_set=True)
    bot.send_photo.return_value = NS(message_id=178, photo=[])
    bot.edit_message_media.return_value = True
    runtime = Runtime(bot, sql, BASE)
    runtime.username = "SampleBot"
    return runtime


async def flush(runtime):
    item = await db.claim(runtime.pool)
    assert item
    await runtime.deliver(item)
    assert not await runtime.pool.fetchval("SELECT count(*) FROM delivery")


async def test_private_one_card_repeated_command_search_and_group(live):
    await live.act(message(10, "/start"))
    await flush(live)
    await live.act(message(10, "/start"))
    await live.act(message(11, "море"))
    await flush(live)
    await live.act(message(12, "море", chat={"id": -345, "type": "group"}))
    await live.act(message(13, "текст", via_bot={"id": 99, "is_bot": True, "first_name": "Бот"}))
    assert live.bot.delete_message.await_count == 2
    assert live.bot.send_photo.await_count == 1
    req = live.bot.edit_message_media.await_args.kwargs
    assert req["message_id"] == 178 and "Морской бой" in req["media"].caption
    assert req["reply_markup"].inline_keyboard[0][0].switch_inline_query == "fleet"
    assert not await db.claim(live.pool)


async def publish(live, query):
    await live.act(
        update(
            1,
            inline_query={"id": "q", "from": USER, "query": query, "offset": "", "chat_type": "private"},
        )
    )
    args = live.bot.answer_inline_query.await_args
    assert args.kwargs["is_personal"] and args.kwargs["cache_time"] == 25
    result = args.args[1][0]
    await live.act(
        update(
            2,
            chosen_inline_result={
                "from": USER,
                "query": query,
                "inline_message_id": CARD,
                "result_id": result.id,
            },
        )
    )
    await flush(live)
    assert live.bot.edit_message_media.await_args.kwargs["inline_message_id"] == CARD
    return result.id


async def test_two_users_never_started_the_bot(live):
    code = await publish(live, "ttt")
    await live.act(button(3, code, FRIEND))
    await flush(live)
    for i, (seat, pos) in enumerate(
        [(USER, "a1"), (FRIEND, "b1"), (USER, "a2"), (FRIEND, "b2"), (USER, "a3")], 4
    ):
        req = live.bot.edit_message_media.await_args.kwargs
        assert req["media"].media.startswith(BASE + "/media/")
        data = next(
            b.callback_data
            for r in req["reply_markup"].inline_keyboard
            for b in r
            if (b.callback_data or "").endswith(":" + pos)
        )
        await live.act(button(i, data, seat))
        await flush(live)
    assert "Победа · Аня" in live.bot.edit_message_media.await_args.kwargs["media"].caption
    assert not await live.pool.fetchval("SELECT count(*) FROM profiles")
    assert await live.pool.fetchval("SELECT sum(wins) FROM scores") == 1
    live.bot.send_photo.assert_not_awaited()
    live.bot.send_message.assert_not_awaited()
    live.bot.delete_message.assert_not_awaited()


async def test_inline_practice_only_author_can_play_and_no_score(live):
    code = await publish(live, "бот ttt")
    await live.act(button(3, code, FRIEND))
    assert not await db.claim(live.pool)
    await live.act(button(4, code))
    await flush(live)
    mid = service.slot(CARD)
    await live.act(button(5, f"g:{mid}:1:b2"))
    await flush(live)
    state = (await db.game_by_id(live.pool, mid))["state"]
    assert state["board"].count(1) == 1 and state["board"].count(0) == 1
    await live.act(button(6, f"g:{mid}:2:!give"))
    await live.act(button(7, f"g:{mid}:2:!give"))
    await live.act(button(8, f"g:{mid}:3:!again"))
    await flush(live)
    assert "result" not in (await db.game_by_id(live.pool, mid))["state"]
    assert not await live.pool.fetchval("SELECT count(*) FROM scores")


async def test_temporary_media_path_and_expiry():
    photos = Photos(BASE)
    app = web.Application()
    photos.routes(app)
    path = photos.put(b"image").removeprefix(BASE)
    async with TestClient(TestServer(app)) as http:
        r = await http.get(path)
        assert await r.read() == b"image" and r.content_type == "image/jpeg"
        assert r.headers["Cache-Control"] == "no-store"
        key = path.split("/")[-1].split(".")[0]
        photos._data[key] = (0, b"image")
        for missing in (path, "/media/", "/health", "/"):
            assert (await http.get(missing)).status == 404


async def test_anonymous_media_server_never_receives_fleet(live):
    code = await publish(live, "fleet")
    await live.act(button(3, code, FRIEND))
    await flush(live)
    cache = live.photos.size
    mid = service.slot(CARD)
    action = f"g:{mid}:1:?map"
    await live.act(button(4, action, dict(FRIEND, id=42)))
    live.bot.send_photo.assert_not_awaited()
    await live.act(button(5, action, FRIEND))
    req = live.bot.send_photo.await_args.kwargs
    assert req["chat_id"] is None
    assert req["ephemeral_message_parameters"].callback_query_id == "5"
    assert req["photo"].data.startswith(b"\xff\xd8")
    assert live.photos.size == cache
    assert not await db.claim(live.pool)


async def test_private_whole_word_edits_the_same_message(live):
    await live.act(message(1, "/start"))
    await flush(live)

    async def tap(uid, data):
        panel = {"message_id": 178, "date": 1234567, "chat": CHAT}
        cb = {"id": str(uid), "from": USER, "chat_instance": "bot", "message": panel, "data": data}
        await live.act(update(uid, callback_query=cb))
        await flush(live)

    await tap(2, "p:train.letters")
    m = await live.pool.fetchrow("SELECT * FROM matches")
    await tap(3, f"g:{m['id']}:0:~open")
    await live.act(message(4, "!"))
    await flush(live)
    assert "⚠" in live.bot.edit_message_media.await_args.kwargs["media"].caption
    await live.act(message(5, m["state"]["word"]))
    await flush(live)
    assert "Победа" in live.bot.edit_message_media.await_args.kwargs["media"].caption
    assert live.bot.send_photo.await_count == 1 and live.bot.delete_message.await_count == 3


async def test_slow_inline_edit_logs_only_timings(live, caplog, monkeypatch):

    ticks = iter([100.0, 100.1, 104.5])
    await publish(live, "ttt")
    match = await live.pool.fetchrow("SELECT id FROM matches")
    monkeypatch.setattr(telegram, "time", NS(monotonic=Mock(side_effect=ticks)))
    await live.screen("m:" + match["id"])
    assert "slow inline edit render=0.10s api=4.40s" in caplog.messages
    assert all(CARD not in line and match["id"] not in line for line in caplog.messages)
