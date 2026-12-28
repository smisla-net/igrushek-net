"""Private drafts, cooperative endings and public information boundaries, all offline."""

import json
from copy import deepcopy

import pytest

from app.games.duels import CLUE_GAME, GAMES, KEYS, LETTERS, WAVE
from app.games.duels.lexicon import CLUES, SEEDS, TOPICS
from app.model import Invalid
from app.play import drafts, ui


def _screen(state, version=1):
    return ui.match_screen(
        {
            "id": "examplemid12",
            "game": "wave",
            "version": version,
            "inline_id": "card",
            "names": ["Ира", "Марк"],
            "state": state,
            "replay": None,
        }
    )


def _confirm(state, seat):
    answer, alert = drafts.edit(WAVE, state, seat, "~ok")
    assert not alert
    WAVE.play(state, seat, answer)
    drafts.clear(state, seat)


def test_wave_two_keyboards_same_card_and_reveal():
    # Render JPEG, HTML caption and buttons together. Neither private edit should
    # affect any byte of the public card until a player commits their answer.
    menu = ui.menu({"page": "game.wave", "fav": []}, "DemoBot")
    assert WAVE.rules in menu.text and len(WAVE.rules) <= 195
    s = WAVE.new() | {"pair": ["дождь", "лес"]}
    opening = _screen(s)
    assert "дождь" in opening.text and "лес" in opening.text
    for x, y in zip("ёжик", "ежик", strict=True):
        for seat, char in enumerate((x, y)):
            drafts.edit(WAVE, s, seat, "~" + char)
    assert drafts.edit(WAVE, s, 0, "~show") == ("Ваше слово · ЁЖИК", True)
    assert drafts.edit(WAVE, s, 1, "~show") == ("Ваше слово · ЕЖИК", True)
    assert _screen(s) == opening
    _confirm(s, 1)
    assert s["_drafts"] == ["ёжик", ""]
    pending = _screen(s, 2)
    alternate = deepcopy(s)
    alternate["pending"][1] = "телескоп"
    alternate["_drafts"][0] = "улитка"
    assert _screen(alternate, 2) == pending
    assert "Сейчас выбирает" in pending.text and "Ира" in pending.text and pending.image != opening.image
    for action in ("~дел", "~del", "~ok", "~а"):
        with pytest.raises(Invalid):
            drafts.edit(WAVE, s, 1, action)
    _confirm(s, 0)
    assert s["result"] == 3 and "_drafts" not in s
    final = _screen(s, 3)
    assert "ёжик" in final.text and "ежик" in final.text
    assert final.image != pending.image
    assert all(
        "~" not in (button.callback_data or "")
        for row in final.keyboard.inline_keyboard
        for button in row
    )


def test_wave_old_match_can_recover_forbidden_words_without_revealing_drafts():
    # Persistence snapshot from before the history button existed.
    s = {
        "rounds": 1,
        "used": ["зима", "лёд"],
        "pair": ["сосулька", "иней"],
        "pending": [None, "снегопад"],
        "_drafts": ["сугроб", ""],
        "last": "",
    }
    old = deepcopy(s)
    assert "новой парой" in WAVE.view(s).status
    assert ("Ранее на поле", "?past") in WAVE.view(s).rows[1]
    for p in (0, 1):
        history = WAVE.secret(s, p, "?past")
        assert "лёд" in history and "зима" in history
        assert "снегопад" not in history and "сугроб" not in history
    for word in ("ЛЕД", "ИНЕЙ", "зима", "е", "слово ещё", "слово!", "aбв", "ж" * 21):
        with pytest.raises(Invalid):
            WAVE.play(s, 0, "text:" + word)
    assert s == old
    _confirm(s, 0)
    assert s["pair"] == ["сугроб", "снегопад"]
    assert s["used"] == ["зима", "лёд", "сосулька", "иней"]


