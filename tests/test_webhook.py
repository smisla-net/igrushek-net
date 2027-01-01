"""Exercise authenticated HTTP ingress and PostgreSQL against real Telegram JSON."""

import asyncio
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app import db
from app.catalog import GAMES
from app.delivery.telegram import ALLOWED, Runtime
from app.delivery.webhook import CONNECTIONS, HEADER, PATH, Webhook
from app.play import service

BASE = "https://example.invalid"


def tap(i, *, event=None, action="a3", version=1, actor=None, room=None):
    uid = 10 + i * 2 if actor is None else actor
    inline = f"card-{i}"
    return {
        "update_id": event if event is not None else i,
        "callback_query": {
            "id": f"answer-{i}",
            "from": {"id": uid, "is_bot": False, "first_name": "Alex", "language_code": "ru"},
            "chat_instance": room or inline,
            "inline_message_id": inline,
            "data": f"g:{service.slot(inline)}:{version}:{action}",
        },
    }


async def seed(sql, count, game="ttt"):
    rows = []
    for i in range(count):
        uid = 10 + i * 2
        state = service.new_round(GAMES[game], uid) | {"_animals": ["bear", "fox"]}
        inline = f"card-{i}"
        rows.append((service.slot(inline), game, [uid, uid + 1], inline, state))
    await sql.executemany(
        """INSERT INTO matches(id,game,users,names,inline_id,room,state,version)
           VALUES($1,$2,$3,'{Alex,Alex}',$4,$4,$5,1)""",
        rows,
    )


@pytest.fixture
async def receiver(sql):
    runtime = Runtime(AsyncMock(), sql, BASE, webhook=True)
    hook = Webhook(runtime, BASE)
    server = web.Application()
    server.router.add_post(PATH, hook.receive)
    async with TestClient(TestServer(server)) as http:
        hook.ready = True
        yield hook, http, {HEADER: hook.secret}


async def test_webhook_rejects_unknown_requests_before_dispatch(receiver):
    hook, http, headers = receiver
    hook.runtime.event = AsyncMock()
    assert (await http.get(PATH)).status == 405
    for wrong in ({}, {HEADER: "unknown"}, [(HEADER, hook.secret), (HEADER, "extra")]):
        assert (await http.post(PATH, data=b"{", headers=wrong)).status == 401
    assert (await http.post(PATH, data=b"{}", headers=headers)).status == 415
    assert (await http.post(PATH, json={}, headers=headers)).status == 400
    assert (await http.post(PATH, json={"padding": "a" * (1 << 20)}, headers=headers)).status == 413
    hook.ready = False
    assert (await http.post(PATH, json=tap(0), headers=headers)).status == 503
    hook.runtime.event.assert_not_called()
    assert hook.active == 0


async def test_registration_keeps_pending_updates_and_refuses_foreign_url(receiver):
    hook, _, _ = receiver
    bot = hook.runtime.bot
    bot.get_webhook_info.return_value = NS(url=BASE + "/other")
    with pytest.raises(RuntimeError):
        await hook.register()
    bot.set_webhook.assert_not_called()
    bot.get_webhook_info.side_effect = [
        NS(url=""),
        NS(url=BASE + PATH, max_connections=CONNECTIONS, pending_update_count=3),
    ]
    await hook.register()
    assert hook.ready and time.monotonic() - hook.runtime.last_contact < 1
    bot.set_webhook.assert_awaited_once_with(
        url=BASE + PATH,
        secret_token=hook.secret,
        max_connections=100,
        allowed_updates=ALLOWED,
        drop_pending_updates=False,
        request_timeout=12,
    )
    bot.delete_webhook.assert_not_called()
    bot.get_updates.assert_not_called()


async def test_http_acks_only_committed_moves_and_ignores_replay(receiver, sql):
    hook, http, headers = receiver
    await seed(sql, 1)
    event = tap(0)
    async with sql.acquire() as conn, conn.transaction():
        await conn.fetch("SELECT id FROM matches FOR UPDATE")
        first = asyncio.ensure_future(http.post(PATH, json=event, headers=headers))
        async with asyncio.timeout(3):
            while not hook.active:
                await asyncio.sleep(0.005)
        assert not first.done()
    response = await first
    assert response.status == 200
    answer = await response.json()
    assert answer["method"] == "answerCallbackQuery" and answer["callback_query_id"] == "answer-0"
    assert await sql.fetchval("SELECT version FROM matches") == 2
    assert await sql.fetchval("SELECT frame FROM delivery") == "turn"
    replies = await asyncio.gather(*(http.post(PATH, json=event, headers=headers) for _ in range(4)))
    assert all(r.status == 200 for r in replies)
    assert await sql.fetchval("SELECT count(*) FROM receipts") == 1
    assert await sql.fetchval("SELECT seq FROM delivery") == 1
    hook.runtime.bot.answer_callback_query.assert_not_awaited()


