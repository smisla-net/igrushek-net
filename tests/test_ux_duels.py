"""Offline shared cards and both players' hints, including the transition to a final board."""

from copy import deepcopy

import pytest

from app.games.duels import (
    AUCTION,
    BALLOON,
    BLUFF,
    BULLETS,
    CIPHER,
    CLUE_GAME,
    GAMES,
    KEYS,
    LETTERS,
    NIM,
    PAIRS,
    TUG,
    TWENTY,
    UNIQUE,
    WAVE,
)
from app.games.duels.lexicon import CLUES
from app.games.duels.personal import hint
from app.graphics import picture
from app.model import Invalid
from app.play import drafts, personal, ui


def _match(game, s):
    return {
        "id": "demomatch123",
        "game": game.key,
        "version": 1,
        "inline_id": "card",
        "names": ["Катя", "Игорь"],
        "users": [11, 22],
        "state": s,
        "replay": None,
    }


def _moves(game, s):
    return [a for row in game.view(s).rows for _, a in row if a != "-" and not a.startswith("?")]


def _advance(game, s):
    # Legal trajectories, including the quantity step before a bid and unfinished triples.
    p = s["pending"].index(None) if "pending" in s else s["turn"]
    if game is WAVE:
        action = "text:планетарий"
    elif game is CLUE_GAME:
        action = "text:" + s["cards"][len(s["cleared"])][0]
    elif game is KEYS or game is LETTERS:
        action = "text:" + s["word"]
    elif game is CIPHER:
        action = s["codes"][1 - p][len(s["draft"])]
    elif game is UNIQUE:
        choices = _moves(game, s)
        action = "ok" if "ok" in choices else next(a for a in choices if int(a) not in s["picks"][p])
    elif game is BLUFF:
        action = "call" if s["offer"] else ("n2" if s["count"] is None else "d6")
    elif game is TWENTY:
        action = "stand"
    elif game is PAIRS:
        options = [i for i in range(16) if i not in s["matched"] + s["open"]]
        if s["open"]:
            options = [i for i in options if s["deck"][i] == s["deck"][s["open"][0]]]
        action = str(options[0])
    elif game is BALLOON:
        action = "bank" if s["size"] == 2 else "pump"
    elif game is NIM:
        action = _moves(game, s)[-1]
    elif game is BULLETS:
        action = "shoot" if p == 0 and s["rounds"] else "load"
    elif game is AUCTION:
        action = str(p)
    else:
        action = str(1 - p)
    game.play(s, p, action)


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_shared_and_personal_captions_until_final(game, monkeypatch):
    monkeypatch.setattr(picture, "cover", lambda *a, **kw: b"cover")
    monkeypatch.setattr(picture, "board", lambda *a, **kw: b"board")
    s = game.new() | {"_animals": ["bear", "fox"]}
    if game is WAVE:
        s["pair"] = ["луна", "звёзды"]
    m = _match(game, s)
    for step in range(65):
        m["version"] = step + 1
        snapshot = deepcopy(s)
        cards = [ui.match_screen(m), personal.screen(m, 11), personal.screen(m, 22)]
        for card in cards:
            assert not any(x in card.text for x in ("①", "②", "—", "–", "\n\n\n"))
            assert all(line == line.strip() for line in card.text.splitlines())
            assert 0 < len(card.text.encode("utf-16-le")) <= 2048
            for row in card.keyboard.inline_keyboard:
                assert 1 <= len(row) <= 8
                for btn in row:
                    assert btn.text and len((btn.callback_data or "").encode()) <= 64
        assert s == snapshot
        if "result" in s:
            assert not game.view(s).rows
            return
        _advance(game, s)
    pytest.fail(f"{game.key} never finished")


def test_single_letter_and_whole_answer_have_distinct_instructions_and_cancel_safely():
    s = LETTERS.new() | {"word": "футбол"}
    original = deepcopy(s)
    assert "Назвать слово" in LETTERS.view(s).status
    drafts.edit(LETTERS, s, 0, "~open")
    assert "6 букв" in LETTERS.view(s).status
    assert "Выбрать одну букву" in LETTERS.view(s).status
    assert "без потери" in hint(LETTERS, s, 0)
    before = ui.match_screen(_match(LETTERS, s))
    for c in "фут":
        drafts.edit(LETTERS, s, 0, "~" + c)
    assert ui.match_screen(_match(LETTERS, s)) == before
    assert drafts.edit(LETTERS, s, 0, "~show")[0].endswith("ФУТ")
    with pytest.raises(Invalid):
        action, _ = drafts.edit(LETTERS, s, 0, "~ok")
        LETTERS.play(s, 0, action)
    assert s["guesses"] == [2, 2] and s["_drafts"] == ["фут", ""]
    drafts.edit(LETTERS, s, 0, "~back")
    assert s == original


