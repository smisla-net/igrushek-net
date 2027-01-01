"""Exercise Telegram-shaped private searches against disposable PostgreSQL."""

from collections import OrderedDict
from datetime import UTC, datetime
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendRichMessage

from app import locales as loc
from app import studio_emoji
from app.catalog import GAMES, TRAIN
from app.club import reminders, stats
from app.delivery import panels, replies, updates
from app.graphics import rendering
from app.management import admin, audience
from app.play import rooms, service, ui

ME = NS(id=11883, first_name="Alex", language_code="ru")
PEER = NS(id=11884, first_name="Ari", language_code="en")


async def panel(pool, page, user=ME):
    await audience.visit(pool, user, user.first_name)
    await service.navigate(pool, user, page)
    await pool.execute("UPDATE profiles SET screen=123 WHERE uid=$1", user.id)


async def profile(pool):
    return await pool.fetchrow("SELECT * FROM profiles WHERE uid=$1", ME.id)


async def tap(pool, data):
    message = NS(message_id=123, chat=NS(type="private", id=ME.id))
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(
            conn, NS(data=data, message=message, from_user=ME, inline_message_id=None)
        )


async def items(pool, section, query="", *, user=ME, chat="sender", offset=""):
    prefix = ui.pick(section, "test").switch_inline_query_current_chat
    q = NS(query=prefix + query, from_user=user, chat_type=chat, offset=offset)
    return await service.inline(pool, q, {})


async def select(pool, item, user=ME):
    async with pool.acquire() as conn, conn.transaction():
        return await service.chosen(conn, NS(result_id=item.id, from_user=user))


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_catalog_and_back_stack(sql, lang):
    await panel(sql, "home")
    with loc.using(lang):
        await tap(sql, "p:catalog")
        await tap(sql, "p:help")
        help_page = ui.menu(await profile(sql), "DemoBot")
        assert "⚠" in help_page.rich.split("<details>")[0] and "<details>" in help_page.rich
        await tap(sql, "p:back")
        assert (await profile(sql))["page"] == "catalog"
        await tap(sql, "p:sections")
        result = await items(sql, "catalog")
        assert len(result) == len({i.title for i in result}) == 45 and not result.next_offset
        assert all(i.description and i.id.startswith("pick:") for i in result)
        for key in ui.CAT_LABELS:
            subset = await items(sql, "catalog", ui.category_query(key))
            assert {i.title for i in subset} == {
                loc.title(g) for g in GAMES.values() if g.category == key
            }
        with rendering.capture(object()):
            view = ui.menu(await profile(sql), "example_bot")
        assert "<h2>" in view.rich and view.text.count("\n\n") >= 4
        (item,) = await items(sql, "catalog", "fleet")
        assert await select(sql, item)
        assert (await profile(sql))["page"] == "game.fleet"
        await tap(sql, "p:fav.fleet")
        (fav,) = await items(sql, "fav")
        assert fav.title == loc.title(GAMES["fleet"])
        for page in ("sections", "catalog", "home"):
            await tap(sql, "p:back")
            assert (await profile(sql))["page"] == page
        await tap(sql, "p:cat.bot.0")
        assert len(await items(sql, "bot")) == len(TRAIN)
        assert not await select(sql, fav)
        await tap(sql, "p:back")
        assert (await profile(sql))["page"] == "home"