async def test_batch_commit_locales_and_order(receiver, sql):
    hook, http, headers = receiver
    await seed(sql, 12)
    await sql.execute(
        "INSERT INTO bot_users(uid,name,telegram_lang,preference) VALUES (10,'Alex','ru','en')"
    )
    replies = await asyncio.gather(*(http.post(PATH, json=tap(i), headers=headers) for i in range(12)))
    answers = [await r.json() for r in replies]
    assert answers[0]["text"] != answers[1]["text"]
    assert all(a["callback_query_id"] == f"answer-{i}" for i, a in enumerate(answers))
    assert hook.runtime.intake.committed >= 2
    assert await sql.fetchval("SELECT count(*) FROM receipts") == 12
    assert await sql.fetchval("SELECT count(*) FROM matches WHERE version=2") == 12
    assert await sql.fetchval("SELECT count(*) FROM delivery WHERE frame='turn'") == 12


async def test_failed_batch_isolated_and_same_game_serialized(receiver, sql):
    _, http, headers = receiver
    await seed(sql, 6)
    await sql.execute(
        "INSERT INTO bot_users(uid,name,telegram_lang,blocked) VALUES (12,'Alex','ru',true)"
    )
    actions = [
        tap(0),
        tap(1),
        tap(2, actor=50),
        tap(3, room="wrong"),
        tap(4, version=0),
        tap(5),
        tap(5, event=7),
    ]
    replies = await asyncio.gather(*(http.post(PATH, json=item, headers=headers) for item in actions))
    assert all(r.status == 200 for r in replies)
    results = [await r.json() for r in replies]
    assert sum(bool(r["show_alert"]) for r in results) == 5
    assert await sql.fetchval("SELECT count(*) FROM matches WHERE version=2") == 2
    assert await sql.fetchval("SELECT count(*) FROM delivery") == 2
    assert await sql.fetchval("SELECT count(*) FROM matches WHERE version>2") == 0


async def test_failed_write_returns_retryable_status_without_receipt(receiver, sql, monkeypatch):
    hook, http, headers = receiver
    await seed(sql, 2)

    async def broken(*args, **kwargs):
        raise OSError("synthetic failure")

    with monkeypatch.context() as patch:
        patch.setattr(db, "persist", broken)
        replies = await asyncio.gather(*(http.post(PATH, json=tap(i), headers=headers) for i in range(2)))
        assert all(r.status == 503 for r in replies)
        assert not await sql.fetchval("SELECT count(*) FROM receipts")
        assert not await sql.fetchval("SELECT count(*) FROM delivery")
    assert (await http.post(PATH, json=tap(0), headers=headers)).status == 200
    assert await sql.fetchval("SELECT count(*) FROM receipts") == 1
    assert hook.active == 0


async def test_parallel_digit_requests_preserve_draft_order(receiver, sql):
    hook, http, headers = receiver
    await seed(sql, 1, "cipher")
    # Deliberately deliver the second request first.
    updates = [tap(0, event=i, action=str(i)) for i in [2, 1, 3]]
    results = await asyncio.gather(*(http.post(PATH, json=u, headers=headers) for u in updates))
    assert all(r.status == 200 for r in results)
    assert (await sql.fetchval("SELECT state FROM matches"))["guesses"][0] == ["123"]
    assert not hook._typing


async def test_hook_shared_http_server(sql):
    from aiohttp import ClientSession

    runtime = Runtime(AsyncMock(), sql, BASE, webhook=True)
    hook = Webhook(runtime, BASE)
    server = await runtime.photos.server(runtime.health, 0, hook=hook)
    try:
        url = f"http://127.0.0.1:{server.addresses[0][1]}"
        async with ClientSession(base_url=url) as client:
            assert (await client.get("/health")).status == 503
            assert (await client.post(PATH, data=b"payload")).status == 401
            headers = {HEADER: hook.secret}
            assert (await client.post(PATH, json=tap(0), headers=headers)).status == 503
            hook.ready = True
            headers["Content-Encoding"] = "gzip"
            assert (await client.post(PATH, json=tap(0), headers=headers)).status == 415
    finally:
        await server.cleanup()


