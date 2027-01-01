"""Profile navigation and lifetime/history queries on an isolated local PostgreSQL schema."""

import asyncio
import re
from datetime import UTC, datetime, timedelta
from html import unescape
from io import BytesIO

from PIL import Image

from app import db
from app.catalog import GAMES
from app.club import stats

ME = 310000001
OTHER = 420000002
DAY = datetime(2026, 1, 1, 10, 30, tzinfo=UTC)


async def finish(pool, n, game, result, opponent=OTHER, name="Саша", *, swap=False, retired=None):
    """Use the actual score writer. Index n fixes chronology independently of CPU speed."""
    users = [ME, opponent]
    names = ["Марк", name]
    if swap:
        users.reverse()
        names.reverse()
    mid = f"round{n}"
    state = {"result": result, "_step": n}
    if retired is not None:
        state["_retired"] = retired
    entry = {
        "id": mid,
        "version": 0,
        "inline_id": mid,
        "game": game,
        "users": users,
        "names": names,
        "state": state,
    }
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute(
            """
            INSERT INTO matches(id,game,users,names,state,inline_id)
            VALUES($1,$2,$3,$4,'{}',$1)
            """,
            mid,
            game,
            users,
            names,
        )
        await db.persist(conn, entry, score=True)
        await conn.execute(
            "UPDATE match_history SET played_at=$1 WHERE match_id=$2", DAY + timedelta(hours=n), mid
        )


def labels(card):
    return [button for row in card.keyboard.inline_keyboard for button in row]


def check(card):
    assert card.cache_key is None
    with Image.open(BytesIO(card.image)) as image:
        assert image.format == "JPEG" and image.size == (960, 448)
        image.verify()
    assert len(card.text.encode("utf-16-le")) <= 2048
    assert card.text.count("<b>") == card.text.count("</b>")
    assert len(card.keyboard.inline_keyboard) <= 4
    assert all(0 < len(row) <= 8 for row in card.keyboard.inline_keyboard)
    assert [b.callback_data for b in card.keyboard.inline_keyboard[-1]] == ["p:back"]
    assert not any(b.text in ("‹", "›") for b in labels(card))
    for b in labels(card):
        if b.callback_data:
            assert len(b.callback_data.encode()) <= 64
            if b.callback_data.startswith("p:stats"):
                assert re.fullmatch(r"p:stats(?:\.[a-z0-9.]{1,40})?", b.callback_data)
    return unescape(re.sub(r"<[^>]*>", "", card.text))


def links(card):
    return [b.callback_data[2:] for b in labels(card) if (b.callback_data or "").startswith("p:")]


async def test_empty_training_and_unknown_pages(sql):
    await finish(sql, 1, "ttt", 0, opponent=0, name="Бот")
    for page in (
        "stats",
        "stats.unknown",
        "stats.recent.0",
        "stats.games.0",
        "stats.people.0",
        "stats.pair.1111111111111111.0",
        "stats.recent." + "9" * 32,
    ):
        card = await stats.profile(sql, ME, page)
        check(card)
        assert "Саша" not in card.text
        if page == "stats":
            assert "первую партию" in card.text
            assert any(b.switch_inline_query_current_chat == "#каталог " for b in labels(card))


