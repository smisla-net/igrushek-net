"""One catalogue per host. Exercise the actual Telegram result and callback shapes."""

from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from app import db
from app import locales as loc
from app.catalog import GAMES, TRAIN, search
from app.delivery import mini_covers
from app.delivery.telegram import Runtime
from app.graphics import picture, rendering
from app.management import audience
from app.model import Invalid
from app.play import mini, service, ui

USER = NS(id=282, first_name="Sam")


def buttons(page):
    assert 1 <= len(page.keyboard.inline_keyboard) <= 6
    assert len(page.text.encode("utf-16-le")) <= 2048
    return [b for row in page.keyboard.inline_keyboard for b in row]


def visible(row):
    return row.title, row.description, row.thumbnail_url


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_inline_catalogue_and_category_shortcuts(sql, lang):
    rt = Runtime(None, None, "https://example.invalid")
    rt.warm()

    async def query(text):
        return await service.inline(sql, NS(query=text, from_user=USER), rt.icons)

    with loc.using(lang):
        rows = await query("")
        assert len({row.id for row in rows}) == len(rows) == 49
        assert all(len(row.id.encode()) <= 64 for row in rows)
        assert [r.thumbnail_url for r in rows[:4]] == [rt.icons[k] for k in picture.MODE_THUMBS]
        assert len({r.thumbnail_url for r in rows[:4]}) == 4
        regular = rows[4:]
        assert len({r.title for r in regular}) == len(GAMES) == 45
        for game, row in zip(search(""), regular, strict=True):
            assert row.title == loc.title(game) and row.description.endswith(loc.summary(game))
            assert search(row.title)[0] == game
            assert row.id.endswith(":" + game.key)
            assert isinstance(row.input_message_content, ui.MiniInvitation) == (game.key != "chess")
            for label in ("мини", "mini", "迷你"):
                assert label not in row.title.casefold()
                assert label not in row.input_message_content.message_text.casefold()
        daily, _, _, picker = rows[:4]
        assert daily.id.endswith(":daily")
        key = daily.reply_markup.inline_keyboard[0][0].callback_data.rsplit(":", 1)[-1]
        headers = {f"strip:{g}:{lang}": f"file_{g}" for g in GAMES}
        decorated = mini_covers.invitations(rows, headers)
        if key == "chess":
            assert decorated[0] == daily
        else:
            assert decorated[0].input_message_content.rich_message.media[0].media.media == f"file_{key}"
        assert decorated[1:4] == rows[1:4]
        for item in decorated[4:]:
            game = item.id.split(":")[-1]
            if game == "chess":
                assert item in regular and not isinstance(item.input_message_content, ui.MiniInvitation)
            else:
                assert item.input_message_content.rich_message.media[0].media.media == f"file_{game}"
        assert daily.reply_markup == next(r.reply_markup for r in regular if r.id.endswith(":" + key))
        assert picker.id == "categories" and len(picker.reply_markup.inline_keyboard) == 3
        async with sql.acquire() as conn, conn.transaction():
            for row in (picker, daily):
                await service.chosen(conn, NS(result_id=row.id, inline_message_id=row.id, from_user=USER))
        assert not await db.game_by_id(sql, service.slot(picker.id))
        invite = await db.game_by_id(sql, service.slot(daily.id))
        assert invite["game"] == key and mini.enabled(invite) == (key != "chess")
        groups = [b for r in picker.reply_markup.inline_keyboard for b in r]
        all_query = groups.pop().switch_inline_query_current_chat
        assert all_query == ui.category_query("all")
        games_only = await query(all_query)
        assert list(map(visible, games_only)) == list(map(visible, regular))
        covered = []
        for category, b in zip(ui.CAT_LABELS, groups, strict=True):
            tag = b.switch_inline_query_current_chat
            found = await query(tag.strip())
            expected = [g.key for g in search("") if g.category == category]
            assert [row.id.rsplit(":", 1)[1] for row in found] == expected
            assert [r.title for r in await query(tag + expected[0])] == [loc.title(GAMES[expected[0]])]
            covered += expected
        assert sorted(covered) == sorted(GAMES)

        # Cached inline results use the host's latest selection when sent.
        await service.navigate(sql, USER, "layout")
        await sql.execute("UPDATE profiles SET screen=42 WHERE uid=$1", USER.id)
        await service.navigate(sql, USER, "layout.classic", 42)
        old = await query("")
        assert list(map(visible, old)) == list(map(visible, rows))
        assert not any(isinstance(r.input_message_content, ui.MiniInvitation) for r in old)
        await service.chosen(sql, NS(result_id=daily.id, inline_message_id="after", from_user=USER))
        assert not mini.enabled(await db.game_by_id(sql, service.slot("after")))
        assert mini.enabled(await db.game_by_id(sql, service.slot(daily.id))) == (key != "chess")


