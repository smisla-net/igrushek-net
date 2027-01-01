"""Release paths through the real controller and a throwaway database. No network calls."""

import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import Update

from app import db
from app import locales as loc
from app.catalog import ALL, search
from app.delivery.telegram import Runtime
from app.management import admin, audience, broadcast
from app.model import Invalid
from app.play import personal, service, ui


def user(uid, lang="ru"):
    return {"id": uid, "is_bot": False, "first_name": "Li & <A>", "language_code": lang}


def event(seq, uid, kind, value, lang="ru", mid=88):
    who = user(uid, lang)
    msg = {"from": who, "chat": {"type": "private", "id": uid}, "date": 1, "message_id": mid}
    part = {
        "message": msg | {"text": value},
        "inline_query": {"id": "q", "from": who, "query": value, "offset": ""},
        "callback_query": {
            "id": str(seq),
            "from": who,
            "message": msg,
            "data": value,
            "chat_instance": "inst",
        },
    }[kind]
    return Update.model_validate({"update_id": seq, kind: part})


@pytest.fixture
def app(sql, monkeypatch):
    monkeypatch.setenv("BOT_ADMIN_IDS", "100, 200,300")
    bot = AsyncMock()
    bot.send_rich_message.return_value = NS(message_id=88)
    bot.edit_message_text.return_value = True
    bot.send_photo.return_value = NS(message_id=88, photo=[])
    bot.edit_message_media.return_value = True
    rt = Runtime(bot, sql, "https://example.invalid")
    rt.username = "bot"
    return rt


async def panel(app, uid):
    await app.screen(f"p:{uid}")
    if await app.pool.fetchval("SELECT screen_rich FROM profiles WHERE uid=$1", uid):
        return app.bot.edit_message_text.await_args.kwargs["rich_message"].html
    return app.bot.edit_message_media.await_args.kwargs["media"].caption


async def test_auto_and_selected_language(app, sql):
    await app.act(event(1, 3, "message", "/settings", "zh-Hans"))
    await app.screen("p:3")
    assert "设置" in app.bot.send_rich_message.await_args.kwargs["rich_message"].html
    await app.act(event(2, 3, "callback_query", "p:lang.en", "zh"))
    assert "Settings" in await panel(app, 3)
    await app.act(event(3, 3, "callback_query", "p:news.on", "zh"))
    assert await sql.fetchval("SELECT news FROM profiles WHERE uid=3")
    await app.act(event(4, 3, "callback_query", "p:home", "zh"))
    assert "45 games" in await panel(app, 3)
    await app.act(event(5, 3, "callback_query", "news:stop", mid=388))
    assert not await sql.fetchval("SELECT news FROM profiles WHERE uid=3")
    await app.act(event(6, 3, "callback_query", "p:news.on"))
    assert not await sql.fetchval("SELECT news FROM profiles WHERE uid=3")
    await app.act(event(7, 3, "message", "/profile"))
    assert "My results" in await panel(app, 3)


@pytest.mark.parametrize("first,other", [("ru", "en"), ("en", "zh"), ("zh", "ru")])
async def test_layout_keeps_the_settings_language_until_a_new_command(app, sql, first, other):
    def label(lang, key):
        with loc.using(lang):
            return loc.msg("mini.settings." + key)

    await app.act(event(1, 3, "message", "/settings", first))
    await app.screen("p:3")
    await app.act(event(2, 3, "callback_query", "p:layout", other))
    assert label(first, "title") in await panel(app, 3)
    await app.act(event(3, 3, "callback_query", "p:layout.classic", other))
    saved = app.bot.answer_callback_query.await_args.kwargs["text"]
    assert label(first, "classic") in saved
    assert label(first, "classic") in await panel(app, 3)
    await app.act(event(4, 3, "callback_query", "p:settings", other))
    with loc.using(first):
        assert loc.msg("admin.settings") in await panel(app, 3)
    await app.act(event(5, 3, "message", "/settings", other))
    with loc.using(other):
        assert loc.msg("admin.settings") in await panel(app, 3)
    await app.act(event(6, 3, "callback_query", "p:lang." + first, other))
    await app.act(event(7, 3, "callback_query", "p:layout", other))
    assert label(first, "title") in await panel(app, 3)
    await app.act(event(8, 3, "callback_query", "p:settings", other))
    await app.act(event(9, 3, "callback_query", "p:lang.auto", other))
    with loc.using(other):
        assert loc.msg("admin.settings") in await panel(app, 3)
    assert await sql.fetchval("SELECT preference IS NULL FROM bot_users WHERE uid=3")
    assert await sql.fetchval("SELECT classic_boards FROM profiles WHERE uid=3")


