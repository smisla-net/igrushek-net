"""Studio cards, multilingual discovery, and private rival links."""

import re
from datetime import date, timedelta
from io import BytesIO

import pytest
from PIL import Image, ImageChops

from app import locales as loc
from app import studio_emoji
from app.catalog import GAMES, TRAIN
from app.club import discovery as club

DAY = date(2027, 1, 1)
VIEWER = 123456781
RIVAL = 234567891
OTHER = 789654321


def check(card):
    assert card.cache_key is None
    with Image.open(BytesIO(card.image)) as pic:
        assert pic.format == "JPEG" and pic.size == (960, 448)
        backdrop = Image.new("RGB", pic.size, pic.getpixel((0, 0)))
        visible = ImageChops.difference(pic, backdrop).convert("L").point(lambda v: 255 if v > 32 else 0)
        x, y, right, bottom = visible.getbbox()
        assert min(x, pic.width - right) >= 0.08 * pic.width
        assert min(y, pic.height - bottom) >= 0.08 * pic.height
    assert len(card.text.encode("utf-16-le")) <= 2048
    assert " — " not in card.text
    keys = [button for row in card.keyboard.inline_keyboard for button in row]
    assert len(keys) <= 80 and all(0 < len(row) <= 8 for row in card.keyboard.inline_keyboard)
    assert all(len((b.callback_data or "").encode()) <= 64 for b in keys)
    data = {b.callback_data for b in keys if b.callback_data}
    assert "p:back" in data
    styled = studio_emoji.keyboard(card.keyboard)
    assert [(b.callback_data, b.switch_inline_query) for b in keys] == [
        (b.callback_data, b.switch_inline_query) for row in styled.inline_keyboard for b in row
    ]
    if loc.language() != "ru":
        assert not re.search("[А-Яа-яЁё]{2,}", card.text)
        assert all(not re.search("[А-Яа-яЁё]{2,}", b.text) for b in keys)
    return data


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_club_menu(lang):
    with loc.using(lang):
        menu = await club.screen(None, {"page": "club"}, "bot")
        data = check(menu)
        assert data == {
            "p:daily",
            "p:suggestions",
            "p:arena",
            "p:account",
            "p:cards",
            "p:back",
        }
        assert [len(row) for row in menu.keyboard.inline_keyboard] == [1, 2, 2, 1]
        daily = await club.screen(None, {"page": "daily"}, "bot")
        assert "p:back" in check(daily) and "<blockquote>" in daily.rich


@pytest.mark.parametrize("lang", loc.LANGUAGES)
def test_rotation_and_mobile_previews(lang):
    with loc.using(lang):
        universal = set(GAMES) - {"wave", "fifth", "keys", "clues", "letters"}
        days = [DAY + timedelta(days=i) for i in range(len(universal))]
        assert {club.daily(day).key for day in days} == universal
        assert club.daily(days[-1]) != club.daily(days[0])
        assert club.daily(days[-1] + timedelta(days=1)) == club.daily(DAY)
        for day in days:
            g = club.daily(day)
            card = club._daily(day)
            data = check(card)
            assert loc.title(g) in card.text
            axis = loc.coordinates.new_axis(g.key, lang)
            assert loc.coordinates.notation(loc.example(g.key), axis) in card.text
            assert f"p:game.{g.key}/daily" in data
            assert (f"p:train.{g.key}" in data) == (g.key in TRAIN)
            assert card.keyboard.inline_keyboard[0][0].switch_inline_query == g.key
            assert loc.title(g) in club._club(day).text


@pytest.mark.parametrize("lang", loc.LANGUAGES)
def test_discovery_interests(lang):
    with loc.using(lang):
        default = club._recommend([], {}, [], DAY)
        assert len({g.key for g, _ in default}) == 3
        assert club.daily(DAY) not in [g for g, _ in default]
        assert check(club._suggestions(default))
        assert set(GAMES) == set.union(*club._FAMILIES)
        for source in GAMES:
            picks = club._recommend([source], {}, [], DAY)
            assert picks == club._recommend([source], {}, [], DAY)
            assert len({g.key for g, _ in picks}) == 3
            assert source not in {g.key for g, _ in picks}
            if lang != "ru":
                assert all(g.key not in club._RUSSIAN for g, _ in picks)
                if source in club._RUSSIAN:
                    continue
            game, reason = picks[0]
            assert club._FAMILY[game.key] & club._FAMILY[source]
            assert loc.title(GAMES[source]) in reason
        # Completed catalog still produces a useful shortlist.
        complete = club._recommend(["removed"], dict.fromkeys(GAMES, 3), ["removed"], DAY)
        assert len({g.key for g, _ in complete}) == 3
        assert check(club._suggestions(complete))


@pytest.mark.parametrize("lang", loc.LANGUAGES)
async def test_empty_rivals_and_new_player(sql, lang):
    with loc.using(lang):
        profile = {"uid": VIEWER, "page": "rivals", "fav": []}
        card = await club.screen(sql, profile, "bot")
        assert check(card) == {"p:back"}
        assert card.keyboard.inline_keyboard[0][0].switch_inline_query == ""
        profile["page"] = "suggestions"
        picks = await club.screen(sql, profile, "bot")
        assert len([s for s in check(picks) if s.endswith("/suggestions")]) == 3


