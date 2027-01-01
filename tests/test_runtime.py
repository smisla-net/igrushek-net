"""Telegram's JSON update format through PostgreSQL and back to aiogram requests."""

import re
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, create_autospec

import pytest
from aiogram import Bot
from aiogram.types import Update
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app import db, locales
from app.delivery import inline_board
from app.delivery.media import Photos
from app.delivery.telegram import Runtime
from app.play import service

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


@pytest.mark.parametrize(
    ("locale", "text"),
    [
        (None, "Секунду, слишком быстро."),
        ("en-US", "Slow down for a moment."),
        ("zh-CN", "请稍等。"),
    ],
)
async def test_rate_limited_tap_uses_telegram_locale_without_profile_lookup(locale, text):
    runtime = Runtime(Mock(), None, BASE, webhook=True)
    runtime.gate.accepts = Mock(return_value=False)
    tap = button(7, "g:match:1:move", USER | {"language_code": locale})
    reply = await runtime.event(tap, webhook=True)
    assert reply == {
        "method": "answerCallbackQuery",
        "callback_query_id": "7",
        "text": text,
        "show_alert": False,
    }


@pytest.fixture
def live(sql):
    bot = create_autospec(Bot, instance=True, spec_set=True)
    bot.send_rich_message.return_value = NS(message_id=178)
    bot.edit_message_text.return_value = True
    bot.send_photo.return_value = NS(message_id=179, photo=[])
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
    assert live.bot.send_rich_message.await_count == 1
    req = live.bot.edit_message_text.await_args.kwargs
    assert req["message_id"] == 178 and "Морской бой" in req["rich_message"].html
    assert req["reply_markup"].inline_keyboard[0][0].switch_inline_query == "fleet"
    assert not await db.claim(live.pool)


async def choose_classic(live):
    await live.pool.execute(
        "INSERT INTO profiles(uid,name,classic_boards,auto_cards) VALUES($1,$2,true,false)",
        USER["id"],
        USER["first_name"],
    )


async def publish(live, query, *, mini=False):
    await live.act(
        update(
            1,
            inline_query={"id": "q", "from": USER, "query": query, "offset": "", "chat_type": "private"},
        )
    )
    args = live.bot.answer_inline_query.await_args
    assert args.kwargs["is_personal"] and args.kwargs["cache_time"] == 600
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
    if mini:
        assert not await db.claim(live.pool)
    else:
        await flush(live)
        assert live.bot.edit_message_media.await_args.kwargs["inline_message_id"] == CARD
    return result.id


async def test_uncertain_inline_edit_repairs_latest_board_after_more_moves(live):
    await choose_classic(live)
    code = await publish(live, "ttt")
    await live.act(button(3, code, FRIEND))
    bot = live.bot
    bot.edit_message_media.side_effect = TimeoutError()
    await live.deliver(await db.claim(live.pool))
    bot.edit_message_media.side_effect = None
    await live.pool.execute("UPDATE delivery SET due=now()")
    retry = await db.claim(live.pool)
    assert retry["pending_repair"]
    await live.deliver(retry)
    assert not await db.claim(live.pool)

    # A fresh move must preempt the timer without dropping the repair.
    def action(suffix):
        return next(
            b.callback_data
            for row in bot.edit_message_media.await_args.kwargs["reply_markup"].inline_keyboard
            for b in row
            if (b.callback_data or "").endswith(":" + suffix)
        )

    await live.act(button(4, action("a1")))
    item = await db.claim(live.pool)
    assert item["pending_repair"]
    await live.deliver(item)
    latest = bot.edit_message_media.await_args.kwargs
    assert not await db.claim(live.pool)
    await live.pool.execute("UPDATE delivery SET due=now(),repair_at=now()")
    repair = await db.claim(live.pool)
    assert not repair["pending_repair"]
    await live.deliver(repair)
    resent = bot.edit_message_media.await_args.kwargs
    assert resent["media"].caption == latest["media"].caption
    assert resent["reply_markup"] == latest["reply_markup"]
    assert resent["media"].media != latest["media"].media
    assert not await live.pool.fetchval("SELECT count(*) FROM delivery")
    # Refresh must also repair an image when the text and cached digest match.
    await live.act(button(5, action("!sync")))
    await flush(live)
    assert bot.edit_message_media.await_args.kwargs["media"].media != resent["media"].media


