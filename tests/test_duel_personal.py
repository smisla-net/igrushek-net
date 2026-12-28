"""Local checks for each seat's private hint across partial, sealed and resolved moves."""

import json
import random
from copy import deepcopy
from dataclasses import replace

import pytest

from app.games.duels import (
    AUCTION,
    BALLOON,
    BLUFF,
    BULLETS,
    CIPHER,
    CLUE_GAME,
    ELEMENTS,
    GAMES,
    LETTERS,
    NIM,
    PAIRS,
    RPS,
    TUG,
    TWENTY,
    UNIQUE,
    WAVE,
)
from app.games.duels import KEYS as TWO_KEYS
from app.games.duels.personal import KEYS, hint
from app.model import Invalid


def checked(game, s):
    before = deepcopy(s)
    for seat in (0, 1):
        text = hint(game, s, seat)
        assert text.strip() == text and 0 < len(text.encode("utf-16-le")) <= 440, (game.key, text)
        assert not any(part in text for part in ("<", ">", "—", "–", "Ход ①", "Ход ②"))
        assert hint(game, json.loads(json.dumps(s)), seat) == text
        altered = deepcopy(s)
        altered["_drafts"] = ["черновик", "секретный"]
        assert hint(game, altered, seat) == text
    assert s == before


def test_registered_games_and_unsupported_key():
    assert isinstance(KEYS, frozenset)
    assert KEYS == {g.key for g in GAMES}
    with pytest.raises(Invalid):
        hint(replace(RPS, key="unknown"), RPS.new(), 0)


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_both_seats_before_each_move_through_complete_matches(game):
    rng = random.Random(17)
    s = game.new()
    for invalid in (-1, 2, True, None, "0"):
        with pytest.raises(Invalid):
            hint(game, s, invalid)
    for i in range(260):
        if "result" in s:
            break
        checked(game, s)
        p = s.get("turn", 0)
        if "pending" in s:
            p = rng.choice([seat for seat, value in enumerate(s["pending"]) if value is None])
        actions = [
            a
            for row in game.view(s).rows
            for _, a in row
            if a not in ("-", "undo", "back", "input") and not a.startswith("?")
        ]
        if game is WAVE:
            actions = [f"text:{chr(1072 + i) * 20}"]
        if game is CLUE_GAME:
            actions = [f"text:{chr(1072 + i) * 5}"]
        if game is TWO_KEYS:
            actions = [f"text:{chr(1072 + i) * len(s['word'])}"]
        rng.shuffle(actions)
        for action in actions:
            try:
                game.play(s, p, action)
            except Invalid:
                continue
            break
        else:
            pytest.fail(f"Could not play {game.key}")
    assert "result" in s
    for seat in (0, 1):
        with pytest.raises(Invalid):
            hint(game, s, seat)


@pytest.mark.parametrize(
    ("game", "moves"),
    [
        (RPS, ("0", "1", "2")),
        (ELEMENTS, ("0", "1", "2", "3", "4")),
        (TUG, ("0", "3", "5")),
        (BULLETS, ("load", "guard")),
        (AUCTION, ("0", "12", "all")),
        (WAVE, ("text:секрет", "text:крокодил")),
    ],
)
@pytest.mark.parametrize("seat", [0, 1])
def test_sealed_move_changes_only_its_owners_hint(game, moves, seat):
    base = game.new()
    seen = set()
    for move in moves:
        s = deepcopy(base)
        game.play(s, seat, move)
        assert hint(game, s, 1 - seat) == hint(game, base, 1 - seat)
        seen.add(hint(game, s, seat))
        checked(game, s)
    assert len(seen) == len(moves)


def enter(s, guess):
    p = s["turn"]
    for digit in guess:
        CIPHER.play(s, p, digit)


def test_cipher_never_copies_opponent_code_or_partial_entry():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    for seat in (0, 1):
        notes = hint(CIPHER, s, seat)
        assert notes.startswith(f"🔒 Твой код {s['codes'][seat]}")
        assert s["codes"][1 - seat] not in notes
        assert "②①"[seat] in notes
    before = hint(CIPHER, s, 1)
    enter(s, "14")
    assert hint(CIPHER, s, 1) == before
    assert "третью цифру" in hint(CIPHER, s, 0)
    enter(s, "2")
    assert "142" in hint(CIPHER, s, 0) and "1 / 1" in hint(CIPHER, s, 0)
    assert "142" not in hint(CIPHER, s, 1)
    alternate = deepcopy(s)
    alternate["codes"][1] = "134"
    assert hint(CIPHER, s, 0) == hint(CIPHER, alternate, 0)
    enter(s, "561")
    enter(s, "123")
    assert "Код разгадан" in hint(CIPHER, s, 0)
    assert "шанс на ничью" in hint(CIPHER, s, 1)


