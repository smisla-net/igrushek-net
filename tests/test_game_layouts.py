"""Per-game presentation is bound to a player, and frozen on invitation."""

import re
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from app import db
from app import locales as loc
from app.catalog import GAMES
from app.graphics import rendering
from app.locales import coordinates
from app.management import audience
from app.model import Invalid
from app.play import layout_preview, layouts, mini, picker, service, ui
from app.play.players import Players

A = NS(id=781, first_name="Sam")
B = NS(id=782, first_name="Max")


async def profile(sql, user=A):
    return dict(await sql.fetchrow("SELECT * FROM profiles WHERE uid=$1", user.id))


async def tap(sql, data, *, user=A, screen=92):
    message = NS(message_id=screen, chat=NS(type="private", id=user.id))
    async with sql.acquire() as conn, conn.transaction():
        return await service.callback(conn, NS(data=data, message=message, from_user=user))


async def start(sql, user=A):
    await sql.execute("INSERT INTO profiles(uid,name,screen) VALUES($1,'player',92)", user.id)
    for page in ("settings", "layout"):
        await tap(sql, "p:" + page, user=user)


def buttons(screen):
    return [b for r in screen.keyboard.inline_keyboard for b in r]


def action(screen, suffix):
    return next(
        b.callback_data for b in buttons(screen) if (b.callback_data or "").endswith(":" + suffix)
    )


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_layout_search_selection_preview_back_and_save(sql, lang):
    with loc.using(lang), rendering.capture(object()):
        await start(sql)
        await start(sql, B)
        panel = audience.layout(await profile(sql))
        query = buttons(panel)[0].switch_inline_query_current_chat
        assert query == "#" + loc.msg("nav.query_views") + " "
        for kind in ("private", "group", None):
            assert not await service.inline(sql, NS(from_user=A, query=query, chat_type=kind), {})
        q = NS(from_user=A, query=query, chat_type="sender")
        entries = await service.inline(sql, q, {})
        assert len(entries) == len(GAMES) == 45
        assert len({r.title for r in entries}) == len(GAMES)
        q.query += loc.title(GAMES["chess"])
        found = await service.inline(sql, q, {})
        assert found[0].title == loc.title(GAMES["chess"])
        assert layouts.label("classic") in found[0].description
        async with sql.acquire() as conn, conn.transaction():
            assert not await picker.choose(conn, B, found[0].id)
            assert await picker.choose(conn, A, found[0].id)
            assert not await picker.choose(conn, A, found[0].id)
        assert (await profile(sql))["page"] == "look.chess"
        await tap(sql, "p:demo.chess")
        p = await profile(sql)
        assert p["page"] == "demo.chess" and p["layout_preview"]["mode"] == "classic"
        page = layout_preview.screen(p)
        assert len(page.keyboard.inline_keyboard[0]) == 8
        assert not any(b.url or b.switch_inline_query_current_chat for b in buttons(page))
        select = action(page, "se2")
        for other in ({"user": B}, {"screen": 91}):
            with pytest.raises(Invalid):
                await tap(sql, select, **other)
        await tap(sql, select)
        with pytest.raises(Invalid):
            await tap(sql, select)
        page = layout_preview.screen(await profile(sql))
        await tap(sql, action(page, "me2e4"))
        page = layout_preview.screen(await profile(sql))
        assert page.keyboard.inline_keyboard[6][3].callback_data.endswith(":se7")
        await tap(sql, action(page, "!switch"))
        p = await profile(sql)
        d = p["layout_preview"]
        assert d["mode"] == "mini" and d["state"]["turn"] == 1 and d["state"]["last"] == "e4"
        assert not p["layout_games"]
        page = layout_preview.screen(p)
        assert page.rich and 'data="g:' not in page.rich
        await tap(sql, action(page, "!keys"))
        page = layout_preview.screen(await profile(sql))
        await tap(sql, action(page, "se7"))
        page = layout_preview.screen(await profile(sql))
        assert action(page, "me7e5")
        await tap(sql, action(page, "!use"))
        p = await profile(sql)
        assert p["page"] == "look.chess" and p["layout_preview"] is None
        assert p["layout_games"] == {"chess": "mini"}
        assert not (await profile(sql, B))["layout_games"]
        for table in ("matches", "offers", "scores"):
            assert not await sql.fetchval(f"SELECT count(*) FROM {table}")
        with pytest.raises(Invalid):
            await tap(sql, select)
        await tap(sql, "p:back")
        q.query = "#" + loc.msg("nav.query_custom")
        custom = await service.inline(sql, q, {})
        assert [r.title for r in custom] == [loc.title(GAMES["chess"])]
        await tap(sql, "p:look.chess")
        await tap(sql, "p:view.chess.auto")
        assert not (await profile(sql))["layout_games"]
        for expected in ("layout", "settings", "home"):
            await tap(sql, "p:back")
            assert (await profile(sql))["page"] == expected


