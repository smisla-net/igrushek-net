"""Check what each player can infer from the live controls, recaps and personal cards."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import db
from app.games.tactics import (
    capture,
    courier,
    dig,
    fake,
    ferry,
    fifth,
    fleet,
    mines,
    personal,
    radio,
    stars,
    trail,
)
from app.model import Invalid
from app.play import personal as cards
from app.play import service, ui


def test_dig_needs_one_joint_pick_per_remaining_day():
    s = dig.new() | {"tombs": [0, 3, 12], "survey": [1, 2, 5, 6], "rounds": 4}
    for spot in ("c0", "c12"):
        assert "одну точку" in dig.view(s).status
        for seat in (0, 1):
            assert "одну точку" in personal.hint(dig.GAME, s, seat)
            assert "одну точку" in dig.secret(s, seat, "?pick")
            dig.play(s, seat, spot)
    assert s["result"] == 3 and s["opened"] == [0, 12]
    assert all("вдвоём" not in line for line in dig.view(s).lines)


def test_dig_ends_if_no_possible_remaining_pair_of_moves_can_win():
    s = dig.new() | {"tombs": [0, 3, 12]}
    for day in range(5):
        for seat in (1, 0):
            dig.play(s, seat, f"c{day + 4}")
    assert s["result"] == 4 and s["rounds"] == 5
    assert not dig.view(s).rows and "последний день" in dig.view(s).status
    with pytest.raises(Invalid):
        dig.play(s, 0, "c0")


def test_courier_orders_revealed_only_after_collision_and_goal_stays_readable():
    s = courier.new() | {"goals": [0, 24]}
    courier.play(s, 0, "e")
    assert "→ 1 · В3" in personal.hint(courier.GAME, s, 0)
    assert "В3" not in courier.view(s).status
    courier.play(s, 1, "w")
    recap = courier.view(s).status
    assert "① → 1 · В3" in recap and "② ← 1 · В3" in recap
    assert "обменялись" in recap and s["goals"] == [24, 0]
    courier.play(s, 0, "ww")
    courier.play(s, 1, "ee")
    courier.play(s, 0, "nn")
    courier.play(s, 1, "ss")
    assert s["pos"] == [0, 24] and s["scores"] == [0, 0]
    assert "🔵 Д5" in courier.view(s).status and "🟠 А1" in courier.view(s).status
    assert courier.view(s).grid[0][0] == "①🟠"
    assert courier.view(s).grid[4][4] == "②🔵"
    s.update(pos=[0, 0], result=1)
    assert courier.view(s).grid[0][0] == "🤝🟠"


def test_ferry_previous_capacity_explains_overload_after_next_boat_arrives(monkeypatch):
    s = ferry.new() | {"space": [2, 3, 5]}
    monkeypatch.setattr(ferry, "_capacity", lambda: [3, 4, 6])
    ferry.play(s, 0, "b12")
    ferry.play(s, 1, "b12")
    current = ferry.view(s)
    assert current.grid[1] == ["Б", "4", "×2"]
    assert "Рейс 1 · перегруз на Б" in current.status
    assert "Пассажиров 4, мест 3" in current.status and "Рейс 2/5" in current.status
    assert s["scores"] == [0, 0]
    ferry.play(s, 0, "b12")
    ferry.play(s, 1, "b12")
    assert s["scores"] == [4, 4] and "перегруз" not in s["last"]


def test_capture_preview_agrees_with_flips_excluding_castle_and_extra_turn():
    s = capture.new()
    s["board"] = [0] * 25
    s["board"][24] = s["board"][14] = 1
    s["board"][19] = s["board"][6] = None
    body = personal.hint(capture.GAME, s, 0)
    assert "Д4" in body and "+2" in body and "Д3" in body and "Д5" not in body
    capture.play(s, 0, "c19")
    assert s["turn"] == 0 and s["board"][24] == 1
    assert "Ходи ещё раз" in capture.view(s).status
    assert "Б2" in personal.hint(capture.GAME, s, 0)


def test_fake_judge_never_sees_previous_verdict_beside_the_new_claim():
    s = fake.new()
    a, b = [fake.CARDS[index] for index in s["cards"][:2]]
    fake.play(s, 0, "fake")
    fake.play(s, 1, "no2")
    recap = fake.view(s).status
    assert "Итог раунда 1 · Подделка" in recap and a.why in recap and b.prompt in recap
    fake.play(s, 1, "fact")
    next_claim = fake.view(s).status
    assert a.why not in next_claim and b.why not in next_claim
    assert b.fact in next_claim and b.fake not in next_claim


def test_trail_compares_two_positions_and_keeps_first_result_during_role_swap():
    s = trail.new()
    trail.play(s, 0, "c2")
    trail.play(s, 1, "n")
    assert "В3 → В2" in trail.view(s).status
    trail.play(s, 0, "lie")
    assert "В3 → В2 · ❄️ холоднее" in trail.view(s).status
    assert "В3 → В2 · холоднее" in personal.hint(trail.GAME, s, 1)
    trail.play(s, 1, "n")
    trail.play(s, 1, "c24")
    status = trail.view(s).status
    assert "В1 за 2 шага" in status and "Д5" not in status
    for step in "ewew":
        trail.play(s, 0, step)
        trail.play(s, 1, "truth")
    assert "Последний шаг" in trail.view(s).status
    assert "последний шаг" in personal.hint(trail.GAME, s, 1)


def test_radio_current_under_boat_is_private_and_last_drift_stays_visible():
    s = radio.new() | {"mines": [18, 2, 7, 8, 15, 27, 34], "power": 0}
    s["drift"][30] = 31
    s["drift"][24] = 18
    assert "Течение под лодкой → Б6" in personal.radar_view(s, 1).lines
    assert "Течение под лодкой → Б6" not in personal.radar_view(s, 0).lines
    assert "Якорей нет" in personal.hint(radio.GAME, s, 1)
    radio.play(s, 0, "n")
    assert "Якорей нет" in radio.view(s).status and "Якорей нет" in radio.secret(s, 1, "?radar")
    assert all(key != "anchor" for row in radio.view(s).rows for _, key in row)
    radio.play(s, 1, "drift")
    assert s["result"] == 4 and "А6 → А5 → А4" in radio.view(s).status


def test_stars_last_edge_pulse_retains_coordinate_and_count():
    s = stars.new() | {"board": stars.FULL ^ 1, "moves": 7, "turn": 1}
    stars.play(s, 1, "c0")
    assert s["board"] == stars.FULL ^ (1 << stars.SIZE)
    result = stars.view(s)
    assert s["result"] == 4 and "А1" in result.status and "звёзд · 1" in result.status


def test_fifth_secret_letters_require_a_probe_and_final_disagreement_is_explained():
    s = fifth.new()
    for ballot in s["ballots"][:3]:
        choice = max(range(3), key=lambda i: len(set(ballot[i]).intersection(s["target"])))
        for seat in (0, 1):
            fifth.play(s, seat, str(choice))
        assert "по алфавиту" in fifth.view(s).status
    assert "обе личные подсказки" in fifth.view(s).status
    correct = s["ballots"][3].index(s["target"])
    fifth.play(s, 0, str(correct))
    fifth.play(s, 1, str((correct + 1) % 3))
    assert s["result"] == 4 and "разные слова" in fifth.view(s).status


def test_mines_limit_reduces_to_leave_one_playable_point():
    s = mines.new() | {"open": list(range(33)), "mines": [0, 1, 2, 3, 4, 35]}
    for cell in ("c34", "c35"):
        mines.play(s, 0, "flag")
        mines.play(s, 0, cell)
    view = mines.view(s)
    assert "2/2" in view.lines[-1] and "снять" in view.status
    assert "Лимит" in personal.hint(mines.GAME, s, 0)
    assert [a for row in view.rows for _, a in row if a.startswith("c")] == ["c33"]


def test_fleet_distinguishes_excluded_water_from_a_playable_point_and_turn_switch():
    s = fleet.new()
    s["ships"][1] = [[0, 1, 2], [16, 17], [30]]
    fleet.play(s, 0, "c0")
    view = fleet.view(s)
    assert "Пустые клетки исключены" in view.status
    assert view.grid[1][1] == "" and view.grid[0][1] == "·"
    assert "А1×" in personal.hint(fleet.GAME, s, 1)
    fleet.play(s, 0, "c6")
    assert "выстрелы ②" in fleet.view(s).status
    assert "промаха" in personal.hint(fleet.GAME, s, 0)


def test_fleet_current_layer_and_last_shot_are_distinct_through_the_final():
    s = fleet.new()
    s["ships"][0] = s["ships"][1] = [[0, 1, 2], [16, 17], [30]]
    assert "Выстрелы ① по флоту ②" in fleet.view(s).lines
    fleet.play(s, 0, "c3")
    v = fleet.view(s)
    assert "① Г1 · 🔹 мимо" in v.status and "выстрелы ② по флоту ①" in v.status
    assert v.grid[0][3] == "·" and fleet.defense(s, 1).grid[0][3] == "🔹"
    assert "① Г1 · 🔹 мимо" in personal.hint(fleet.GAME, s, 0)
    for pos in (0, 1, 2, 16, 17, 30):
        fleet.play(s, 1, f"c{pos}")
        v = fleet.view(s)
        assert "Выстрелы ② по флоту ①" in v.lines and s["log"] in v.lines
        assert len(v.lines) <= 4 and s["log"] in v.status
    assert s["result"] == 1 and "② А6" in v.status and "последний корабль" in v.status


@pytest.mark.parametrize("power", [0, 1])
def test_radar_leads_with_the_course_and_only_the_readers_hazard_layer(power):
    s = radio.new() | {"power": power, "mines": [24, 3, 14, 10, 16, 17, 18]}
    s["drift"][24] = 25
    radio.play(s, 0, "n")
    for seat in (0, 1):
        report = radio.secret(s, seat, "?radar")
        top = report.splitlines()[0]
        assert personal.hint(radio.GAME, s, seat).startswith(top)
        assert personal.radar_view(s, seat).lines[0] == top
        assert "А5" in top and len(report.encode("utf-16-le")) <= 380
        if seat:
            assert "А5 → Б5" in top and "мина" not in top
            assert ("Якорь · А5" if power else "Якорей нет") in top
            other = s | {"mines": []}
        else:
            assert "мина" in top and "Б5" not in top
            other = s | {"drift": []}
        assert radio.secret(other, seat, "?radar") == report
        assert personal.radar_view(other, seat) == personal.radar_view(s, seat)
        assert personal.hint(radio.GAME, other, seat) == personal.hint(radio.GAME, s, seat)
    assert radio.view(s) == radio.view(s | {"mines": [], "drift": []})


def _mine_pair():
    return {
        "id": "ab" * 6,
        "game": "mines",
        "version": 1,
        "users": [11, 12],
        "names": ["Дана", "Лев"],
        "state": service.new_round(mines.GAME, 11),
        "inline_id": "inline",
        "replay": None,
    }


def _actions(s):
    return {key for row in mines.view(s).rows for _, key in row}


def test_private_flag_variant_is_optional_and_unavailable_outside_a_new_duel():
    for s in [
        mines.new(),
        service.new_round(mines.GAME, 11, True),
        service.new_round(mines.GAME, 11, training=True),
    ]:
        assert "private" not in _actions(s)
        with pytest.raises(Invalid):
            mines.play(s, 0, "private")
    m = _mine_pair()
    s = m["state"]
    assert service.match_rules(m) == mines.GAME.rules and "private" in _actions(s)
    mines.play(s, 0, "flag")
    mines.play(s, 0, "c1")
    assert "private" not in _actions(s) and s["flags"] == [1]
    mines.play(s, 0, "c0")
    with pytest.raises(Invalid):
        mines.play(s, 1, "private")
    assert not mines.is_private(s)


def test_minimum_and_maximum_private_forecasts_and_no_retroactive_choice():
    m = _mine_pair()
    s = m["state"]
    mines.play(s, 0, "private")
    assert service.match_rules(m) == mines.PRIVATE_RULES and len(mines.PRIVATE_RULES) <= 450
    for key in ("flag", "private"):
        with pytest.raises(Invalid):
            mines.play(s, 0, key)
    s.update(open=[0], mines=[1, 7, 18, 22, 30, 31], private_flags=[[1, 2, 3, 4, 5], []])
    mines.play(s, 0, "flag")
    pristine = deepcopy(s)
    for action in ("c1", "c0", "c36", "flag"):
        with pytest.raises(Invalid):
            mines.play(s, 0, action)
        assert s == pristine
    mines.play(s, 0, "cancel")
    mines.play(s, 0, "flag")
    mines.play(s, 0, "c7")
    assert "flag" not in _actions(s)
    with pytest.raises(Invalid):
        mines.play(s, 0, "flag")
    mines.play(s, 0, "c1")
    mines.play(s, 1, "c7")
    assert "flag" not in _actions(s) and "Б1✓" in mines.secret(s, 0, "?flags")
    assert s["scores"] == [-2, -2]
    assert "Б1✓" not in mines.secret(s, 1, "?flags")


@pytest.mark.parametrize("prediction,bonus,winner", [(1, 1, 0), (0, -1, 2)])
def test_private_prediction_bonus_only_at_the_finish_and_then_erased(prediction, bonus, winner):
    s = _mine_pair()["state"]
    mines.play(s, 0, "private")
    s.update(open=list(range(2, 31)), mines=[1, 31, 32, 33, 34, 35])
    mines.play(s, 0, "flag")
    mines.play(s, 0, f"c{prediction}")
    assert s["scores"] == [0, 0] and s["turn"] == 0
    assert {"c0", "c1"} <= _actions(s)
    with pytest.raises(Invalid):
        mines.play(s, 0, "flag")
    mines.play(s, 0, "c0")
    assert s["flag_bonus"] == [bonus, 0] and s["result"] == winner
    assert "private_flags" not in s and "За прогнозы" in mines.view(s).status
    assert s["scores"] == [1 + bonus, 0]
    before = deepcopy(s)
    with pytest.raises(Invalid):
        mines.play(s, 0, "c0")
    assert before == s


def test_private_flags_cannot_block_flood_or_disclose_hidden_cells():
    s = _mine_pair()["state"]
    mines.play(s, 0, "private")
    s.update(open=[24], mines=[30, 31, 32, 33, 34, 35])
    mines.play(s, 0, "flag")
    mines.play(s, 0, "c7")
    other = s | {"mines": [7, 31, 32, 33, 34, 35]}
    assert mines.secret(s, 0, "?flags") == mines.secret(other, 0, "?flags")
    mines.play(s, 0, "c0")
    assert s["result"] == 2 and 7 in s["open"]
    assert "открыто клеток · 29" in mines.view(s).status and "За весь ход +1" in s["log"]
    assert s["flag_bonus"] == [-1, 0]


def test_mines_shared_assumptions_do_not_replace_proven_information():
    s = mines.new() | {"open": [0], "mines": [1, 8, 15, 20, 25, 30], "flags": [1]}
    clue = mines.explain(s, 0, 1)
    assert "🚩 Б1" in clue and "Если 🚩 верны, остальные безопасны" in clue
    assert clue == mines.explain(s | {"mines": [6, 8, 15, 20, 25, 30]}, 0, 1)
    assert "лишние" in mines.explain(s | {"flags": [1, 6]}, 0, 0)
    assert "без риска" in mines.explain(s | {"open": [0, 1], "flags": [6]}, 0, 0)


async def test_callbacks_private_predictions_have_matching_public_output_and_reject_replay(monkeypatch):
    async def persist(conn, m, *args, pending=None):
        assert pending is None
        m["version"] += 1

    monkeypatch.setattr(db, "persist", persist)
    monkeypatch.setattr(mines.RNG, "sample", lambda *_: [1, 8, 15, 20, 25, 30])
    conn = AsyncMock()
    first, second = SimpleNamespace(id=11), SimpleNamespace(id=12)
    match = _mine_pair()

    async def press(m, user, action):
        return await service.move(conn, m, user, m["version"], action)

    await press(match, first, "private")
    assert match["state"]["_step"] == 0
    await press(match, first, "c0")
    await press(match, second, "flag")
    assert match["state"]["_step"] == 1
    left, right = deepcopy(match), deepcopy(match)
    assert await press(left, second, "c1") == await press(right, second, "c6")
    assert left["version"] == right["version"]
    assert left["state"]["_step"] == right["state"]["_step"] == 1
    assert ui.match_screen(left, "DemoBot") == ui.match_screen(right, "DemoBot")
    assert cards.screen(left, 11) == cards.screen(right, 11)
    assert cards.screen(left, 12).image != cards.screen(right, 12).image
    assert await press(left, first, "!cell0") == await press(right, first, "!cell0")
    assert "🚩 Б1" in (await press(left, second, "!cell0"))[0]
    assert "🚩 А2" in (await press(right, second, "!cell0"))[0]
    assert await press(left, first, "?flags") == await press(right, first, "?flags")
    with pytest.raises(Invalid):
        await press(left, SimpleNamespace(id=55), "?flags")
    with pytest.raises(Invalid):
        await service.move(conn, left, second, match["version"], "c1")
    assert left["state"]["open"] == [0]
    await press(left, second, "!give")
    await press(left, second, "!give")
    assert left["state"]["private_flags"] == [[], []]
    assert "flag_bonus" not in left["state"]


@pytest.mark.parametrize("index", range(len(fake.CARDS)))
def test_every_headline_starts_on_its_own_line(index):
    state = fake.new()
    state["cards"][0] = index
    lines = fake.view(state).status.splitlines()
    assert lines[:2] == ["Раунд 1", fake.CARDS[index].prompt]
    assert max(map(len, lines)) <= 105


@pytest.mark.parametrize("engine", [capture, courier, dig, ferry, fifth, radio, stars, trail])
def test_opening_actions_do_not_merge_with_the_explanation(engine):
    status = engine.view(engine.new()).status.strip()
    assert "\n" in status
    assert max(map(len, status.splitlines())) <= 105


def test_dig_goal_is_not_the_number_of_sites():
    state = dig.new()
    for pos in state["tombs"][:2]:
        for seat in (0, 1):
            dig.play(state, seat, f"c{pos}")
    assert state["result"] == 3
    view = dig.view(state)
    assert "2 из 3" in view.lines[1] and "Цель 2" in view.lines[1]
    assert sum(row.count("🏺") for row in view.grid) == 1


def test_castles_are_visible_on_the_map_and_unplayable():
    start = capture.view(capture.new())
    assert start.grid[0][0] == "🟦🏰"
    assert start.grid[-1][-1] == "🟧🏰"
    assert start.rows[0][0] == ("🟦🏰", "-")
    assert start.rows[-1][-1] == ("🟧🏰", "-")