@pytest.mark.parametrize("game", [KEYS, CLUE_GAME, WAVE])
def test_drafts_cannot_be_seen_on_either_personal_card_or_in_shared_text(game):
    s = game.new()
    opening = game.view(s)
    hints = [hint(game, s, p) for p in (0, 1)]
    for c in "орбита":
        drafts.edit(game, s, 0, "~" + c)
    assert game.view(s) == opening
    assert [hint(game, s, p) for p in (0, 1)] == hints
    drafts.edit(game, s, 0, "~del")
    assert drafts.edit(game, s, 0, "~show")[0].endswith("ОРБИТ")
    drafts.edit(game, s, 0, "~clear")
    with pytest.raises(Invalid):
        drafts.edit(game, s, 0, "~ok")


def test_clue_counter_shared_hints_and_remaining_attempts_fit_for_every_word():
    for card in CLUES:
        s = CLUE_GAME.new()
        s["cards"][0] = list(card)
        for i, letter in enumerate("абв"):
            for p in (0, 1):
                body = hint(CLUE_GAME, s, p)
                assert len(body.encode("utf-16-le")) <= 440
                assert all(h in body for h in card[1 : i + 2])
                assert all(h not in body for h in card[i + 2 :])
                assert f"осталось {3 - i}" in body
            assert len(CLUE_GAME.view(s).status) <= 220
            CLUE_GAME.play(s, s["turn"], "text:" + letter * len(card[0]))
    for _ in range(2):
        for letter in "абв":
            target = s["cards"][len(s["cleared"])][0]
            CLUE_GAME.play(s, s["turn"], "text:" + letter * len(target))
    assert s["result"] == 4 and "0 из 3" in CLUE_GAME.view(s).status


def test_commit_filters_buttons_by_uncommitted_seats_not_sealed_choice():
    cases = (
        (AUCTION, {"cash": [0, 55]}, ["1", "all"], ["0"]),
        (TUG, {"energy": [2, 5]}, ["0", "4"], ["0", "1", "2"]),
        (BULLETS, {"ammo": [0, 2], "shields": [True, False]}, ["guard", "shoot"], ["load"]),
    )
    for game, overrides, alternatives, expected in cases:
        seen = []
        for action in alternatives:
            s = game.new() | overrides
            if game is AUCTION:
                s["lots"][0], s["values"][0] = "Ваза", 10
            game.play(s, 1, action)
            assert _moves(game, s) == expected
            seen.append(game.view(s))
        assert seen[0] == seen[1]


def test_current_dice_and_old_result_are_distinct_and_private_step_matches_buttons():
    s = BLUFF.new()
    BLUFF.play(s, 0, "n2")
    BLUFF.play(s, 0, "d5")
    BLUFF.play(s, 1, "n2")
    assert "только 6" in hint(BLUFF, s, 1)
    assert _moves(BLUFF, s) == ["d6", "back", "call"]
    BLUFF.play(s, 1, "call")
    assert "Прошлый бросок" in BLUFF.view(s).status
    assert "заново" in BLUFF.view(s).status
    assert BLUFF.view(s).grid[0][1:] == ["?"] * 5


def test_twenty_shows_all_card_backs_before_reveal_and_full_hands_afterwards():
    s = TWENTY.new() | {"hands": [["2♠", "2♥", "2♣", "2♦", "Т♠", "Т♥", "3♠", "3♥"], ["К♦", "9♣"]]}
    assert TWENTY.view(s).grid[0].count("?") == 8
    assert "2♠" not in str(TWENTY.view(s))
    s["rounds"] = 4
    TWENTY.play(s, 0, "stand")
    TWENTY.play(s, 1, "stand")
    assert s["result"] == 1
    assert TWENTY.view(s).grid[0][1:] == s["hands"][0]


def test_endgame_examples_are_real_moves_and_balloon_no_longer_shows_unplayable_risk():
    s = NIM.new() | {"piles": [0, 0, 2]}
    assert "В −1" in NIM.view(s).status and "Б −2" not in NIM.view(s).status
    s = BALLOON.new() | {"pop": 9}
    for _ in range(8):
        BALLOON.play(s, 0, "pump")
    assert _moves(BALLOON, s) == ["bank"]
    assert "100%" not in str(BALLOON.view(s))


def test_fast_opponent_reply_keeps_both_code_hints_during_next_input():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    for digit in "14245652":
        CIPHER.play(s, s["turn"], digit)
    view = CIPHER.view(s)
    assert "① 142  ·  Одна на месте, ещё одна не там." in view.status
    assert "② 456  ·  Одна на месте, две нужно поменять местами." in view.status
    assert "123" not in view.status and "654" not in view.status
    assert "третью цифру" in view.status
    assert len(view.status) <= 220