def test_cipher_largest_history_fits_private_caption():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    for guess in ("142", "143", "145", "146", "153", "164"):
        enter(s, guess)
        enter(s, guess)
    enter(s, "123")
    enter(s, "65")
    checked(CIPHER, s)
    assert "142" in hint(CIPHER, s, 0) and "164" in hint(CIPHER, s, 0)


def test_table_hands_and_dice_match_only_the_owners_cards():
    s = TWENTY.new() | {"hands": [["Т♠", "К♦"], ["9♥", "7♣"]]}
    assert "Т♠" in hint(TWENTY, s, 0) and "К♦" not in hint(TWENTY, s, 1)
    assert "Стоп" in hint(TWENTY, s, 0)
    before = hint(TWENTY, s, 0)
    s["hands"][1] = ["Т♥", "К♣"]
    assert hint(TWENTY, s, 0) == before
    s["hands"][1] = ["9♥", "7♣"]
    TWENTY.play(s, 0, "stand")
    assert "зафиксирована" in hint(TWENTY, s, 0)
    s = BLUFF.new() | {"dice": [[1, 1, 2, 3, 5], [2, 2, 2, 2, 2]]}
    BLUFF.play(s, 0, "n4")
    BLUFF.play(s, 0, "d2")
    assert "кубиков уже хватает" in hint(BLUFF, s, 1)
    before = hint(BLUFF, s, 0)
    s["dice"][1] = [6] * 5
    assert hint(BLUFF, s, 0) == before
    assert "6   6" in hint(BLUFF, s, 1)


def test_target_words_unrevealed_clues_and_personal_keys():
    s = CLUE_GAME.new()
    s["cards"][0] = ["сахар", "белый", "полезен пекарю", "сладкий"]
    for p in (0, 1):
        assert "белый" in hint(CLUE_GAME, s, p)
        assert all(w not in hint(CLUE_GAME, s, p) for w in ("сахар", "сладкий", "пекарю"))
    CLUE_GAME.play(s, 0, "text:мел")
    assert "пекарю" in hint(CLUE_GAME, s, 1)
    s = TWO_KEYS.new() | {
        "word": "полёт",
        "hints": ["Крылья", "Ускорение", "Облака"],
        "positions": [3, 4, 0, 1, 2],
    }
    for p in (0, 1):
        note = hint(TWO_KEYS, s, p)
        assert s["hints"][p] in note and s["hints"][1 - p] not in note
        assert "полёт" not in note.lower() and "Облака" not in note
    s = LETTERS.new() | {"word": "колесо"}
    shadow = s | {"word": "пальто"}
    assert hint(LETTERS, s, 0) == hint(LETTERS, shadow, 0)
    LETTERS.play(s, 0, "text:машина")
    assert "назвать слово · 1" in hint(LETTERS, s, 0)
    assert "назвать слово · 2" in hint(LETTERS, s, 1)


def test_concealed_numbers_cards_and_burst_threshold_have_no_side_channel():
    s = UNIQUE.new()
    other = hint(UNIQUE, s, 1)
    for a in "129":
        UNIQUE.play(s, 0, a)
        assert hint(UNIQUE, s, 1) == other
    UNIQUE.play(s, 0, "ok")
    assert "1 · 2 · 9" in hint(UNIQUE, s, 0) and hint(UNIQUE, s, 1) == other
    s = PAIRS.new()
    PAIRS.play(s, 0, "5")
    for p in (0, 1):
        assert "№ 6" in hint(PAIRS, s, p)
        assert hint(PAIRS, s, p) == hint(PAIRS, s | {"deck": list(reversed(s["deck"]))}, p)
    s = BALLOON.new() | {"size": 2}
    assert hint(BALLOON, s | {"pop": 9}, 0) == hint(BALLOON, s | {"pop": 3}, 0)


def test_resources_are_personal_even_when_only_zero_is_available():
    s = TUG.new() | {"energy": [0, 2], "position": -2}
    assert "Нажми 0" in hint(TUG, s, 0)
    assert "вправо" in hint(TUG, s, 1) and "до 2" in hint(TUG, s, 1)
    s = AUCTION.new() | {"cash": [0, 22]}
    assert "Нажми 0" in hint(AUCTION, s, 0)
    AUCTION.play(s, 1, "20")
    assert "останется монет · 2" in hint(AUCTION, s, 1)
    assert "ставка" not in hint(AUCTION, s, 0)
    s = NIM.new() | {"piles": [0, 0, 1]}
    assert "взять тебе" in hint(NIM, s, 0)
    assert "сопернику последнюю" in hint(NIM, s, 1)