async def test_per_game_priority_confirmed_admin_changes_and_frozen_matches(sql, monkeypatch):
    monkeypatch.setenv("BOT_ADMIN_IDS", str(A.id))
    for user in (A, B):
        await start(sql, user)
        await tap(sql, "p:look.fleet", user=user)
    with pytest.raises(Invalid):
        await tap(sql, "p:recommend.fleet", user=B)
    with pytest.raises(Invalid):
        await tap(sql, "p:publishview.fleet.classic")
    # A new match normally navigates to the personal hand. Keep the settings page open here.
    await sql.execute("UPDATE profiles SET auto_cards=false")
    offer = (await service.inline(sql, NS(from_user=B, query="fleet"), {}))[0]
    await service.invite(sql, "old", offer.id, B)
    await tap(sql, "p:recommend.fleet")
    await tap(sql, "p:confirmview.fleet.classic")
    assert not await sql.fetchval("SELECT count(*) FROM game_layout_defaults")
    with pytest.raises(Invalid):
        await tap(sql, "p:publishview.chess.classic")
    await tap(sql, "p:publishview.fleet.classic")
    defaults = await sql.fetchval("SELECT " + layouts.RECOMMENDATIONS)
    assert defaults == {"fleet": "classic"}
    assert (await profile(sql))["page"] == "look.fleet"
    await service.invite(sql, "old", offer.id, A, "two")
    assert mini.enabled(await db.game_by_id(sql, service.slot("old")))
    await service.invite(sql, "new", offer.id, B)
    assert not mini.enabled(await db.game_by_id(sql, service.slot("new")))
    await tap(sql, "p:view.fleet.mini", user=B)
    await tap(sql, "p:back", user=B)
    await tap(sql, "p:layout.classic", user=B)
    p = await profile(sql, B)
    assert layouts.resolve(p, "fleet", defaults) == "mini"
    assert layouts.resolve(p, "ttt", defaults) == "classic"
    rows = await service.inline(sql, NS(from_user=B, query=""), {})
    marked = {
        r.id.rsplit(":", 1)[-1]
        for r in rows[4:]
        if isinstance(r.input_message_content, ui.MiniInvitation)
    }
    assert marked == {"fleet"}
    await service.invite(sql, "custom", offer.id, B)
    assert mini.enabled(await db.game_by_id(sql, service.slot("custom")))
    async with sql.acquire() as conn:
        await db.setup(conn)
    assert (await profile(sql, B))["layout_games"] == p["layout_games"]
    await tap(sql, "p:look.fleet", user=B)
    await tap(sql, "p:view.fleet.inherit", user=B)
    assert not (await profile(sql, B))["layout_games"]