async def record(sql, peer, n, game, result):
    await sql.execute(
        """INSERT INTO match_history (match_id,version,game,player_a,player_b,result,played_at)
        VALUES ($1,1,$2,$3,$4,$5,now())""",
        f"round{n}",
        game,
        VIEWER,
        peer,
        result,
    )


async def test_actual_personalization(sql):
    await record(sql, RIVAL, 1, "chess", 0)
    await sql.execute("INSERT INTO scores VALUES ($1,'ttt',5,1,1),($1,'chess',1,1,0)", VIEWER)
    with loc.using("en"):
        profile = {"page": "suggestions", "uid": VIEWER, "fav": ["fleet"]}
        picks = await club.screen(sql, profile, "bot")
        keys = check(picks)
        assert "favorite, Fleet Duel" in picks.text
        assert "Chess, which you played recently" in picks.text
        assert not any(s.split(".")[-1].split("/")[0] in {"ttt", "fleet", "chess"} for s in keys)
        assert "Tic-Tac-Toe" in picks.text


async def test_rival_invitations_are_bound_to_both_people(sql):
    await record(sql, RIVAL, 1, "radio", 3)
    await record(sql, RIVAL, 2, "ttt", 1)
    await record(sql, RIVAL, 3, "ttt", 2)
    await record(sql, RIVAL, 4, "radio", 4)
    await sql.execute("INSERT INTO player_names VALUES($1,'A & <B>',now())", RIVAL)
    await sql.execute(
        "INSERT INTO bot_users(uid,name,telegram_lang) VALUES($1,'A','en'), ($2,'B','ru')", RIVAL, VIEWER
    )
    for n in range(5, 10):
        await record(sql, OTHER + n, n, "ttt", 0)
    profile = {"uid": VIEWER, "page": "rivals"}
    with loc.using("en"):
        card = await club.screen(sql, profile, "bot")
        keys = check(card)
        assert (
            "p:rivals.1" not in keys
            and card.keyboard.inline_keyboard[0][0].switch_inline_query_current_chat == "#rivals "
        )
        assert "A &amp; &lt;B&gt;" in card.text and "A & <B>" not in card.text
        assert "You won 0  ·  Lost 1  ·  Draws 1" in card.text and "Co-op wins 1/2" in card.text
        assert str(RIVAL) not in card.text + str(card.keyboard)
        assert len(card.keyboard.inline_keyboard) == 4
        first, chat = [row[0] for row in card.keyboard.inline_keyboard[1:3]]
        assert first.text.endswith("1") and chat.text.endswith("1")
        token = first.callback_data.removeprefix("p:challenge.")
        assert re.fullmatch("[a-f0-9]{16}", token)
        assert chat.switch_inline_query == f"vs {token} "
        assert await club.opponent(sql, VIEWER, token) == RIVAL
        for stranger in (RIVAL, OTHER, OTHER + 6):
            assert await club.opponent(sql, stranger, token) is None
        for wrong in ("", "!", "1' or true", "0" * 16, token + "x"):
            assert await club.opponent(sql, VIEWER, wrong) is None
        page = await club.screen(sql, dict(profile, page="rivals.1"), "bot")
        keys2 = check(page)
        assert first.callback_data not in keys2 and "p:back" in keys2
        stale = await club.screen(sql, dict(profile, page="rivals.999"), "bot")
        assert check(stale) == keys
        await sql.execute("UPDATE bot_users SET blocked=true WHERE uid=$1", RIVAL)
        assert await club.opponent(sql, VIEWER, token) is None
        refreshed = await club.screen(sql, profile, "bot")
        assert first.callback_data not in check(refreshed)


async def test_reserved_challenge_through_real_inline_handlers(sql):
    from types import SimpleNamespace

    from app.model import Invalid
    from app.play import service

    await record(sql, RIVAL, 1, "ttt", 0)
    profile = {"uid": VIEWER, "page": "rivals"}
    rivals = await club.screen(sql, profile, "bot")
    query = rivals.keyboard.inline_keyboard[2][0].switch_inline_query + "ttt"
    owner = SimpleNamespace(id=VIEWER, first_name="A")
    other = SimpleNamespace(id=OTHER, first_name="B")
    rival = SimpleNamespace(id=RIVAL, first_name="C")
    forbidden = await service.inline(sql, SimpleNamespace(from_user=other, query=query), {})
    assert not any(row.id.startswith("j:") for row in forbidden)
    (offer,) = await service.inline(sql, SimpleNamespace(from_user=owner, query=query), {})
    assert offer.id.endswith(":ttt")
    async with sql.acquire() as conn, conn.transaction():
        await service.invite(conn, "friend-card", offer.id, owner)
        with pytest.raises(Invalid):
            await service.invite(conn, "friend-card", offer.id, other, "chat")
        await service.invite(conn, "friend-card", offer.id, rival, "chat")
    users = await sql.fetchval("SELECT users FROM matches WHERE inline_id='friend-card'")
    assert users == [VIEWER, RIVAL]