@pytest.mark.parametrize("lang", loc.LANGUAGES)
def test_menu_layout_and_native_catalogue(lang):
    p = {"uid": USER.id, "lang": lang, "news": False, "classic_boards": False, "fav": []}
    with loc.using(lang), rendering.capture(object()):
        home = ui.menu(p | {"page": "home"}, "test_bot")
        assert [len(r) for r in home.keyboard.inline_keyboard] == [1, 2, 2]
        first, *others = buttons(home)
        assert first.switch_inline_query == ""
        assert [b.callback_data for b in others] == ["p:cat.bot.0", "p:catalog", "p:club", "p:settings"]
        assert "<pre>@test_bot</pre>" in home.text and 'type="copy_text" text="@test_bot"' in home.rich
        assert "<h2>" in home.rich
        for page in ("catalog", "sections", "arena", "account", "help", "animal", "fav", "cat.bot.0"):
            view = ui.menu(p | {"page": page}, "test_bot")
            assert buttons(view)[-1].callback_data == "p:back"
            assert len(view.keyboard.inline_keyboard[-1]) == 1
            assert not any(b.text in ("‹", "›") or b.callback_data == "p:home" for b in buttons(view))
        for screen in (audience.settings(p), audience.language_menu(p), audience.layout(p)):
            assert buttons(screen)[-1].callback_data == "p:back"
        assert [len(r) for r in audience.language_menu(p).keyboard.inline_keyboard] == [1, 3, 1]
        catalog = ui.menu(p | {"page": "catalog"}, "test_bot")
        assert (
            buttons(catalog)[0].switch_inline_query_current_chat
            == "#" + loc.msg("nav.query_catalog") + " "
        )
        categories = ui.menu(p | {"page": "sections"}, "test_bot")
        for cat, key in zip(ui.CAT_LABELS, buttons(categories)[:4], strict=True):
            assert key.switch_inline_query_current_chat.endswith(ui.category_query(cat))
        assert "<details>" in ui.menu(p | {"page": "help"}, "test_bot").rich


async def test_search_and_favourite_do_not_put_a_raw_query_into_history(sql):
    await service.navigate(sql, USER, "find.дуэли")
    await sql.execute("UPDATE profiles SET screen=42 WHERE uid=$1", USER.id)

    async def tap(data):
        async with sql.acquire() as conn, conn.transaction():
            await service.callback(
                conn,
                NS(
                    message=NS(message_id=42, chat=NS(type="private", id=USER.id)),
                    data=data,
                    from_user=USER,
                    inline_message_id=None,
                ),
            )
            p = await conn.fetchrow("SELECT * FROM profiles WHERE uid=$1", USER.id)
            with rendering.capture(object()):
                view = ui.menu(p, "test_bot")
            assert all("дуэли" not in (b.callback_data or "") for b in buttons(view))
            return view

    found = await tap("p:found.1")
    result = buttons(found)[1].callback_data
    key = result.partition(".")[2].partition("/")[0]
    await tap(result)
    fav = await tap("p:fav." + key)
    back = buttons(fav)[-1].callback_data
    assert back == "p:back"
    assert (await tap(back)).text == loc.msg("nav.catalog_body")
    assert await sql.fetchval("SELECT fav FROM profiles WHERE uid=$1", USER.id) == [key]