@pytest.mark.parametrize("key", ["chess", "draughts"])
def test_flip_both_grids_without_rewriting_the_action_or_rotation_of_controls(key):
    m = layout_preview._match(layout_preview.sample(key, "classic"))
    game, state = GAMES[key], m["state"]

    def play(prefix):
        view = game.view(state)
        command = next(a for r in view.rows for _, a in r if a.startswith(prefix))
        game.play(state, state["turn"], command)

    play("s")
    play("m")
    assert state["turn"] == 1
    for step in ("s", "m"):
        before = deepcopy(state)
        canonical = game.view(state)
        view = ui.board_view(game, state, Players.of(m))
        assert state == before
        assert coordinates.alphabet(view.coords) == "hgfedcba"
        assert [coordinates.rank(view.coords, i, 8) for i in range(8)] == list(range(1, 9))
        assert view.grid == [r[::-1] for r in canonical.grid[::-1]]
        assert view.rows[:8] == [r[::-1] for r in canonical.rows[7::-1]]
        assert view.rows[8:] == canonical.rows[8:]
        play(step)
    assert state["turn"] == 0 and ui.board_view(game, state, Players.of(m)).coords == "chess"


def test_black_castling_and_promotion_menu_on_flipped_boards():
    m = layout_preview._match(layout_preview.sample("chess", "mini"))
    s = m["state"]
    s.update(turn=1, base="r3k2r/8/8/8/8/8/8/4K3 b kq - 0 1", _mini="keys", selected="e8")
    with rendering.capture(object()):
        page = mini.render(m, None)
        assert any(b.text.startswith("O-O-O ") for b in buttons(page))
        assert any(b.text.startswith("O-O ") for b in buttons(page))
        s.update(base="4k3/8/8/8/8/8/p7/4K3 b - - 0 1", selected="a2", promotion="a2a1")
        page = mini.render(m, None)
        for piece in "qrbn":
            assert action(page, "pa2a1" + piece)
        assert page.image.args[2] == "chess_flip"


@pytest.mark.parametrize("key", ["fleet", "cipher", "mines", "wave", "ttt"])
def test_scorecard_public_projection_only(key):
    m = layout_preview._match(layout_preview.sample(key, "mini"))
    s = m["state"]
    s["_mini"] = "rich" if key == "ttt" else "keys"
    if key == "wave":
        s["pending"][0] = "volcano"
    with rendering.capture(object()):
        first = mini.render(m, None)
        if key == "mines":
            s.update(private_flags=[[7], []], mines=[0, 1, 2, 3, 4, 5])
        if key == "cipher":
            s["codes"] = ["123", "642"]
        if key == "wave":
            s["pending"][0] = "secret"
            s["_drafts"] = ["never", "public"]
        if key == "fleet":
            s["ships"] = GAMES[key].new()["ships"]
        after = mini.render(m, None)
        assert first.image == after.image
        assert not any(isinstance(arg, dict) for arg in after.image.args)
        assert "volcano" not in repr(first.image.args)
        if key == "fleet":
            s["shots"][0] = list(s["ships"][1][0])
            shot = mini.render(m, None).image
            assert shot != first.image
            assert shot.args[2] == (3, 2)
        if key == "ttt":
            assert first.image.draw.__name__ == "marks"
            assert len(first.image.args[1]) == 3
            assert all(cmd.startswith("d:") for cmd in re.findall(r'data="([^"]+)"', first.text))
    with Image.open(BytesIO(first.image.render())) as im:
        assert im.size == (960, 336)


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_sample_board_explanations_do_not_advance_the_turn(sql, lang):
    with loc.using(lang), rendering.capture(object()):
        await start(sql)
        await tap(sql, "p:look.fleet")
        await tap(sql, "p:demo.fleet")
        p = await profile(sql)
        page = layout_preview.screen(p)
        map_info, alert = await tap(sql, action(page, "?map"))
        assert alert and isinstance(map_info, ui.PrivateMap) and map_info.seat == 0
        await tap(sql, action(page, "!keys"))
        target = p["layout_preview"]["state"]["ships"][1][0][0]
        page = layout_preview.screen(await profile(sql))
        await tap(sql, action(page, f"c{target}"))
        p = await profile(sql)
        info, alert = await tap(sql, action(layout_preview.screen(p), f"!shot{target}"))
        assert not alert and info.startswith("💥")
        assert (await profile(sql))["layout_preview"] == p["layout_preview"]
        await tap(sql, "p:back")
        await tap(sql, "p:back")
        await tap(sql, "p:look.mines")
        await tap(sql, "p:demo.mines")
        await tap(sql, action(layout_preview.screen(await profile(sql)), "!keys"))
        await tap(sql, action(layout_preview.screen(await profile(sql)), "c14"))
        p = await profile(sql)
        info, alert = await tap(sql, action(layout_preview.screen(p), "!cell14"))
        assert alert and info and info != loc.example("mines")
        assert (await profile(sql))["layout_preview"] == p["layout_preview"]
        assert not await sql.fetchval("SELECT count(*) FROM matches")


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_live_sample_round_trip_reset_and_discard(sql, lang):
    with loc.using(lang), rendering.capture(object()):
        await start(sql)
        await tap(sql, "p:look.fleet")
        await tap(sql, "p:demo.fleet")
        p = await profile(sql)
        before = deepcopy(p)
        screen = layout_preview.screen(p)
        assert before == p
        assert "<details>" in screen.rich
        assert not any(b.url or b.switch_inline_query_current_chat for b in buttons(screen))
        assert not re.search(r'data="g:', screen.rich)
        await tap(sql, action(screen, "!keys"))
        screen = layout_preview.screen(await profile(sql))
        assert screen.image.draw.__name__ == "status"
        miss = next(
            i
            for i in range(36)
            if not any(i in ship for ship in p["layout_preview"]["state"]["ships"][1])
        )
        shot = action(screen, f"c{miss}")
        await tap(sql, shot)
        p = await profile(sql)
        shots = p["layout_preview"]["state"]["shots"]
        assert shots == [[miss], []]
        await tap(sql, action(layout_preview.screen(p), "!switch"))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["shots"] == shots
        assert p["layout_preview"]["mode"] == "classic"
        screen = layout_preview.screen(p)
        assert not screen.rich and not any(b.url for b in buttons(screen))
        await tap(sql, action(screen, "!restart"))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["shots"] == [[], []]
        with pytest.raises(Invalid):
            await tap(sql, shot)
        await tap(sql, "p:back")
        p = await profile(sql)
        assert p["page"] == "look.fleet" and p["layout_preview"] is None
        assert not p["layout_games"]
        assert not await sql.fetchval("SELECT count(*) FROM matches")