def test_wave_full_keyboard_rejects_overflow_and_keeps_invalid_draft_editable():
    s = WAVE.new() | {"pair": ["снег", "река"]}
    for c in "снег":
        drafts.edit(WAVE, s, 0, "~" + c)
    with pytest.raises(Invalid, match="уже было"):
        _confirm(s, 0)
    assert drafts.edit(WAVE, s, 0, "~show")[0].endswith("СНЕГ")
    drafts.edit(WAVE, s, 0, "~clear")
    for _ in range(20):
        drafts.edit(WAVE, s, 0, "~я")
    with pytest.raises(Invalid):
        drafts.edit(WAVE, s, 0, "~л")
    drafts.edit(WAVE, s, 0, "~del")
    drafts.edit(WAVE, s, 0, "~а")
    _confirm(s, 0)
    assert s["pending"] == ["я" * 19 + "а", None]


@pytest.mark.parametrize("last_match", [False, True])
def test_wave_all_seed_pairs_last_attempt_and_history_budget(last_match):
    for seed in SEEDS:
        for first in (0, 1):
            s = WAVE.new() | {"pair": list(seed)}
            for step in range(4):
                if step:
                    assert len(WAVE.secret(s, 0, "?past").encode("utf-16-le")) <= 380
                a = chr(ord("а") + 2 * step) * 20
                b = a.upper() if last_match and step == 3 else chr(ord("б") + 2 * step) * 20
                WAVE.play(s, first, "text:" + a)
                assert a not in str(WAVE.view(s)).lower()
                s = json.loads(json.dumps(s))
                WAVE.play(s, 1 - first, "text:" + b)
            assert s["result"] == (3 if last_match else 4)
            assert not WAVE.view(s).rows
            with pytest.raises(Invalid):
                WAVE.play(s, first, "text:ещё")


def test_all_words_accept_keyboard_alphabet_and_yo_substitution():
    for topic, words in TOPICS.items():
        for word in words.split():
            s = LETTERS.new() | {"topic": topic, "word": word}
            for c in dict.fromkeys(word.upper().replace("Ё", "Е")):
                keys = {label: action for row in LETTERS.view(s).rows for label, action in row}
                LETTERS.play(s, s["turn"], keys[c])
            assert "result" in s and sum(s["scores"]) == len(word)
    for card in CLUES:
        s = CLUE_GAME.new()
        s["cards"][0] = list(card)
        CLUE_GAME.play(s, 0, "text:" + card[0].upper().replace("Ё", "Е"))
        assert s["cleared"] == [True]
        if 5 <= len(card[0]) <= 7:
            s = KEYS.new() | {"word": card[0], "positions": list(range(5))}
            KEYS.play(s, 0, "text:" + card[0].upper().replace("Ё", "Е"))
            assert s["result"] == 3


def test_last_word_after_two_wins_and_two_misses():
    s = CLUE_GAME.new()
    s["cards"][-1] = ["лифт", "Шахта", "Двери", "Этажи"]
    for card in s["cards"][:2]:
        CLUE_GAME.play(s, s["turn"], "text:" + card[0])
    for _ in range(2):
        for guess in ("аа", "бб", "вв"):
            CLUE_GAME.play(s, s["turn"], "text:" + guess)
    assert "4 буквы" in CLUE_GAME.view(s).status
    for guess in ("аа", "бб"):
        CLUE_GAME.play(s, s["turn"], "text:" + guess)
    for guess, result in (("лифт", 3), ("вв", 4)):
        trial = deepcopy(s)
        CLUE_GAME.play(trial, trial["turn"], "text:" + guess)
        assert trial["result"] == result and "лифт" in CLUE_GAME.view(trial).status


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_malformed_callbacks_do_not_mutate_or_raise_parser_errors(game):
    s = game.new()
    before = deepcopy(s)
    for action in ("9" * 5000, "l" + "0" * 5000, "a٠", "+1", "d٣", "1\n", "text:а\u200bв"):
        with pytest.raises(Invalid):
            game.play(s, 0, action)
        assert s == before