@pytest.mark.parametrize(("query", "winner"), [("ttt", "Аня"), ("misere", "Боря")])
@pytest.mark.parametrize("classic", [False, True])
async def test_inline_duel_without_a_private_chat(live, query, winner, classic):
    if classic:
        await choose_classic(live)
    else:
        live.uploader.prepare = AsyncMock(return_value="card")
    code = await publish(live, query, mini=not classic)
    await live.act(button(3, code, FRIEND))
    await flush(live)
    for i, (seat, pos) in enumerate(
        [(USER, "a1"), (FRIEND, "b1"), (USER, "a2"), (FRIEND, "b2"), (USER, "a3")], 4
    ):
        if not classic:
            req = live.bot.edit_message_text.await_args.kwargs
            assert req["inline_message_id"] == CARD
            actions = re.findall(r' data="([^"]+)"', req["rich_message"].html)
        else:
            req = live.bot.edit_message_media.await_args.kwargs
            assert req["media"].media.startswith(BASE + "/media/")
            actions = [b.callback_data for r in req["reply_markup"].inline_keyboard for b in r]
        data = next(a for a in actions if a and a.endswith(":" + pos))
        await live.act(button(i, data, seat))
        await flush(live)
    if not classic:
        live.bot.edit_message_media.assert_not_awaited()
        outcome = live.bot.edit_message_text.await_args.kwargs["rich_message"].html
    else:
        outcome = live.bot.edit_message_media.await_args.kwargs["media"].caption
    assert "Победа · " in outcome and " " + winner in outcome
    assert await live.pool.fetchval("SELECT count(*) FROM profiles") == int(classic)
    assert await live.pool.fetchval("SELECT sum(wins) FROM scores") == 1
    live.bot.send_photo.assert_not_awaited()
    live.bot.send_message.assert_not_awaited()
    live.bot.delete_message.assert_not_awaited()


@pytest.mark.parametrize("classic", [False, True])
async def test_inline_practice_only_author_can_play_and_no_score(live, classic):
    if classic:
        await choose_classic(live)
    else:
        live.uploader.prepare = AsyncMock(return_value="card")
    code = await publish(live, "бот ttt", mini=not classic)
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
    replay = (await db.game_by_id(live.pool, mid))["state"]
    assert "result" not in replay
    assert replay.get("_mini") == (None if classic else "rich")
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


@pytest.mark.parametrize("classic", [False, True])
async def test_anonymous_media_server_never_receives_fleet(live, classic):
    if classic:
        await choose_classic(live)
    code = await publish(live, "fleet", mini=not classic)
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
    hint = live.bot.answer_callback_query.await_args.kwargs
    assert not hint["show_alert"] and locales.msg("mini_tactics.fleet") in hint["text"]
    assert req["photo"].data.startswith(b"\xff\xd8")
    assert live.photos.size == cache
    assert not await db.claim(live.pool)


@pytest.mark.parametrize("classic", [False, True])
async def test_private_whole_word_edits_the_same_message(live, classic):
    if classic:
        await choose_classic(live)
    await live.act(message(1, "/start"))
    await flush(live)

    async def tap(uid, data):
        panel = {"message_id": 178 if uid == 2 or not classic else 179, "date": 1234567, "chat": CHAT}
        cb = {"id": str(uid), "from": USER, "chat_instance": "bot", "message": panel, "data": data}
        await live.act(update(uid, callback_query=cb))
        await flush(live)

    await tap(2, "p:train.letters")
    m = await live.pool.fetchrow("SELECT * FROM matches")
    assert m["state"].get("_mini") == (None if classic else "rich")
    await tap(3, f"g:{m['id']}:0:" + ("~open" if classic else "d.open"))

    def body():
        if classic:
            return live.bot.edit_message_media.await_args.kwargs["media"].caption
        return live.bot.edit_message_text.await_args.kwargs["rich_message"].html

    await live.act(message(4, "!"))
    await flush(live)
    assert "⚠" in body()
    assert (await db.game_by_id(live.pool, m["id"]))["state"]["_input_error"]
    await live.act(message(5, m["state"]["word"]))
    await flush(live)
    assert "Победа" in body()
    assert live.bot.send_photo.await_count == int(classic)
    assert live.bot.delete_message.await_count == 3 + int(classic)
    edit = live.bot.edit_message_media if classic else live.bot.edit_message_text
    assert edit.await_args.kwargs["message_id"] == (179 if classic else 178)


async def test_settings_preview_through_private_telegram_panel(live):
    """Use only the button data the bot actually emitted across rich/photo swaps."""
    await live.act(message(1, "/settings"))
    await flush(live)

    def controls(method):
        return [
            b.callback_data
            for row in method.await_args.kwargs["reply_markup"].inline_keyboard
            for b in row
            if b.callback_data
        ]

    async def press(event_id, method, suffix):
        screen_id = await live.pool.fetchval("SELECT screen FROM profiles WHERE uid=$1", USER["id"])
        panel = {"message_id": screen_id, "date": 1234567, "chat": CHAT}
        data = next(key for key in controls(method) if key.endswith(suffix))
        cb = {"id": str(event_id), "from": USER, "chat_instance": "bot", "message": panel, "data": data}
        await live.act(update(event_id, callback_query=cb))
        await flush(live)

    bot = live.bot
    await press(2, bot.send_rich_message, "p:layout")
    await press(3, bot.edit_message_text, "p:look.chess")
    await press(4, bot.edit_message_text, "p:demo.chess")
    await press(5, bot.send_photo, ":se2")
    await press(6, bot.edit_message_media, ":me2e4")
    await press(7, bot.edit_message_media, ":!switch")
    assert "Ход чёрных" in bot.send_rich_message.await_args.kwargs["rich_message"].html
    await press(8, bot.send_rich_message, ":!keys")
    await press(9, bot.edit_message_text, ":se7")
    assert any(data.endswith("me7e5") for data in controls(bot.edit_message_text))
    await press(10, bot.edit_message_text, ":!use")
    assert await live.pool.fetchval("SELECT layout_games FROM profiles") == {"chess": "mini"}
    assert not await live.pool.fetchval("SELECT count(*) FROM matches")
    assert not await live.pool.fetchval("SELECT count(*) FROM scores")
    assert not live.photos.size