def inline_callback(seq, uid, data, lang):
    cb = event(seq, uid, "callback_query", data, lang)
    query = cb.callback_query.model_copy(update={"message": None, "inline_message_id": "inline"})
    return cb.model_copy(update={"callback_query": query})


@pytest.mark.parametrize("classic,photo", [(False, True), (False, False), (True, False)])
async def test_personal_language_and_pinned_board(app, sql, classic, photo):
    if photo:
        app.uploader.prepare = AsyncMock(return_value="field_id")
    await app.act(event(1, 3, "inline_query", "fleet", "en-GB"))
    results = app.bot.answer_inline_query.await_args.args[1]
    assert "Join" in str(results[0].reply_markup)
    assert "&lt;A&gt;" in results[0].input_message_content.message_text
    assert await sql.fetchval("SELECT count(*) FROM profiles") == 0
    if classic:
        await sql.execute("INSERT INTO profiles(uid,name,classic_boards) VALUES(3,'A',true)")
    await app.act(inline_callback(2, 4, results[0].id, "zh"))
    room = await db.game_by_id(sql, service.slot("inline"))
    assert room["locale"] == "en"
    await app.screen("m:" + room["id"])
    if classic:
        assert "Next up" in app.bot.edit_message_media.await_args.kwargs["media"].caption
    elif photo:
        rich = app.bot.edit_message_text.await_args.kwargs["rich_message"]
        assert "Up next" in rich.html and rich.media[0].media.media == "field_id"
    else:
        fallback = app.bot.edit_message_text.await_args.kwargs
        assert fallback["rich_message"] is None and "Up next" in fallback["text"]
    await app.act(event(3, 4, "message", "/start match_" + room["id"], "zh"))
    await app.screen("p:4")
    assert "对手" in app.bot.send_photo.await_args.kwargs["caption"]
    assert app.bot.send_photo.await_args.kwargs["protect_content"]
    assert loc.language() == "ru"


@pytest.mark.parametrize("key", [g.key for g in ALL])
async def test_mini_cards_keep_each_players_language_across_clients(app, sql, key):
    from app.catalog import GAMES

    async def title(uid, expected, *, snapshot=None):
        await app.screen(f"p:{uid}", snapshot=snapshot)
        if snapshot:
            caption = app.bot.edit_message_media.await_args.kwargs["media"].caption
        else:
            caption = app.bot.send_photo.await_args.kwargs["caption"]
        with loc.using(expected):
            assert loc.title(GAMES[key]) in caption

    await sql.execute("INSERT INTO profiles(uid,name) VALUES(3,'A'),(4,'B')")
    await app.act(event(1, 3, "inline_query", key, "en"))
    offer = app.bot.answer_inline_query.await_args.args[1][0]
    assert offer.id.endswith(":" + key)
    await app.act(inline_callback(2, 4, offer.id, "zh-Hans"))
    mid = service.slot("inline")

    async def tap(seq, uid, action):
        match = await db.game_by_id(sql, mid)
        data = f"g:{mid}:{match['version']}:{action}"
        await app.act(inline_callback(seq, uid, data, "ru"))

    await title(3, "en")
    await title(4, "zh")
    # A different Telegram client reports Russian for both participants.
    await tap(3, 3, "!who")
    await tap(4, 4, "!who")
    assert await sql.fetchval("SELECT count(*) FROM bot_users WHERE telegram_lang='ru'") == 2
    await sql.execute("DELETE FROM delivery")
    m = await db.game_by_id(sql, mid)
    await db.notify(sql, m)
    snapshots = {r["target"]: r for r in await db.claim_media(sql, 5, cards=True)}
    for uid, expected in ((3, "en"), (4, "zh")):
        await title(uid, expected, snapshot=snapshots[f"p:{uid}"])
        with loc.using(expected):
            assert loc.title(GAMES[key]) in await panel(app, uid)

    await tap(5, 3, "!give")
    await tap(6, 3, "!give")
    result = (await db.game_by_id(sql, mid))["state"]["result"]
    assert result == (4 if GAMES[key].cooperative else 1)
    for uid, expected in ((3, "en"), (4, "zh")):
        with loc.using(expected):
            assert loc.title(GAMES[key]) in await panel(app, uid)

    # A rematch swaps seats. Only an explicit preference overrides the original language.
    await tap(7, 3, "!again")
    await tap(8, 4, "!again")
    assert (await db.game_by_id(sql, mid))["users"] == [4, 3]
    await title(3, "en")
    await title(4, "zh")
    await sql.execute("UPDATE bot_users SET preference='ru' WHERE uid=3")
    with loc.using("ru"):
        assert loc.title(GAMES[key]) in await panel(app, 3)
    with loc.using("zh"):
        assert loc.title(GAMES[key]) in await panel(app, 4)
    assert (await db.game_by_id(sql, mid))["locale"] == "en"


