"""Two-seat games inside first-to-three series and elimination brackets."""

import itertools
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from app.catalog import GAMES
from app.club import contests
from app.locales import using
from app.model import Invalid
from app.play import players, rooms, service, ui

HOST = 3101
STRANGER = 8972
META = {"id": "abcdefgh1234", "inline_id": "public", "room": "group", "version": 3, "locale": "zh"}


def roster(n):
    animals = ("owl", "bear", "fox", "koala", "mouse", "frog", "dino", "tiger", "lion")
    return [{"uid": HOST + i, "name": "Alex", "animal": k} for i, k in enumerate(animals[:n])]


def card(n=2, kind="party"):
    m = dict(META)
    contests.start(m, kind, roster(n))
    return m


def phase(m):
    return m["state"]["_contest"]


def complete(m, result):
    state = m["state"]
    state["result"] = result
    if result != 2:
        state["_retired"] = 1 - result
    before = deepcopy(m)
    contests.finish(m)
    assert all(m[k] == v for k, v in before.items() if k != "state")
    assert all(m["state"][k] == v for k, v in before["state"].items() if k != "_contest")
    after = deepcopy(m)
    contests.finish(m)
    assert m == after
    # The outbox reloads JSON on each delivery.
    m["state"] = json.loads(json.dumps(m["state"]))


def step(m, uid=HOST):
    planned = phase(m)["next"]
    contests.advance(m, uid)
    assert planned == m["game"]
    assert "result" not in m["state"]
    assert not phase(m)["closed"]
    assert m["state"]["_host"] == HOST and m["state"]["_step"] == 0
    assert all(m[k] == v for k, v in META.items())
    assert m["replay"] is None
    with pytest.raises(Invalid):
        contests.advance(m, uid)


def rendered(m, viewer=None):
    page = contests.decorate(m, ui.match_screen(m), viewer)
    assert page.cache_key is None
    with Image.open(BytesIO(page.image)) as art:
        assert art.width == 960 and art.height > 460
    assert len(page.text.encode("utf-16-le")) <= 2048
    actions = [b.callback_data for row in page.keyboard.inline_keyboard for b in row if b.callback_data]
    assert not any(i.endswith("!again") for i in actions)
    assert all(len(i.encode()) <= 64 for i in actions)
    assert any(i.endswith("!advance") for i in actions) == (
        phase(m)["closed"] and phase(m)["winner"] is None
    )
    return page


@pytest.mark.parametrize(
    "n,kind", [(0, "party"), (1, "party"), (9, "party"), (3, "series"), (2, "other")]
)
def test_invalid_size_or_kind_preserves_lobby(n, kind):
    m = dict(META)
    with pytest.raises(Invalid):
        contests.start(m, kind, roster(n))
    assert m == META


@pytest.mark.parametrize("bad", [{"uid": 0}, {"uid": HOST}, {"animal": "owl"}, {"animal": "unknown"}])
def test_no_bots_or_duplicate_identifiers(bad):
    crew = roster(4)
    crew[1].update(bad)
    with pytest.raises(Invalid):
        contests.start({}, "party", crew)


def test_inline_series_resizes_after_scoreboard_is_added():
    m = card(kind="series")
    full = rooms.render(m)
    compact = rooms.render(m, compact=True)
    assert (full.text, full.keyboard) == (compact.text, compact.keyboard)
    with Image.open(BytesIO(compact.image)) as small, Image.open(BytesIO(full.image)) as original:
        assert small.width == 320
        assert abs(small.height - original.height * small.width / original.width) <= 0.5


def test_series_score_stays_with_player_on_every_seat_change():
    m = card(kind="series")
    order = [HOST, HOST + 1]
    games = set()
    for result, score in [(0, [1, 0]), (0, [1, 1]), (1, [1, 2]), (1, [2, 2]), (0, [3, 2])]:
        assert m["users"] == order
        assert phase(m)["roster"] == roster(2)
        assert m["state"]["_animals"] == [roster(2)[uid - HOST]["animal"] for uid in order]
        assert m["game"] not in games
        games.add(m["game"])
        complete(m, result)
        assert phase(m)["score"] == score
        if max(score) < 3:
            assert phase(m)["winner"] is None
            with pytest.raises(Invalid):
                contests.advance(m, STRANGER)
            step(m, order[1])
            order.reverse()
    assert phase(m)["winner"] == HOST
    with pytest.raises(Invalid):
        contests.advance(m, HOST)