async def test_one_selection_loops_and_stale_panels(sql):
    await panel(sql, "cat.bot.0")
    await panel(sql, "cat.bot.0", PEER)
    (item,) = await items(sql, "bot", "fleet")
    assert updates._selection(NS(reply_markup=item.reply_markup)) == item.id
    assert not await select(sql, item, PEER)
    assert await select(sql, item)
    assert not await select(sql, item)
    assert (await profile(sql))["card_notice"] == "picker"
    assert await sql.fetchval("SELECT count(*) FROM matches") == 1
    await tap(sql, "p:back")
    (old,) = await items(sql, "bot", "chess")
    await sql.execute("UPDATE panel_picks SET created=now()-interval '11 min'")
    assert not await select(sql, old)
    assert await sql.fetchval("SELECT count(*) FROM matches") == 1


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_admin_picker_private_filter_and_scroll(sql, monkeypatch, lang):
    monkeypatch.setenv("BOT_ADMIN_IDS", str(ME.id))
    await panel(sql, "settings")
    await panel(sql, "settings", PEER)
    await sql.execute("""INSERT INTO bot_users(uid,name,telegram_lang)
        SELECT n,'Demo '||n,'zh' FROM generate_series(200000,200055) n""")
    await sql.execute("""UPDATE bot_users SET name='ИгРа 你好 <Q>',blocked=true WHERE uid=200051""")
    with loc.using(lang):
        assert not await items(sql, "players")
        await tap(sql, "a:home")
        assert not await items(sql, "players", user=PEER)
        for chat in (None, "private", "group", "supergroup", "channel"):
            assert not await items(sql, "players", chat=chat)
        first = await items(sql, "players")
        assert len(first) == 50 and first.next_offset == "50"
        rest = await items(sql, "players", offset=first.next_offset)
        assert len(rest) == 8 and not rest.next_offset
        assert len({item.title for item in first + rest}) == 58
        rt = NS(bot=AsyncMock(), mini_covers={})
        await replies.send_results(rt, "test", first, 0, 0)
        assert rt.bot.answer_inline_query.await_args.kwargs["next_offset"] == "50"
        assert rt.bot.answer_inline_query.await_args.kwargs["is_personal"]
        assert rt.bot.answer_inline_query.await_args.kwargs["cache_time"] == 0
        assert not await items(sql, "players", offset="-1")
        for text in ("200051", "игра", "你好", "zh blocked=true", loc.msg("admin.blocked")):
            (result,) = await items(sql, "players", text)
            assert "200051" in result.title and "200051" not in result.id
            assert "200051" not in result.input_message_content.message_text
            assert "200051" not in str(result.reply_markup)
        assert not await select(sql, result, PEER)
        assert await select(sql, result)
        current = await profile(sql)
        assert current["page"] == "admin.person.200051"
        card = await admin.screen(sql, current)
        assert "&lt;Q&gt;" in card.text and loc.msg("nav.msk") in card.text
        assert not await select(sql, result)
        (result,) = await items(sql, "players", "200051")
        monkeypatch.delenv("BOT_ADMIN_IDS")
        assert not await select(sql, result)
        assert not await items(sql, "players")


async def test_cards_and_history_are_scoped(sql):
    await panel(sql, "cards")
    await panel(sql, "cards", PEER)
    await sql.execute(
        """INSERT INTO matches(id, game, users, names, state, inline_id)
        SELECT lpad(n::text,12,'0'),'ttt',ARRAY[$1::bigint,9000+n],ARRAY['Alex','Demo '||n],
               '{"turn":0,"_step":2}'::jsonb,'board-'||n FROM generate_series(1,54) n""",
        ME.id,
    )
    assert len(await items(sql, "cards")) == 50
    assert len(await items(sql, "cards", offset="50")) == 4
    assert (await items(sql, "cards", user=PEER))[0].id == "none"
    (row,) = await items(sql, "cards", "demo 54")
    assert "🟢" in row.description and "Demo 54" in row.title
    assert not await select(sql, row, PEER)
    assert await select(sql, row)
    assert (await profile(sql))["page"] == "hand.000000000054"
    await tap(sql, "p:back")
    assert (await profile(sql))["page"] == "cards"

    await sql.execute(
        """INSERT INTO match_history(match_id,version,game,player_a,player_b,result,played_at)
              VALUES ('round',1,'ttt',$1,9181,0,'2026-12-27 21:01+00')""",
        ME.id,
    )
    await sql.execute("INSERT INTO player_names VALUES(9181,'Мария',now())")
    await panel(sql, "stats")
    (event,) = await items(sql, "history", "мария")
    assert "28.12.2026 00:01 МСК" in event.description
    assert await select(sql, event)
    report = await stats.profile(sql, ME.id, (await profile(sql))["page"])
    assert "Мария" in report.text and "00:01" in report.text
    for section in ("history", "pairs", "rivals"):
        assert not await items(sql, section, chat="private")
        assert (await items(sql, section, user=PEER))[0].id == "none"
    await tap(sql, "p:back")
    (rival,) = await items(sql, "rivals", "Мария")
    assert await select(sql, rival)
    assert (await profile(sql))["page"].startswith("challenge.")