async def test_demo_rich_buttons_can_finish_a_game_without_results(sql):
    await start(sql)
    await tap(sql, "p:look.ttt")
    await tap(sql, "p:demo.ttt")
    with rendering.capture(object()):
        for square in ("a1", "b1", "a2", "b2", "a3"):
            p = await profile(sql)
            page = layout_preview.screen(p)
            embedded = re.findall(r'data="([^"]+)"', page.rich)
            if square == "b1":
                info, alert = await tap(sql, next(w for w in embedded if w.endswith(":m.piece0")))
                assert not alert and loc.msg("mini.settings.p1") in info
            await tap(sql, next(w for w in embedded if w.endswith(":" + square)))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["result"] == 0
        await tap(sql, action(layout_preview.screen(p), "!switch"))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["result"] == 0
        await tap(sql, action(layout_preview.screen(p), "!use"))
    assert (await profile(sql))["layout_games"] == {"ttt": "classic"}
    for table in ("matches", "scores", "match_history", "offers"):
        assert not await sql.fetchval(f"SELECT count(*) FROM {table}")


async def test_auto_for_just_one_game_and_personal_training(sql):
    await start(sql)
    await tap(sql, "p:layout.classic")
    await tap(sql, "p:look.fleet")
    await tap(sql, "p:view.fleet.auto")
    assert (await profile(sql))["layout_games"] == {"fleet": "auto"}
    await tap(sql, "p:back")
    await tap(sql, "p:train.fleet")
    current = (await profile(sql))["page"][5:]
    game = await db.game_by_id(sql, current)
    assert mini.enabled(game)
    await layouts.set_recommendation(sql, "fleet", "classic")
    await tap(sql, "p:train.fleet")
    next_id = (await profile(sql))["page"][5:]
    assert current != next_id and not mini.enabled(await db.game_by_id(sql, next_id))
    assert mini.enabled(await db.game_by_id(sql, current))


