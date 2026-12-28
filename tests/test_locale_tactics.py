"""Offline contract and privacy checks for both non-Russian tactical interfaces."""

import ast
import inspect
import re
from copy import deepcopy
from random import Random

import pytest

from app.games.duels import common
from app.games.tactics import GAMES, fake, ferry, field, fifth, fleet, mines, personal, radio
from app.locales.tactics import COPY, translate
from app.model import Invalid

LANGS = ("en", "zh")
RUSSIAN_PROSE = re.compile("[а-яё]")
COORD = re.compile("[А-Е][1-6]")


def _units(text):
    return len(text.replace("①", "🦊").replace("②", "🐼").encode("utf-16-le")) // 2


def _check(key, text, limit=512):
    for lang in LANGS:
        localized = translate(key, text, lang)
        assert not RUSSIAN_PROSE.search(localized), (key, lang, text)
        assert _units(localized) <= limit, (key, lang, localized)
        assert text.count("\n") == localized.count("\n")
        assert COORD.findall(localized) == COORD.findall(text)
        for seat in ("①", "②"):
            assert text.count(seat) == localized.count(seat)
        assert translate(key, text, "ru") == text
        if key != "ferry" and not RUSSIAN_PROSE.search(text):
            assert localized == text


def _screen(game, state):
    before = deepcopy(state)
    view = game.view(state)
    _check(game.key, view.status)
    for line in view.lines:
        _check(game.key, line, 80)
    for label in {v for row in view.grid for v in row}:
        _check(game.key, label, 24)
    for label, key in {pair for row in view.rows for pair in row}:
        _check(game.key, label, 32)
        if key.startswith("?"):
            for slot in (0, 1):
                _check(game.key, game.secret(state, slot, key), 190)
    if "result" not in state:
        for slot in (0, 1):
            _check(game.key, personal.hint(game, state, slot), 220)
            chart = {"radio": personal.radar_view, "mines": personal.mine_view, "fleet": fleet.defense}
            if game.key in chart:
                for line in chart[game.key](state, slot).lines:
                    _check(game.key, line, 80)
    assert state == before
    return [a for row in view.rows for _, a in row if not a.startswith("?") and a != "-"]


def test_all_tactical_catalogues_and_fallbacks():
    assert set(COPY) == {g.key for g in GAMES}
    for game in GAMES:
        assert set(COPY[game.key]) == set(LANGS)
        for lang, (title, summary, rules, example) in COPY[game.key].items():
            assert title and _units(title) <= 32
            assert summary and _units(summary) <= 70
            assert rules and _units(rules) <= 450
            assert example and _units(example) <= 180
            for text in (title, summary, rules, example):
                assert not RUSSIAN_PROSE.search(text)
                assert bool(re.search("[一-鿿]", text)) == (lang == "zh")
            for source, translation in zip(
                (game.title, game.summary, game.rules), (title, summary, rules), strict=True
            ):
                assert translate(game.key, source, lang) == translation
            for unknown in ("", "🐦", "?", "А1 Б2", "Пользовательский текст", "c10", "!give"):
                assert translate(game.key, unknown, lang) == unknown
    assert translate("other", "Флажок", "en") == "Флажок"
    assert translate("mines", "Флажок", "fr") == "Флажок"


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_all_stages_through_playable_buttons(game):
    rng = Random(221)
    for _ in range(3):
        state = game.new()
        for _ in range(90):
            choices = _screen(game, state)
            if "result" in state:
                assert not choices
                break
            if state.get("lied") and "lie" in choices:
                choices.remove("lie")
            if "back" in choices:
                choices.remove("back")
            actor = state["turn"] if "turn" in state else state["pending"].index(None)
            game.play(state, actor, rng.choice(choices))
        else:
            pytest.fail(f"No final board for {game.key}")


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_every_literal_engine_error_is_localized(game):
    for module in (inspect.getmodule(game.play), field, common, personal):
        tree = ast.parse(inspect.getsource(module))
        for item in ast.walk(tree):
            if isinstance(item, ast.Raise) and isinstance(item.exc, ast.Call):
                message = item.exc.args[0]
                if isinstance(message, ast.Constant):
                    _check(game.key, message.value, 190)
    with pytest.raises(Invalid) as caught:
        game.play(game.new(), 2, "c0")
    _check(game.key, str(caught.value), 190)


@pytest.mark.parametrize("lang", LANGS)
def test_headlines_do_not_leak_before_a_choice(lang):
    for index, card in enumerate(fake.CARDS):
        for claim in ("fact", "fake"):
            s = fake.new()
            s["cards"] = [index, *[i for i in range(9) if i != index][:7]]
            prompt, fact, bluff, why = [translate("fake", line, lang) for line in card]
            assert not RUSSIAN_PROSE.search(prompt + fact + bluff + why)
            assert fact != bluff
            public = translate("fake", fake.view(s).status, lang)
            author = translate("fake", fake.secret(s, 0, "?cards"), lang)
            checker = translate("fake", fake.secret(s, 1, "?cards"), lang)
            assert prompt in public and fact in author and bluff in author
            assert why not in public + author + checker
            assert fact not in public + checker and bluff not in public + checker
            fake.play(s, 0, claim)
            published = translate("fake", fake.view(s).status, lang)
            assert (fact if claim == "fact" else bluff) in published and why not in published
            assert (bluff if claim == "fact" else fact) not in published
            fake.play(s, 1, "yes2")
            assert why in translate("fake", fake.view(s).status, lang)