async def test_admin_access_and_actions(app, sql):
    assert all(audience.admin(x) for x in (100, 200, 300))
    assert not audience.admin(1)
    await app.act(event(1, 1, "message", "/admin"))
    await app.screen("p:1")
    assert "a:home" not in str(app.bot.send_rich_message.await_args.kwargs["reply_markup"])
    await app.act(event(2, 1, "callback_query", "a:home"))
    assert await sql.fetchval("SELECT page FROM profiles WHERE uid=1") == "home"
    await app.act(event(3, 100, "message", "/admin"))
    await app.screen("p:100")
    assert "Активны" in app.bot.send_photo.await_args.kwargs["caption"]
    await app.act(event(4, 100, "callback_query", "a:find", mid=77))
    assert await sql.fetchval("SELECT page FROM profiles WHERE uid=100") == "admin.home"
    await app.act(event(5, 100, "callback_query", "a:find"))
    await app.act(event(6, 100, "message", "1"))
    assert "&lt;A&gt;" in await panel(app, 100)
    await app.act(event(7, 100, "callback_query", "a:apply.1.1"))
    assert not await sql.fetchval("SELECT blocked FROM bot_users WHERE uid=1")
    await app.act(event(8, 100, "callback_query", "a:check.1.1"))
    await app.act(event(9, 100, "callback_query", "a:apply.1.1"))
    await app.act(event(10, 1, "inline_query", ""))
    assert app.bot.answer_inline_query.await_args.args[1] == []
    await app.act(event(11, 100, "callback_query", "a:check.0.1"))
    await app.act(event(12, 100, "callback_query", "a:apply.0.1"))
    assert not await sql.fetchval("SELECT blocked FROM bot_users WHERE uid=1")
    assert await sql.fetchval("SELECT count(*) FROM moderation") == 2
    bad = event(13, 100, "callback_query", "a:new").callback_query.model_copy(update={"message": None})
    with pytest.raises(Invalid):
        await admin.handle(sql, bad, "new")


async def members(sql):
    await sql.execute("""INSERT INTO bot_users(uid,name,telegram_lang) VALUES
    (1,'A','en'),(2,'B','zh'),(3,'C','en'),(4,'D','en'),(5,'E','en'),(6,'F','en');
    INSERT INTO profiles(uid,name,news,can_message) VALUES (1,'A',true,true),(2,'B',true,true),
      (3,'C',false,true),(4,'D',true,false),(5,'E',true,true);
    UPDATE bot_users SET blocked=true WHERE uid=5""")


async def test_preview_confirm_dedupe_and_cancel(sql, app):
    await members(sql)
    await app.act(event(1, 100, "message", "/admin"))
    await app.screen("p:100")
    await app.act(event(2, 100, "callback_query", "a:new"))
    await app.act(event(3, 100, "callback_query", "a:write.en"))
    await app.act(event(4, 100, "message", "<b>hey</b>"))
    text = await panel(app, 100)
    assert "English · 1" in text and "&lt;b&gt;" in text
    code = await sql.fetchval("SELECT id FROM campaigns")
    assert await broadcast.deliver(sql, app.bot) is None
    with pytest.raises(Invalid):
        await broadcast.confirm(sql, 200, code, 0)
    await app.act(event(5, 100, "callback_query", f"a:send.{code}.60"))
    await app.act(event(6, 100, "callback_query", f"a:send.{code}.0"))
    assert "В очереди" in await panel(app, 100)
    assert await broadcast.deliver(sql, app.bot) is None
    await app.act(event(7, 100, "callback_query", "a:stop." + code))
    assert "Остановлена" in await panel(app, 100)
    assert await sql.fetchval("SELECT status FROM campaign_queue") == "skipped"
    app.bot.send_message.assert_not_awaited()