async def test_word_sample_takes_both_sides_without_leaving_the_panel(sql):
    await start(sql)
    with loc.using("ru"), rendering.capture(object()):
        await tap(sql, "p:look.wave")
        await tap(sql, "p:demo.wave")
        p = await profile(sql)
        screen = layout_preview.screen(p)
        await tap(sql, action(screen, "!keys"))
        word = next(w for w in ["дом", "кот", "мяч"] if w not in p["layout_preview"]["state"]["pair"])
        for turn in (0, 1):
            p = await profile(sql)
            screen = layout_preview.screen(p)
            assert all(
                not b.url
                and not b.switch_inline_query_current_chat
                and not (b.callback_data or "").endswith("!entry")
                for b in buttons(screen)
            )
            if turn:
                assert p["layout_preview"]["state"]["pending"][0]
                assert ">" + word.upper() + "<" not in screen.rich.upper()
            for letter in word:
                feedback, _ = await tap(sql, action(screen, "~" + letter))
                assert letter.upper() in feedback
            await tap(sql, action(screen, "~ok"))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["result"] == 3
        assert layout_preview.screen(p).image
        await tap(sql, "p:back")
        assert not await sql.fetchval("SELECT count(*) FROM matches")


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_catalog_examples_both_views_same_position(sql, lang):
    with loc.using(lang), rendering.capture(object()):
        await start(sql)
        await tap(sql, "p:catalog")
        for key in GAMES:
            await tap(sql, "p:game." + key)
            game = ui.menu(await profile(sql), "sample_bot")
            preview = next(b for b in buttons(game) if b.text == loc.msg("nav.preview"))
            await tap(sql, preview.callback_data)
            p = await profile(sql)
            data = p["layout_preview"]
            assert (
                data["game"] == key and data["state"]["_step"] >= 1 and "result" not in data["state"]
            ), key
            before = deepcopy(data["state"])
            for view in (data["mode"], layout_preview._next(data["mode"])):
                current = p["layout_preview"]
                assert current["state"] == before and current["mode"] == view
                page = layout_preview.screen(p)
                assert page.image and len(buttons(page)) <= 100
                assert not any((b.callback_data or "").endswith("!use") for b in buttons(page))
                assert all(len((b.callback_data or "").encode()) <= 64 for b in buttons(page))
                controls = page.keyboard.inline_keyboard[-2]
                assert len(controls) == 2 and sum(b.text.startswith("✓") for b in controls) == 1
                await tap(sql, action(page, "!switch"))
                p = await profile(sql)
            await tap(sql, "p:back")
            p = await profile(sql)
            assert p["page"] == "game." + key and not p["layout_preview"] and not p["layout_games"]
            await tap(sql, "p:back")
            assert (await profile(sql))["page"] == "catalog"
        for table in ("matches", "scores", "match_history", "offers"):
            assert not await sql.fetchval(f"SELECT count(*) FROM {table}")


async def test_catalog_demo_cannot_change_user_settings(sql):
    await start(sql)
    await tap(sql, "p:fav")
    await tap(sql, "p:game.ttt/fav")
    with pytest.raises(Invalid):
        await tap(sql, "p:demo.chess")
    await tap(sql, "p:demo.ttt")
    with rendering.capture(object()):
        page = layout_preview.screen(await profile(sql))
        await tap(sql, action(page, "!restart"))
        p = await profile(sql)
        assert p["layout_preview"]["state"]["_step"] == 0
        page = layout_preview.screen(p)
        with pytest.raises(Invalid):
            await tap(sql, action(page, "!switch").replace("!switch", "!use"))
        await tap(sql, action(page, "!switch"))
        await tap(sql, action(layout_preview.screen(await profile(sql)), "a1"))
        assert (await profile(sql))["layout_preview"]["state"]["_step"] == 1
        await tap(sql, "p:back")
        assert (await profile(sql))["page"] == "game.ttt"
        await tap(sql, "p:back")
        assert (await profile(sql))["page"] == "fav"