async def test_slow_inline_edit_logs_only_timings(live, caplog, monkeypatch):

    ticks = iter([100.0, 100.1, 104.5])
    await choose_classic(live)
    await publish(live, "ttt")
    match = await live.pool.fetchrow("SELECT id FROM matches")
    # A replay with an unchanged JPEG edits only the caption.
    await live.screen("m:" + match["id"])
    assert live.bot.edit_message_media.await_count == live.monitor.hist["photo"].total() == 1
    monkeypatch.setattr(inline_board, "time", NS(monotonic=Mock(side_effect=ticks)))
    await live.screen("m:" + match["id"], force_media=True)
    assert live.bot.edit_message_media.await_count == live.monitor.hist["photo"].total() == 2
    assert "slow inline edit render=0.10s api=4.40s" in caplog.messages
    assert all(CARD not in line and match["id"] not in line for line in caplog.messages)


async def test_controls_do_not_wait_for_media_or_block_the_next_move(live, monkeypatch):
    import asyncio

    # Hang the first board download. A move using its early buttons must
    # immediately reach the other player and survive completion of the old JPEG.
    monkeypatch.setattr(inline_board, "RECHECK_DELAY", 20)
    await choose_classic(live)
    code = await publish(live, "ttt")
    await live.act(button(3, code, FRIEND))
    item = await db.claim(live.pool, inline_only=True)
    pending, release, moved = asyncio.Event(), asyncio.Event(), asyncio.Event()
    captions = []

    async def media(**kwargs):
        assert captions and kwargs["reply_markup"] == captions[0]
        pending.set()
        await release.wait()

    async def caption(**kwargs):
        captions.append(kwargs["reply_markup"])
        if len(captions) > 1:
            moved.set()

    live.bot.edit_message_caption.side_effect = caption
    live.bot.edit_message_media.side_effect = media
    task = asyncio.create_task(live.deliver(item))
    try:
        await asyncio.wait_for(pending.wait(), 2)
        action = captions[0].inline_keyboard[0][0].callback_data
        await live.act(button(4, action))
        assert not live.bot.answer_callback_query.await_args.kwargs["show_alert"], (
            action,
            live.bot.answer_callback_query.await_args.kwargs["text"],
        )
        assert CARD in live.changed and not task.done()
        await asyncio.wait_for(moved.wait(), 2)
        assert captions[1] != captions[0]
        assert await db.claim(live.pool) is None
    finally:
        release.set()
        await asyncio.wait_for(task, 2)
    assert captions[-1] == captions[1] and not live.changed
    live.bot.edit_message_media.side_effect = None
    await flush(live)
    assert live.bot.edit_message_media.await_args.kwargs["reply_markup"] == captions[1]


async def test_poll_acknowledges_commits_while_telegram_answers_are_pending(live):
    import asyncio

    queued, received = asyncio.Event(), asyncio.Event()
    offsets = []

    async def updates(**kw):
        offsets.append(kw["offset"])
        if len(offsets) == 1:
            return [button(90, "ex:ttt")]
        received.set()
        await asyncio.Future()

    async def slow(*args, **kwargs):
        queued.set()
        await asyncio.Future()

    live.bot.get_updates.side_effect = updates
    live.bot.answer_callback_query.side_effect = slow
    task = asyncio.create_task(live.poll())
    try:
        await asyncio.wait_for(asyncio.gather(queued.wait(), received.wait()), 2)
        assert offsets == [None, 91]
        assert await live.pool.fetchval("SELECT count(*) FROM receipts WHERE id=90") == 1
        assert len(live.replies) == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert live.replies is None


async def test_reserved_worker_does_not_pick_private_uploads(sql):
    await db.enqueue(sql, "p:10")
    assert await db.claim(sql, inline_only=True) is None
    await db.enqueue(sql, "m:board")
    assert (await db.claim(sql, inline_only=True))["target"] == "m:board"
    assert (await db.claim(sql))["target"] == "p:10"