async def test_weekly_start_uses_monday_nine_moscow(sql):
    await panel(sql, "alerts")
    await sql.execute("UPDATE profiles SET weekly=true WHERE uid=$1", ME.id)
    await sql.execute(
        """INSERT INTO match_history(match_id,version,game,player_a,player_b,result,played_at)
              VALUES ('prev',0,'ttt',$1,9181,0,'2026-12-20 21:01+00')""",
        ME.id,
    )
    for hour, minute, expected in ((5, 59, 0), (6, 0, 1), (6, 30, 1), (21, 0, 1)):
        await reminders.schedule(sql, datetime(2026, 12, 28, hour, minute, tzinfo=UTC))
        assert await sql.fetchval("SELECT count(*) FROM club_notices WHERE kind='weekly'") == expected


@pytest.mark.parametrize("field", ["p:news", "p:cards", "n:turn", "n:weekly", "n:invite"])
def test_switches_show_current_state_with_and_without_premium(field):
    enabled, disabled = (".off", ".on") if field.startswith("p:") else (".0", ".1")
    on, off = ui.toggle("Alerts", True, field + enabled), ui.toggle("Alerts", False, field + disabled)
    assert on.text.startswith("✅") and off.text.startswith("⚪")
    assert on.style == "success" and not off.style
    keyboard = studio_emoji.keyboard(ui.markup([[on], [off]]))
    for row, state in zip(keyboard.inline_keyboard, ("on", "off"), strict=True):
        (button,) = row
        assert button.icon_custom_emoji_id == studio_emoji._ICONS["ui.switch-" + state][0]
        assert loc.msg("admin." + state) in button.text


async def test_settings_states_and_admin_test_queue(sql, monkeypatch):
    monkeypatch.setenv("BOT_ADMIN_IDS", str(ME.id))
    await panel(sql, "home")
    await tap(sql, "p:settings")
    for action in ("on", "off"):
        await tap(sql, "p:news." + action)
        p = await profile(sql)
        view = audience.settings(dict(p, lang="ru"))
        assert "Храним" not in view.text and str(ME.id) in view.text
        assert any(
            ("✅" if action == "on" else "⚪") in b.text
            for row in view.keyboard.inline_keyboard
            for b in row
        )
    await tap(sql, "p:alerts")
    await tap(sql, "n:weekly.1")
    assert "✅" in reminders.screen(await profile(sql)).keyboard.inline_keyboard[1][0].text
    await tap(sql, "p:back")
    assert (await profile(sql))["page"] == "settings"
    quick = rooms.quick_screen(None, True)
    assert all(b.callback_data != "c:test.ttt" for row in quick.keyboard.inline_keyboard for b in row)
    await tap(sql, "a:home")
    await tap(sql, "a:staff")
    await tap(sql, "a:staff_start")
    assert await sql.fetchval("SELECT staff FROM matchmaking WHERE uid=$1", ME.id)
    await tap(sql, "p:back")
    assert (await profile(sql))["page"] == "admin.staff"
    assert not await sql.fetchval("SELECT 1 FROM matchmaking WHERE uid=$1", ME.id)
    await tap(sql, "a:staff_start")
    await tap(sql, "c:stop")
    assert (await profile(sql))["page"] == "admin.staff"


async def test_new_room_back_tracks_origin(sql):
    await panel(sql, "home")
    for target in ("club", "arena", "party"):
        await tap(sql, "p:" + target)
    await tap(sql, "c:make.party")
    assert (await profile(sql))["page"].startswith("room.")
    for dest in ("party", "arena", "club", "home"):
        await tap(sql, "p:back")
        assert (await profile(sql))["page"] == dest