def test_long_series_of_draws_is_bounded_and_rotates_every_game():
    m = card(kind="series")
    deck = []
    for _ in range(40):
        deck.append(m["game"])
        complete(m, 2)
        assert phase(m)["score"] == [0, 0]
        assert phase(m)["winner"] is None
        assert len(json.dumps(phase(m))) < 1024
        step(m)
    assert all(a != b for a, b in itertools.pairwise(deck))
    size = len(contests.GAMES_POOL)
    for i in range(0, len(deck), size):
        assert set(deck[i : i + size]) == set(contests.GAMES_POOL)


@pytest.mark.parametrize("n", range(2, 9))
def test_each_bracket_eliminates_one_player_per_decision(n):
    m = card(n)
    still_in = {p["uid"] for p in roster(n)}
    games = set()
    for i in range(1, n):
        assert len(set(m["users"])) == 2 and set(m["users"]) <= still_in
        assert m["game"] not in games
        games.add(m["game"])
        pair = players.Players.of(m)
        assert pair.names == ["Alex", "Alex"]
        for uid, icon in zip(m["users"], pair.icons, strict=True):
            assert icon == players.ALL_ANIMALS[roster(n)[uid - HOST]["animal"]][0]
        assert f"{i}/{n - 1}" in contests.event_heading(phase(m))
        result = i % 2
        still_in.remove(m["users"][1 - result])
        complete(m, result)
        assert f"{i}/{n - 1}" in contests.event_heading(phase(m))
        assert sum(phase(m)["score"]) == i
        if len(still_in) > 1:
            spectator = next(uid for uid in range(HOST, HOST + n) if uid not in m["users"])
            step(m, spectator)
    assert phase(m)["winner"] == still_in.pop()
    assert len(phase(m)["tree"][-1]) == 1
    with pytest.raises(Invalid):
        contests.advance(m, HOST)


@pytest.mark.parametrize("n", [2, 3, 5, 8])
def test_draw_is_replayed_by_same_pair_even_in_final(n):
    m = card(n)
    for i in range(1, n):
        users = m["users"][:]
        tree = deepcopy(phase(m)["tree"])
        game = m["game"]
        complete(m, 2)
        assert phase(m)["tree"] == tree
        assert f"{i}/{n - 1}" in contests.event_heading(phase(m))
        step(m)
        assert m["users"] == users[::-1] and m["game"] != game
        assert f"{i}/{n - 1}" in contests.event_heading(phase(m))
        complete(m, 1)
        if i < n - 1:
            step(m)
    assert phase(m)["winner"] == users[0]


@pytest.mark.parametrize("lang,word", [("ru", "Серия"), ("en", "First to three"), ("zh", "先赢三局")])
def test_series_cards_in_all_languages(lang, word):
    with using(lang):
        crew = roster(2)
        crew[1]["name"] = "Li & <b>hi</b>"
        m = dict(META)
        contests.start(m, "series", crew)
        assert word in rendered(m).text
        assert "Li &amp; &lt;b&gt;hi&lt;/b&gt;" in rendered(m, HOST + 1).text
        complete(m, 1)
        page = rendered(m)
        assert "0 : 1" in page.text and "🐻" in page.text
        step(m)
        assert phase(m)["seats"] == [1, 0]
        assert rendered(m).text.splitlines()[0] == page.text.splitlines()[0]
        complete(m, 0)
        assert "0 : 2" in rendered(m).text
        step(m)
        complete(m, 1)
        summary = rendered(m)
        assert "0 : 3" in summary.text
        assert page.image != summary.image


@pytest.mark.parametrize("lang,label", [("ru", "Турнир"), ("en", "Tournament"), ("zh", "锦标赛")])
def test_viewer_outside_pair_only_sees_public_bracket(lang, label):
    m = card(5)
    observer = next(uid for uid in range(HOST + 1, HOST + 5) if uid not in m["users"])
    raw = ui.Screen(b"ignore", "PRIVATE", ui.markup([[ui.btn("Hidden", "secret")]]))
    with using(lang):
        page = contests.decorate(m, raw, observer)
        assert label in page.text and "PRIVATE" not in page.text
        assert page.image.startswith(b"\xff\xd8")
        assert not page.keyboard.inline_keyboard
        with pytest.raises(Invalid):
            contests.decorate(m, raw, STRANGER)
        complete(m, 0)
        page = contests.decorate(m, raw, observer)
        buttons = page.keyboard.inline_keyboard
        assert (
            len(buttons) == 1
            and len(buttons[0]) == 1
            and buttons[0][0].callback_data.endswith("!advance")
        )
        assert "PRIVATE" not in page.text
        loser = m["users"][1]
        step(m)
        knocked_out = contests.decorate(m, raw, loser)
        assert "PRIVATE" not in knocked_out.text
        assert not any(
            b.callback_data == "secret" for row in knocked_out.keyboard.inline_keyboard for b in row
        )