def test_two_keys_shared_hint_after_second_miss_and_no_other_players_key():
    s = KEYS.new() | {
        "word": "билет",
        "hints": ["Проход", "В кино", "С номером места"],
        "positions": [0, 1, 2, 3, 4],
    }
    KEYS.play(s, 0, "text:школа")
    assert "«школа» не подошло" in KEYS.view(s).status
    assert "С номером места" not in hint(KEYS, s, 0)
    KEYS.play(s, 1, "text:город")
    for p in (0, 1):
        body = hint(KEYS, s, p)
        assert "С номером места" in body
        assert s["hints"][1 - p] not in body and "билет" not in body.lower()
    assert "Попытка 3 из 4" in KEYS.view(s).status
    KEYS.play(s, 0, "text:билет")
    assert "БИЛЕТ" in KEYS.view(s).status


def test_balloon_shield_and_safe_second_action_match_real_choices():
    state = BALLOON.new() | {"pop": 9}
    BALLOON.play(state, 0, "pump")
    view = BALLOON.view(state)
    assert "Надуть до 3" in view.status and "Забери 1" in view.status
    assert view.grid[0][-1] == "🛡" and "Клапан" in view.lines[-1]
    BALLOON.play(state, 0, "pump")
    BALLOON.play(state, 0, "patch")
    assert BALLOON.view(state).grid[0][-1] == "×"


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_first_card_gives_goal_and_a_live_first_button(game, monkeypatch):
    # The match may be the newcomer's first contact with the bot. Check the actual caption,
    # including keyboard labels substituted by the shared word-entry UI.
    goals = {
        "rps": ("3 очка", "Камень"),
        "elements": ("3 очка", "Кто кого побеждает?"),
        "wave": ("одинаковые ответы", "Подтвердить"),
        "keys": ("слово вместе", "Мой ключ"),
        "bullets": ("соперник заряжается", "Заряд"),
        "auction": ("больше очков", "0"),
        "tug": ("до своего края", "1"),
        "cipher": ("чужой код", "Мой код"),
        "letters": ("больше очков", "Назвать слово"),
        "pairs": ("больше пар", "1"),
        "nim": ("последнюю", "А −1"),
        "bluff": ("2 очка", "Мои кубики"),
        "clues": ("3 слова из 5", "Подтвердить"),
        "twenty": ("не больше 21", "Моя рука"),
        "unique": ("самое маленькое число", "1"),
        "balloon": ("больше очков", "Надуть до 1"),
    }
    monkeypatch.setattr(picture, "board", lambda *a, **kw: b"board")
    screen = ui.match_screen(_match(game, game.new()))
    goal, button = goals[game.key]
    assert goal in screen.text
    assert any(
        b.text.endswith(button) and b.callback_data
        for row in screen.keyboard.inline_keyboard
        for b in row
    )


@pytest.mark.parametrize("face_count", [2, 3])
def test_bluff_walkthrough_can_be_followed_without_guessing_button_meanings(face_count):
    s = BLUFF.new() | {"dice": [[1, 2, 3, 6, 6], [1, 2, 3, 4, 6 if face_count == 3 else 5]]}
    assert "3 и 6" in BLUFF.view(s).status
    BLUFF.play(s, 0, "n3")
    assert s["turn"] == 0 and "число на грани" in BLUFF.view(s).status
    BLUFF.play(s, 0, "d6")
    assert s["turn"] == 1 and "хотя бы 3 с числом 6" in BLUFF.view(s).status
    assert all("выпало" not in line for line in BLUFF.view(s).status.splitlines())
    BLUFF.play(s, 1, "call")
    assert f"выпало {face_count}" in BLUFF.view(s).status
    assert s["scores"] == ([1, 0] if face_count == 3 else [0, 1])


def test_hidden_triple_transition_explains_blocked_numbers():
    s = UNIQUE.new()
    for p, digits in enumerate(("123", "134")):
        for digit in digits:
            UNIQUE.play(s, p, digit)
        assert "подтверди" in UNIQUE.view(s).status
        UNIQUE.play(s, p, "ok")
        if p == 0:
            assert s["turn"] == 1 and "123" not in UNIQUE.view(s).status
            assert "закрыта" in hint(UNIQUE, s, 0)
    assert s["scores"] == [1, 0] and s["low"] == 2
    assert "прошлая тройка" in UNIQUE.view(s).status
    assert "2" in _moves(UNIQUE, s) and "1" not in _moves(UNIQUE, s)


def test_nim_example_matches_both_cards_and_the_result_of_pressing_the_button():
    s = NIM.new() | {"piles": [2, 6, 4]}
    for text in (NIM.view(s).status, hint(NIM, s, 0)):
        assert "Б −2" in text and "в ряду Б останется 4" in text
    NIM.play(s, 0, "b2")
    assert s["piles"] == [2, 4, 4] and s["turn"] == 1