async def test_rich_menu_send_edit_and_caption_fallback(sql):
    await panel(sql, "home")
    await sql.execute("UPDATE profiles SET screen=NULL WHERE uid=$1", ME.id)
    bot = AsyncMock()
    bot.send_rich_message.return_value = NS(message_id=123)
    bot.edit_message_text.return_value = NS(message_id=123)
    bot.send_photo.return_value = NS(message_id=124)
    page = ui.menu(await profile(sql), "example_bot")
    runtime = NS(
        source_id=0,
        bot=bot,
        pool=sql,
        file_ids=OrderedDict(),
        renderer=None,
        monitor=Mock(),
        turns=NS(check_write=Mock()),
        _panel_page=AsyncMock(return_value=(page, False, None)),
        card_edits={},
        replies=None,
    )
    await panels._render_panel(runtime, ME.id, await profile(sql))
    assert (await profile(sql))["screen_rich"]
    rich = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert '<img src="tg://photo?id=cover"/>' in rich.html and 'type="copy_text"' in rich.html
    assert rich.media[0].media.media.data == page.image
    await panels._render_panel(runtime, ME.id, await profile(sql))
    bot.edit_message_text.assert_awaited_once()
    bot.edit_message_text.side_effect = TelegramBadRequest(
        method=SendRichMessage(rich_message=rich), message="unsupported rich block"
    )
    await panels._render_panel(runtime, ME.id, await profile(sql))
    current = await profile(sql)
    assert not current["screen_rich"] and current["screen"] == 124
    bot.send_photo.assert_awaited_once()
    bot.delete_message.assert_awaited_once()


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_username_refresh_and_admin_only_search(sql, monkeypatch, lang):
    monkeypatch.setenv("BOT_ADMIN_IDS", str(ME.id))
    player = NS(**vars(PEER), username="Sample_Alias")
    await panel(sql, "settings", player)
    await panel(sql, "settings")
    with loc.using(lang), rendering.capture(object()):
        await tap(sql, "a:home")
        assert not await items(sql, "players", "@sample_alias", user=PEER)
        assert not await items(sql, "players", "@sample_alias", chat="group")
        for query in ("@sample_ALIAS", "Ple_ali"):
            (item,) = await items(sql, "players", query)
            assert "@Sample_Alias" in item.description
            assert "Sample_Alias" not in item.input_message_content.message_text
            assert "Sample_Alias" not in str(item.reply_markup)
        assert await select(sql, item)
        p = await profile(sql)
        assert "@Sample_Alias" in (await admin.screen(sql, p)).text
        player.username = "Changed_Alias"
        await audience.visit_many(sql, [player], [player.first_name])
        assert [r.id for r in await items(sql, "players", "@sample_alias")] == ["none"]
        assert "@Changed_Alias" in (await admin.screen(sql, p)).text
        await audience.visit(sql, PEER, PEER.first_name)
        assert [r.id for r in await items(sql, "players", "@changed_alias")] == ["none"]
        assert loc.msg("admin.no_username") in (await admin.screen(sql, p)).text
        assert await sql.fetchval("SELECT username FROM bot_users WHERE uid=$1", PEER.id) is None


@pytest.mark.parametrize("lang", loc.LANGUAGES)
def test_settings_layout_and_spacing(lang):
    with loc.using(lang), rendering.capture(object()):
        p = {"lang": lang, "uid": ME.id, "news": True}
        page = audience.settings(p)
        language = next(
            b for row in page.keyboard.inline_keyboard for b in row if b.callback_data == "p:language"
        )
        assert language.text.endswith(lang.capitalize())
        assert "<blockquote>" in page.rich and "<br><br>" in page.rich
        layout = audience.layout(p)
        assert not any(
            (b.callback_data or "").startswith("p:look.")
            for row in layout.keyboard.inline_keyboard
            for b in row
        )
        assert str(len(GAMES)) in layout.keyboard.inline_keyboard[0][0].text
        bot = ui.menu(dict(p, page="cat.bot.0"), "sample_bot")
        assert "<br><br>" in bot.rich and bot.text.count("\n\n") >= 3
