"""Discovery, privacy and bounded feedback when a Telegram download stalls."""

import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from app import db
from app.catalog import GAMES, search
from app.delivery import inline_board
from app.delivery.media import Photos
from app.delivery.telegram import Runtime
from app.locales import EXAMPLES
from app.play import service, ui

BASE = "https://example.invalid"


async def test_examples_before_join_and_during_play(monkeypatch):
    assert EXAMPLES.keys() == GAMES.keys()
    monkeypatch.setattr(ui.picture, "board", lambda *a, **kw: b"test")
    member = NS(id=1)
    for game in GAMES.values():
        controls = ui.invite_buttons(game, "j:abcdefghijkl:" + game.key, False)
        data = next(b.callback_data for b in controls.inline_keyboard[0] if b.text == "Пример хода")
        text, alert = await service.callback(None, NS(from_user=member, data=data))
        assert alert and text.endswith(EXAMPLES[game.key])
        assert len(text.encode("utf-16-le")) <= 390
        m = {
            "game": game.key,
            "id": "abcdefghijkl",
            "inline_id": "sample",
            "version": 1,
            "names": ["Alex", "Alex"],
            "users": [1, 2],
            "state": game.new(),
            "replay": None,
        }
        page = ui.match_screen(m, "SampleBot")
        assert any(b.callback_data == data for row in page.keyboard.inline_keyboard for b in row)
        assert sum(map(len, page.keyboard.inline_keyboard)) <= 100
        assert "①" not in page.text and "②" not in page.text
        assert "Сейчас ходит" in page.text or "Оба выбирают тайно" in page.text


def test_aliases_icons_and_categories():
    for title, key in [
        ("Горячий след", "trail"),
        ("Чужой маршрут", "courier"),
        ("Перетягивание", "tug"),
        ("один такой", "unique"),
        ("исчезающие знаки", "echo"),
        ("поддельный факт", "fake"),
        ("верю не верю", "bluff"),
        ("гомоку 8x8", "gomoku"),
        ("Крестики 4х4", "tttfour"),
        ("вместе лодка", "radio"),
        ("Дуэли   море", "fleet"),
        ("радисты", "radio"),
    ]:
        assert search(title)[0].key == key
    assert len(search("")) == 45
    assert {g.key for g in search("вместе")} == {g.key for g in GAMES.values() if g.cooperative}
    assert len({g.icon for g in GAMES.values()}) == len(GAMES)
    for g in GAMES.values():
        assert search(g.icon)[0] == g
        assert search(g.title)[0] == g


async def test_public_covers_survive_restart_and_avoid_game_storage():
    runtime = Runtime(None, None, BASE)
    runtime.warm()
    assert len(set(runtime.icons.values())) == len(GAMES) + 4
    assert runtime.photos.size == 0
    offers = ui.offers(search(""), "Алекс", "abcdefghijkl", runtime.icons)
    assert all(r.thumbnail_url and r.thumbnail_width == r.thumbnail_height == 256 for r in offers)
    page = runtime.icons["radio"].removeprefix(BASE)
    fresh = Photos(BASE)
    app = web.Application()
    fresh.routes(app)
    image = ui.picture.thumb("radio")
    assert fresh.cover(image) == BASE + page
    assert fresh.cover(image + b"new") != BASE + page
    async with TestClient(TestServer(app)) as client:
        res = await client.get(page)
        assert await res.read() == image and "immutable" in res.headers["Cache-Control"]
        cached = await client.get(page, headers={"If-None-Match": res.headers["ETag"]})
        assert cached.status == 304
        ephemeral = await client.get(fresh.put(image).removeprefix(BASE))
        assert ephemeral.headers["Cache-Control"] == "no-store"


async def test_lagging_download_exposes_current_actions_then_catches_up(monkeypatch):
    bot = AsyncMock()
    app = Runtime(bot, None, BASE)
    m = {"id": "room", "version": 1, "state": {}, "inline_id": "inline"}
    current = dict(m)
    monkeypatch.setattr(inline_board, "PREVIEW_DELAY", 0.01)
    monkeypatch.setattr(inline_board, "RECHECK_DELAY", 0.01)
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=current))

    def render(m, username=None, *, controls_only=False, compact=False):
        return ui.Screen(
            bytes([m["version"]]), f"rev {m['version']}", ui.markup([[ui.btn("ход", str(m["version"]))]])
        )

    monkeypatch.setattr(ui, "match_screen", render)
    gate = asyncio.Event()
    seen = []

    async def delay(**kwargs):
        await asyncio.wait_for(gate.wait(), 1)
        return True

    async def caption(**kwargs):
        seen.append(kwargs["caption"])
        assert kwargs["reply_markup"].inline_keyboard[0][0].callback_data == str(current["version"])
        if current["version"] == 1:
            current["version"] = 2
        else:
            gate.set()

    bot.edit_message_media.side_effect = delay
    bot.edit_message_caption.side_effect = caption
    await app.inline_screen(m, render(m))
    assert len(seen) == 3 and "⏳" in seen[0] and seen[-1] == "rev 2"
    assert seen[0].startswith("rev 1") and seen[1].startswith("rev 2")
    # The pending newer outbox item must still refresh the actual photo.
    await app.inline_screen(current, render(current))
    assert bot.edit_message_media.await_count == 2
    await app.inline_screen(current, render(current))
    assert bot.edit_message_media.await_count == 2 and len(seen) == 4