async def test_consent_and_parallel_workers(sql, app):
    await members(sql)
    code = await broadcast.preview(sql, 100, "all", "Demo")
    await broadcast.confirm(sql, 100, code, 0)
    await sql.execute("UPDATE profiles SET news=false WHERE uid=1")
    await asyncio.gather(*(broadcast.deliver(sql, app.bot) for _ in range(4)))
    await broadcast.settle(sql)
    app.bot.send_message.assert_awaited_once()
    assert app.bot.send_message.await_args.args == (2, "Demo")
    assert "退订" in str(app.bot.send_message.await_args.kwargs["reply_markup"])
    assert await sql.fetchval("SELECT status FROM campaigns") == "done"
    assert await sql.fetchval("SELECT status FROM campaign_queue WHERE uid=1") == "skipped"


@pytest.mark.parametrize(
    "exc,status",
    [
        (TelegramRetryAfter(SendMessage(chat_id=1, text="x"), "slow", 2), "ready"),
        (TelegramForbiddenError(SendMessage(chat_id=1, text="x"), "blocked"), "failed"),
        (TimeoutError(), "unknown"),
    ],
)
async def test_uncertain_send_is_not_replayed(sql, app, exc, status):
    await members(sql)
    code = await broadcast.preview(sql, 100, "en", "Demo")
    await broadcast.confirm(sql, 100, code, 0)
    app.bot.send_message.side_effect = exc
    await broadcast.deliver(sql, app.bot)
    assert await broadcast.deliver(sql, app.bot) is None
    assert await sql.fetchval("SELECT status FROM campaign_queue") == status
    if status == "failed":
        assert not await sql.fetchval("SELECT news FROM profiles WHERE uid=1")


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_whole_catalog_and_cards(lang):
    with loc.using(lang):
        assert len(loc.games()) == len(ALL) == 45
        for g in ALL:
            assert g in search(loc.title(g))
            assert loc.rules(g) and loc.summary(g) and loc.example(g.key)
            state = service.new_round(g, 10)
            m = {
                "id": "abcdefghijkl",
                "version": 1,
                "game": g.key,
                "state": state,
                "names": ["Blue", "Blue"],
                "users": [10, 11],
                "inline_id": "card",
                "replay": None,
            }
            board = ui.match_screen(m, "Test")
            cards = [personal.screen(m, uid) for uid in (10, 11)]
            for p in (board, *cards):
                assert p.image.startswith(b"\xff\xd8")
                assert len(p.text.encode("utf-16-le")) <= 2048
                assert all(
                    len((b.callback_data or "").encode()) <= 64
                    for row in p.keyboard.inline_keyboard
                    for b in row
                )
            assert "автор" not in board.text
            assert [(a) for row in g.view(state).rows for _, a in row] == [
                a for row in ui.board_view(g, state, personal.Players.of(m)).rows for _, a in row
            ]


async def test_private_mirror_switch_keeps_profile_and_forgets_foreign_message_ids(app, sql):
    from app.delivery.mirrors import Mirrors, recipient

    second = Runtime(AsyncMock(), sql, "https://example.invalid", source_id=7)
    second.username = "other_bot"
    routes = Mirrors([app, second])
    assert app.primary_username == second.username
    assert (
        app.file_ids is not second.file_ids and app.uploader.session_path != second.uploader.session_path
    )
    assert app.order is second.order and app.turns is second.turns
    await app.act(event(1, 3, "message", "/start"))
    await app.screen("p:3")
    await sql.execute("UPDATE profiles SET fav='{chess}',news=true WHERE uid=3")
    await second.act(event(1, 3, "message", "/settings"))
    p = await sql.fetchrow("SELECT * FROM profiles WHERE uid=3")
    assert p["bot_id"] == 7 and p["screen"] is None and p["page"] == "settings"
    assert p["fav"] == ["chess"] and p["news"]
    assert recipient(routes, p["bot_id"]) is second.bot
    assert recipient(routes, 6) is None
    second.bot.send_rich_message.return_value = NS(message_id=88)
    item = await db.claim(sql)
    await app.deliver(item)
    second.bot.send_rich_message.assert_awaited_once()
    second.bot.edit_message_text.assert_not_awaited()
    await app.act(event(2, 3, "callback_query", "p:lang.zh"))
    assert not await sql.fetchval("SELECT preference FROM bot_users WHERE uid=3")
    assert await sql.fetchval("SELECT bot_id FROM profiles WHERE uid=3") == 0
    assert await sql.fetchval("SELECT count(*) FROM profiles") == 1