def test_currents_never_expose_mines_and_mines_never_expose_currents():
    s = radio.new()
    for pos in range(36):
        for dest in [None, *radio.NEIGHBORS[pos].values()]:
            s.update(pos=pos, course=dest, turn=int(dest is not None))
            for seat in (0, 1):
                report = radio.secret(s, seat, "?radar")
                _check("radio", report, 190)
                _check("radio", personal.hint(radio.GAME, s, seat), 220)
                other = s | ({"drift": []} if seat == 0 else {"mines": []})
                assert report == radio.secret(other, seat, "?radar")
                if dest is not None:
                    for lang in LANGS:
                        first = translate("radio", report, lang).splitlines()[0]
                        assert field.address(dest, 6) in first
                        assert translate("radio", personal.hint(radio.GAME, s, seat), lang).startswith(
                            first
                        )
    for outcome in ("drift", "anchor", "back"):
        state = radio.new() | {"mines": [18, 1, 2, 3, 4, 8, 20], "fuel": 1}
        state["drift"][24] = 18
        radio.play(state, 0, "n")
        radio.play(state, 1, outcome)
        _screen(radio.GAME, state)
    state = radio.new() | {"pos": 4, "power": 0, "fuel": 1}
    radio.play(state, 0, "e")
    _screen(radio.GAME, state)
    radio.play(state, 1, "drift")
    _screen(radio.GAME, state)


def test_mines_flags_and_conditional_explanations_stay_private():
    _check("mines", mines.PRIVATE_RULES, 450)
    s = mines.new() | {"allow_private": True}
    _screen(mines.GAME, s)
    mines.play(s, 0, "private")
    _screen(mines.GAME, s)
    s.update(open=[0], mines=[1, 8, 15, 20, 25, 30])
    mines.play(s, 0, "flag")
    _screen(mines.GAME, s)
    mines.play(s, 0, "c1")
    _screen(mines.GAME, s)
    other = s | {"private_flags": [[6], []]}
    for lang in LANGS:
        for pos in range(36):
            _check("mines", mines.explain(s, pos, 0), 195)
            assert translate("mines", mines.explain(s, pos, 1), lang) == translate(
                "mines", mines.explain(other, pos, 1), lang
            )
        assert "🚩 Б1" in translate("mines", mines.explain(s, 0, 0), lang)
        assert "🚩" not in translate("mines", mines.explain(s, 0, 1), lang)
        assert translate("mines", mines.secret(s, 1, "?flags"), lang) == translate(
            "mines", mines.secret(other, 1, "?flags"), lang
        )
    for pos in s["mines"]:
        mines.play(s, s["turn"], f"c{pos}")
    assert s["flag_bonus"] == [1, 0]
    _screen(mines.GAME, s)


def test_mines_all_local_deductions_fit_an_alert():
    near = sorted(mines.NEIGHBORS[14])
    for exploded in range(6):
        for hidden in range(9 - exploded):
            for remaining in range(min(hidden, 6 - exploded) + 1):
                bombs = near[:exploded] + (near[-remaining:] if remaining else [])
                for flags in range(min(6, hidden) + 1):
                    s = mines.new() | {
                        "open": [14, *near[: 8 - hidden]],
                        "mines": bombs,
                        "flags": near[8 - hidden :][:flags],
                    }
                    _check("mines", mines.explain(s, 14, 0), 195)


def test_fifth_clues_keep_original_puzzle_letters_and_ferries_match_buttons():
    for lang in LANGS:
        for theme, words in fifth.THEMES.items():
            assert translate("fifth", theme, lang) != theme
            for word in words:
                assert translate("fifth", word, lang) == word
        state = fifth.new()
        for row in state["ballots"][:3]:
            best = max(range(3), key=lambda i: len(set(row[i]).intersection(state["target"])))
            for seat in (0, 1):
                fifth.play(state, seat, str(best))
            _screen(fifth.GAME, state)
        for seat in (0, 1):
            fifth.play(state, seat, str(state["ballots"][3].index(state["target"])))
        assert state["target"] in translate("fifth", fifth.view(state).status, lang)
        f = ferry.new() | {"space": [2, 3, 5]}
        initial = ferry.view(f)
        for row, name in enumerate("ABC"):
            assert translate("ferry", initial.grid[row][0], lang) == name
            for button, _ in initial.rows[row]:
                assert translate("ferry", button, lang).startswith(name)
        for actor in (1, 0):
            ferry.play(f, actor, "b12")
            _screen(ferry.GAME, f)
        assert not re.search("[А-Яа-я]", translate("ferry", ferry.view(f).status, lang))