async def test_fast_edit_needs_no_extra_call():
    bot = AsyncMock()
    app = Runtime(bot, None, BASE)
    await app.inline_screen({"inline_id": "a"}, ui.Screen(b"1", "first", None))
    bot.edit_message_media.assert_awaited_once()
    bot.edit_message_caption.assert_not_awaited()


async def test_inline_answer_and_unmatched_search_never_cached(monkeypatch):
    bot = AsyncMock()
    app = Runtime(bot, None, BASE)
    monkeypatch.setattr(
        service, "inline", AsyncMock(side_effect=[[NS(id="t:example:1")], [NS(id="tip")]])
    )
    for q in ("ход abc", "unknown"):
        await app.act(
            NS(
                callback_query=None,
                message=None,
                chosen_inline_result=None,
                inline_query=NS(from_user=NS(id=1, is_bot=False), query=q, id="q"),
            )
        )
        assert bot.answer_inline_query.await_args.kwargs["cache_time"] == 0


async def test_early_fetch_rejection_does_not_leave_old_controls(monkeypatch):
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageMedia

    app = Runtime(AsyncMock(), None, BASE)
    page = ui.Screen(b"board", "Итог", ui.markup([[ui.btn("Реванш", "next")]]))
    app.bot.edit_message_media.side_effect = TelegramBadRequest(
        method=EditMessageMedia.model_construct(), message="failed to get HTTP URL content"
    )
    m = {"inline_id": "chat", "id": "board"}
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=m))

    def render(*args, controls_only=False, compact=False):
        assert compact and not controls_only
        return page

    monkeypatch.setattr(ui, "match_screen", render)
    finish = AsyncMock()
    monkeypatch.setattr(db, "finish", finish)
    item = {"target": "m:board", "tries": 0}
    await app.deliver(item)
    finish.assert_awaited_once_with(None, item, 0)
    notice = app.bot.edit_message_caption.await_args.kwargs
    assert notice["caption"].startswith("Итог") and notice["reply_markup"] == page.keyboard
    assert not app.last_frame
    await app.deliver({**item, "tries": 1})
    assert finish.await_args.args[-1] == 2


def test_remaining_moves_and_final_totals_are_unambiguous():
    radio = GAMES["radio"]
    s = radio.new()
    assert "Осталось ходов · 8" in radio.view(s).lines[1]
    s.update(fuel=2, result=3)
    assert "Сделано ходов · 6 из 8" in radio.view(s).lines[1]
    mines = GAMES["mines"]
    s = mines.new() | {"scores": [9, 8], "result": 0}
    assert "Итог · ① 9   ② 8" in mines.view(s).status


def test_controls_without_jpeg_are_identical_in_all_games_and_locales(monkeypatch):
    from app.locales import using
    from app.play import rooms

    monkeypatch.setattr(ui.picture, "board", lambda *a, **k: b"jpeg")
    for lang in ("ru", "en", "zh"):
        with using(lang):
            for game in GAMES.values():
                m = {
                    "game": game.key,
                    "users": [1, 2],
                    "names": ["Alex", "Alex"],
                    "version": 3,
                    "inline_id": "shared",
                    "id": "sample",
                    "replay": None,
                    "state": service.new_round(game, 1) | {"_animals": ["fox", "owl"]},
                }
                full = rooms.render(m, "bot")
                early = rooms.render(m, "bot", controls_only=True)
                assert not early.image and full.image
                assert (early.text, early.keyboard) == (full.text, full.keyboard)


async def test_mode_lookup_and_whitespace_use_the_same_invites():
    user = NS(id=1, first_name="Alex")
    pool = AsyncMock()
    app = Runtime(None, None, BASE)
    app.warm()
    for query, key in [("Сер", "series"), ("Тур", "party"), ("tour", "party"), ("三胜", "series")]:
        (item,) = await service.inline(pool, NS(query=query, from_user=user), app.icons)
        assert item.id.endswith(":" + key)
        assert item.thumbnail_url == app.icons[key]
        assert item.reply_markup.inline_keyboard[0][0].callback_data == item.id
    for query in ["игра  д", "Игра\u00a0\u200bдня", "daily", "今日游戏"]:
        (item,) = await service.inline(pool, NS(query=query, from_user=user), app.icons)
        assert "Игра дня" in item.title and item.id.split(":")[-1] in GAMES


async def test_rejected_download_keeps_the_live_keyboard_and_skips_stale_retries(monkeypatch):
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageMedia

    app = Runtime(AsyncMock(), None, BASE)
    m = {"inline_id": "shared", "id": "board", "version": 2, "state": {}}
    current = dict(m)
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=current))
    page = ui.Screen(b"new", "Ход принят", ui.markup([[ui.btn("·", "new")]]))

    def rejected():
        return TelegramBadRequest(
            method=EditMessageMedia.model_construct(), message="failed to get HTTP URL content"
        )

    send = app.bot.edit_message_media
    send.side_effect = [rejected(), True]
    await app.inline_screen(m, page, controls_sent=True)
    first, second = [call.kwargs for call in send.await_args_list]
    assert first["media"].media != second["media"].media
    assert first["reply_markup"] == second["reply_markup"] == page.keyboard
    assert first["media"].caption == second["media"].caption == page.text
    app.bot.edit_message_caption.assert_not_awaited()

    for change in ({"version": 3}, {"state": {"_choice": {"page": 1}}}):
        current.update(m | change)
        app.last_frame.clear()
        send.reset_mock()
        send.side_effect = rejected()
        with pytest.raises(TelegramBadRequest):
            await app.inline_screen(m, page, controls_sent=True)
        send.assert_awaited_once()
        app.bot.edit_message_caption.assert_not_awaited()
        assert not app.last_frame