async def test_new_mirror_owns_invitation_and_shared_board(sql):
    owner = NS(id=3, first_name="Blue")
    with db.source_bot.set(7):
        result = (await service.inline(sql, NS(from_user=owner, query="ttt"), {}))[0]
    with pytest.raises(Invalid):
        await service.invite(sql, "demo", result.id, owner)
    with db.source_bot.set(7):
        async with sql.acquire() as conn, conn.transaction():
            await service.invite(conn, "demo", result.id, owner)
    assert await sql.fetchval("SELECT bot_id FROM matches WHERE inline_id='demo'") == 7
    assert db.source_bot.get() == 0


async def test_migration_preserves_existing_receipts(sql):
    async with sql.acquire() as conn:
        await conn.execute("""DROP TABLE receipts;
        CREATE TABLE receipts (id bigint PRIMARY KEY, ts timestamptz NOT NULL DEFAULT now());
        INSERT INTO receipts(id) VALUES(2)""")
        await db.setup(conn)
        await db.setup(conn)
        await conn.execute("INSERT INTO receipts(id,bot_id) VALUES(2,7),(2,0) ON CONFLICT DO NOTHING")
        assert await conn.fetchval("SELECT count(*) FROM receipts WHERE id=2") == 2


def test_mirror_config_deduplicates_by_bot_identity(tmp_path, monkeypatch):
    from app.delivery.mirrors import credentials

    path = tmp_path / "bots"
    monkeypatch.setenv("BOT_TOKEN", "1:original")
    monkeypatch.setenv("BOT_TOKENS_FILE", str(path))
    path.write_text("2:second\n\n3:third\n")
    path.chmod(0o600)
    assert credentials() == ["1:original", "2:second", "3:third"]
    path.write_text("1:replacement")
    with pytest.raises(ValueError, match="Duplicate"):
        credentials()


async def test_quick_match_across_bots_keeps_each_private_board(sql, app):
    from app.delivery.mirrors import Mirrors

    second = Runtime(AsyncMock(), sql, "https://example.invalid", source_id=7)
    second.username = "other_bot"
    second.bot.send_photo.return_value = NS(message_id=88, photo=[])
    second.bot.edit_message_media.return_value = True
    second.bot.send_rich_message.return_value = NS(message_id=88)
    Mirrors([app, second])
    clients = {1: app, 2: second}
    for uid, rt in clients.items():
        await rt.act(event(1, uid, "message", "/quick"))
        await rt.screen(f"p:{uid}")
        await rt.act(event(2, uid, "callback_query", "c:find.ttt" if uid == 1 else "c:find.any"))
    m = await sql.fetchrow("SELECT id, users, direct FROM matches WHERE room='quick'")
    assert m and m["users"] == [1, 2] and m["direct"]
    assert await sql.fetchval("SELECT count(*) FROM matchmaking") == 0

    async def deliver_both():
        for rt in clients.values():
            rt.bot.reset_mock()
        for _ in range(2):
            job = await db.claim(sql)
            assert job["target"] in ("p:1", "p:2")
            await app.deliver(job)
        for uid, rt in clients.items():
            writes = [
                c
                for c in rt.bot.mock_calls
                if c[0] in ("send_photo", "edit_message_media", "send_rich_message", "edit_message_text")
            ]
            assert len(writes) == 1 and writes[0].kwargs["chat_id"] == uid
        assert not await sql.fetchval("SELECT count(*) FROM delivery")

    await deliver_both()
    for seq, action in enumerate(("a1", "b1", "a2", "b2", "a3")):
        uid = seq % 2 + 1
        game = await db.game_by_id(sql, m["id"])
        await clients[uid].act(
            event(3 + seq // 2, uid, "callback_query", f"g:{m['id']}:{game['version']}:{action}")
        )
        await deliver_both()
    assert (await db.game_by_id(sql, m["id"]))["state"]["result"] == 0
    assert await sql.fetchval("SELECT count(*) FROM scores WHERE game='ttt' AND played=1") == 2