@pytest.mark.parametrize("n", [2, 3, 5, 8])
def test_draw_and_render_through_the_entire_bracket(n):
    m = card(n)
    for i in range(1, n):
        live = rendered(m)
        assert any(
            b.callback_data.endswith("!timeout")
            for row in live.keyboard.inline_keyboard
            for b in row
            if b.callback_data
        )
        complete(m, 0)
        done = rendered(m)
        assert live.image != done.image
        if i < n - 1:
            step(m)
    assert "Победа в турнире" in done.text


async def test_server_rejects_forged_advance_and_rematch():
    m = card(3)
    complete(m, 0)
    conn = AsyncMock()
    for user, revision, action in [
        (HOST, 2, "!advance"),
        (STRANGER, 3, "!advance"),
        (HOST, 3, "!again"),
        (HOST, 3, "!pick.0"),
        (HOST, 3, "!offer.ttt"),
    ]:
        with pytest.raises(Invalid):
            await service.move(conn, m, NS(id=user), revision, action)
    conn.execute.assert_not_called()
    conn.fetchval.assert_not_called()


@pytest.mark.parametrize("key,result", [("ttt", 0), ("misere", 1)])
async def test_winning_line_and_next_players_through_service(monkeypatch, key, result):
    async def store(conn, m, score=False, **kw):
        if score:
            contests.finish(m)
        m["version"] += 1

    monkeypatch.setattr(service.db, "persist", store)
    monkeypatch.setattr(contests, "GAMES_POOL", (key,))
    m = card(3)
    observer = next(uid for uid in range(HOST, HOST + 3) if uid not in m["users"])
    winner = m["users"][result]
    for cell in (0, 3, 1, 4, 2):
        state = m["state"]
        actor = NS(id=m["users"][state["turn"]])
        _, action = GAMES[key].view(state).rows[cell // 3][cell % 3]
        await service.move(None, m, actor, m["version"], action)
    assert m["state"]["result"] == result
    assert "Твоя пара следующая" in rendered(m, observer).text
    assert "1/2" in rendered(m).text
    await service.move(None, m, NS(id=observer), m["version"], "!advance")
    assert set(m["users"]) == {winner, observer}
    assert "2/2" in rendered(m).text


@pytest.mark.parametrize("mode", ["turn", "pending"])
def test_timeout_checks_host_elapsed_time_pending_and_revision(monkeypatch, mode):
    m = card(4)
    m["updated"] = datetime.now(UTC)
    state = m["state"]
    state.pop("turn", None)
    state.pop("pending", None)
    if mode == "turn":
        state["turn"] = 1
    else:
        state["pending"] = [None, None]
    with pytest.raises(Invalid):
        contests.timeout(m, HOST)
    m["updated"] -= timedelta(minutes=11)
    if mode == "pending":
        with pytest.raises(Invalid):
            contests.timeout(m, HOST)
        state["pending"][0] = 0
    with pytest.raises(Invalid):
        contests.timeout(m, HOST + 1)
    now = datetime.now(UTC).timestamp()
    monkeypatch.setattr(contests, "time", NS(time=lambda: now))
    warning = contests.timeout(m, HOST)
    assert players.Players.of(m).label(1) in warning
    assert "result" not in state
    now += 16
    assert contests.timeout(m, HOST)
    m["version"] += 1
    assert contests.timeout(m, HOST)
    assert contests.timeout(m, HOST) is None
    assert state["result"] == 0 and state["_retired"] == 1
    contests.finish(m)
    assert sum(phase(m)["score"]) == 1
    with pytest.raises(Invalid):
        contests.timeout(m, HOST)
    contests.advance(m, HOST)
    assert "forfeit" not in phase(m) and "timeout" not in phase(m)


def test_only_bracket_allows_timeout():
    m = card(kind="series")
    with pytest.raises(Invalid):
        contests.timeout(m, HOST)