@pytest.mark.parametrize(
    "host,guest,port,second",
    [("ru", "zh", "Е1", "Б3"), ("en", "ru", "F1", "B3"), ("zh", "en", "F1", "B3")],
)
async def test_examples_use_the_same_coordinates_as_the_invitation(host, guest, port, second):
    with loc.using(host), rendering.capture(object()):
        p = {"page": "game.radio", "uid": USER.id, "lang": host}
        assert port in ui.menu(p, "test_bot").text
        radio, fleet = ui.offers(
            [GAMES["radio"], GAMES["fleet"]], "Sam", "abcdefghijkl", {}, headers=True
        )
        rules = radio.reply_markup.inline_keyboard[0][-1].callback_data
        example = fleet.reply_markup.inline_keyboard[0][1].callback_data
    with loc.using(guest):
        explanation, _ = await service.callback(None, NS(from_user=USER, data=rules))
        sample, _ = await service.callback(None, NS(from_user=USER, data=example))
        assert port in explanation and second in sample


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_private_bot_fleet_roundtrip(sql, lang):
    async def tap(data, actor=USER):
        async with sql.acquire() as conn, conn.transaction():
            return await service.callback(
                conn,
                NS(
                    message=NS(message_id=42, chat=NS(type="private", id=actor.id)),
                    data=data,
                    from_user=actor,
                    inline_message_id=None,
                ),
            )

    with loc.using(lang), rendering.capture(object()):
        await service.navigate(sql, USER, "home")
        await sql.execute("UPDATE profiles SET screen=42 WHERE uid=$1", USER.id)
        games = [g.key for g in search("") if g.key in TRAIN]
        page = "cat.bot.0"
        await tap("p:" + page)
        menu = ui.menu({"page": page, "uid": USER.id}, "test_bot")
        query = buttons(menu)[0].switch_inline_query_current_chat
        q = NS(query=query, from_user=USER, chat_type="sender")
        items = await service.inline(sql, q, {})
        assert [item.title for item in items] == [loc.title(GAMES[g]) for g in games]
        start = items[games.index("fleet")]
        async with sql.acquire() as conn, conn.transaction():
            assert await service.chosen(conn, NS(from_user=USER, result_id=start.id))
        route = await sql.fetchval("SELECT page FROM profiles WHERE uid=$1", USER.id)
        match = await db.game_by_id(sql, route.removeprefix("play."))
        assert match["users"] == [USER.id, 0] and match["game"] == "fleet"
        assert mini.enabled(match)
        panel = mini.private_panel(match)
        assert panel.image and loc.msg("nav.unranked") in panel.rich
        keys = panel.keyboard.inline_keyboard
        data = next(b.callback_data for row in keys for b in row if b.callback_data.endswith(":?map"))
        chart, alert = await tap(data)
        assert alert and isinstance(chart, ui.PrivateMap)
        assert chart.axis == (None if lang == "ru" else "latin")
        for ship in match["state"]["ships"][0]:
            for pos in ship:
                col = loc.coordinates.alphabet(chart.axis)[pos % 6]
                assert f"{col}{1 + pos // 6}" in chart.fallback
        with pytest.raises(Invalid):
            await tap(data, NS(id=USER.id + 1, first_name="Guest"))
        back = keys[-1][0].callback_data
        assert back == "p:back"
        await tap(back)
        assert await sql.fetchval("SELECT page FROM profiles WHERE uid=$1", USER.id) == page
        with pytest.raises(Invalid):
            await tap(data)


def test_all_headers_use_localized_game_titles():
    images = mini_covers.strips()
    assert len(set(images.values())) == len(GAMES) * len(loc.LANGUAGES)
    for data in images.values():
        with Image.open(BytesIO(data)) as im:
            assert im.size == (960, 160) and im.format == "JPEG"
            im.verify()