async def test_profile_mixed_outcomes_both_seats_and_latest_name(sql):
    # In order from oldest to newest: win, win, win, draw, loss, loss, win, win.
    await finish(sql, 1, "ttt", 0)
    await finish(sql, 2, "ttt", 1, swap=True)
    await finish(sql, 3, "clues", 3, swap=True)
    await finish(sql, 4, "ttt", 2)
    await finish(sql, 5, "wave", 4, retired=1)
    await finish(sql, 6, "ttt", 0, swap=True, retired=1)
    await finish(sql, 7, "keys", 3, OTHER + 1, "Лена")
    await finish(sql, 8, "ttt", 0, name="<Андрей>&")
    overview = await stats.profile(sql, ME)
    text = check(overview)
    assert "Победы 5" in text and "Поражения 2" in text and "Ничьи 1" in text
    assert "общих побед 2 из 3" in text and "побед 3 из 5" in text
    assert "Сейчас  2" in text and "Рекорд  3" in text
    assert "Крестики-нолики" in text and "встреч 7" in text
    assert "&lt;Андрей&gt;&amp;" in overview.text and "Саша" not in text
    assert {"#история ", "#результаты ", "#встречи "} <= {
        b.switch_inline_query_current_chat for b in labels(overview)
    }

    people = await stats.profile(sql, ME, "stats.people.0")
    check(people)
    assert labels(people)[1].text == "1"
    assert "1. <b>&lt;Андрей&gt;&amp;</b>  ·  4 / 7" in people.text
    pair_link = links(people)[0]
    assert str(OTHER) not in pair_link
    detail = await stats.profile(sql, ME, pair_link)
    detail_text = check(detail)
    assert "общих побед 1 из 2" in detail_text
    assert "Всего партий  7" in detail_text
    assert "Сейчас  1" in detail_text and "Лена" not in detail_text
    assert "back" in links(detail)
    # Cross-account navigation, including the other seat, cannot reuse an opaque pair link.
    stranger = await stats.profile(sql, ME + 7, pair_link)
    assert "Андрей" not in check(stranger)
    assert pair_link not in links(stranger)
    game = await stats.profile(sql, ME, "stats.game.ttt.0")
    game_text = check(game)
    assert "Всего партий  5" in game_text and "Победы 3" in game_text
    assert "Сейчас  1" in game_text and "Рекорд  2" in game_text
    assert "Общая победа" not in game_text and "Лена" not in game_text
    assert any(b.switch_inline_query == "ttt" for b in labels(game))

    history = await stats.profile(sql, ME, "stats.recent.0")
    timeline = check(history)
    assert timeline.index("21:30") < timeline.index("20:30") < timeline.index("19:30")
    assert "Общая победа" in timeline and "Общее поражение" in timeline
    assert labels(history)[0].switch_inline_query_current_chat == "#история "
    older = await stats.profile(sql, ME, "stats.recent.1")
    assert "Ничья" in check(older) and "21:30" not in older.text


async def test_draw_resets_run_old_totals_and_replays(sql):
    await finish(sql, 1, "rps", 0)
    await finish(sql, 2, "rps", 1, swap=True)
    await finish(sql, 3, "rps", 2)
    # Prehistory counts are included once. Games tied on date are ordered by version.
    await sql.execute("UPDATE scores SET played=played+12,wins=wins+3 WHERE uid=$1", ME)
    await sql.execute(
        "UPDATE match_history SET match_id='card',played_at=$1,version=right(match_id,1)::int", DAY
    )
    text = check(await stats.profile(sql, ME))
    assert "Всего партий  15" in text and "Победы 5" in text
    assert "Сейчас  0" in text and "Рекорд  2" in text
    assert "3 из 15" in text
    recent = check(await stats.profile(sql, ME, "stats.recent.0"))
    assert recent.index("Ничья") < recent.index("Победа")
    await sql.execute("DELETE FROM match_history")
    old = check(await stats.profile(sql, ME))
    assert "Всего партий  15" in old and "Рекорд" not in old
    assert "Саша" not in old


async def test_lists_page_navigation_and_escaped_history_budget(sql):
    for n, key in enumerate(list(GAMES)[:9]):
        await finish(sql, n, key, 1, OTHER + n, "'" * 19, retired=0)
    for n in range(9, 13):
        await finish(sql, n, "rps", 1, OTHER, "'" * 19, retired=0)
    pages = ("stats.games.0", "stats.people.0", "stats.recent.0", "stats.game.rps.0")
    screens = await asyncio.gather(*(stats.profile(sql, ME, p) for p in pages))
    for screen in screens:
        check(screen)
    for section in ("games", "people"):
        second = await stats.profile(sql, ME, f"stats.{section}.999999")
        check(second)
        assert labels(second)[0].switch_inline_query_current_chat in {"#результаты ", "#встречи "}
        target = links(second)[0]
        assert target.endswith(".1")
        back = await stats.profile(sql, ME, target)
        check(back)
        assert links(back)[-1] == "back"
    assert "&apos;" not in screens[2].text
    assert "&#x27;" in screens[2].text


async def test_stable_meeting_links_when_rank_changes(sql):
    await finish(sql, 1, "twenty", 1, OTHER, "Дана")
    old = links(await stats.profile(sql, ME, "stats.people.0"))[0]
    await finish(sql, 2, "rps", 0, OTHER + 1, "Мирон")
    await finish(sql, 3, "rps", 0, OTHER + 1, "Мирон")
    current = await stats.profile(sql, ME, "stats.people.0")
    assert old == links(current)[1]
    detail = check(await stats.profile(sql, ME, old))
    assert "Дана" in detail and "Мирон" not in detail
    assert "Поражения 1" in detail and "Рекорд  0" in detail