async def test_batch_settlement_protects_later_turn_and_expired_lease(receiver, sql):
    _, http, headers = receiver
    await seed(sql, 3)
    for i in range(3):
        assert (await http.post(PATH, json=tap(i), headers=headers)).status == 200
    batch = await db.claim_turns(sql, 3)
    await sql.execute("UPDATE delivery SET seq=seq+1 WHERE target=$1", batch[1]["target"])
    await sql.execute("UPDATE delivery SET leased_until=now() WHERE target=$1", batch[2]["target"])
    assert await db.defer_photos(sql, batch, 0.1) == {batch[0]["target"]}
    assert await sql.fetchval("SELECT count(*) FROM delivery WHERE frame='turn'") == 2
    assert {row["target"] for row in await db.claim_turns(sql, 3)} == {b["target"] for b in batch[1:]}


async def test_inline_form_keeps_icons_disabled_buttons_and_html():
    import json

    from aiogram.client.default import DefaultBotProperties
    from aiogram.client.session.aiohttp import AiohttpSession
    from aiogram.methods import EditMessageCaption

    from app.delivery import emoji_delivery
    from app.play import ui

    keyboard = ui.markup(
        [
            [
                ui.btn("🔒", "g:abc:2:code", icon_custom_emoji_id="12345"),
                ui.btn("·", disabled=ui.DisabledButton()),
                ui.btn("玩", style="primary", switch_inline_query_current_chat=""),
            ]
        ]
    )
    method = EditMessageCaption(
        inline_message_id="test", caption="<b>🌊 &amp; 你好</b>", parse_mode="HTML", reply_markup=keyboard
    )
    bot = NS(default=DefaultBotProperties())

    def fields(session):
        form = session.build_form_data(bot, method)
        data = {meta["name"]: value for meta, _, value in form._fields}
        data["reply_markup"] = json.loads(data["reply_markup"])
        return data

    assert fields(emoji_delivery.GameSession()) == fields(AiohttpSession())
    assert method.reply_markup == keyboard


async def test_two_webhooks_can_commit_the_same_update_number(sql):
    from app.delivery.mirrors import Mirrors
    from app.delivery.webhook import WebhookMux

    await seed(sql, 4)
    await sql.execute("UPDATE matches SET bot_id=7 WHERE inline_id IN ('card-2','card-3')")
    runtimes = [Runtime(AsyncMock(), sql, BASE, webhook=True, source_id=i) for i in [0, 7]]
    routes = Mirrors(runtimes)
    hooks = [Webhook(rt, BASE) for rt in runtimes]
    for hook in hooks:
        hook.ready = True
    server = web.Application()
    server.router.add_post(PATH, WebhookMux(hooks).receive)
    async with TestClient(TestServer(server)) as http:
        for headers in ({}, {HEADER: "wrong"}, [(HEADER, h.secret) for h in hooks]):
            assert (await http.post(PATH, json=tap(0), headers=headers)).status == 401

        async def send(i):
            return await http.post(
                PATH, json=tap(i, event=42 + i % 2), headers={HEADER: hooks[i // 2].secret}
            )

        responses = await asyncio.gather(*(send(i) for i in range(4)))
        assert all(r.status == 200 for r in responses)
        assert (await send(2)).status == 200
        assert (
            await http.post(
                PATH,
                json=tap(2, event=99, actor=15, version=2, action="b3"),
                headers={HEADER: hooks[0].secret},
            )
        ).status == 200
    assert await sql.fetchval("SELECT count(*) FROM receipts WHERE id=42") == 2
    assert await sql.fetchval("SELECT count(*) FROM matches WHERE version=2") == 4
    for rt in runtimes:
        rt.screen = AsyncMock(return_value=False)
    cards = await db.claim_turns(sql, 8)
    assert len(cards) == 4
    for item in cards:
        await runtimes[0].deliver(item, interactive=True)
        assert (await routes.destination(sql, {"target": item["target"]})).source_id == item["bot_id"]
    for rt in runtimes:
        assert rt.screen.await_count == 2
        assert all(
            call.kwargs["snapshot"]["bot_id"] == rt.source_id for call in rt.screen.await_args_list
        )
