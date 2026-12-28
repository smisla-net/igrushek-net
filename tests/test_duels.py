"""Public match behaviour, private views, state persistence and invalid inputs."""

import itertools
import json
import random
import re
from copy import deepcopy

import pytest

from app.games.duels import GAMES
from app.games.duels.lexicon import CLUES, SEEDS, TOPICS
from app.games.duels.puzzles import CIPHER, NIM, PAIRS
from app.games.duels.simultaneous import AUCTION, BULLETS, ELEMENTS, RPS, TUG
from app.games.duels.table import BLUFF, TWENTY, _value
from app.games.duels.words import CLUE_GAME, KEYS, LETTERS, WAVE
from app.model import Invalid
from app.play import ui


def rejected(game, state, player, action):
    previous = deepcopy(state)
    with pytest.raises(Invalid):
        game.play(state, player, action)
    assert state == previous


def choose(game, state, one, two):
    # The game must also support the guest acting before the inviter.
    game.play(state, 1, two)
    game.play(state, 0, one)


def buttons(game, state):
    return [action for row in game.view(state).rows for _, action in row if action != "-"]


def contract(game, state):
    assert json.loads(json.dumps(state)) == state
    before = deepcopy(state)
    view = game.view(state)
    assert view == game.view(state)
    assert 1 <= len(view.lines) <= 4
    assert 0 < len(view.status) <= 220
    assert sum(map(len, view.rows)) <= 80
    assert all(1 <= len(row) <= 8 for row in view.rows)
    if "result" in state:
        assert not view.rows
        assert type(state["result"]) is int and state["result"] in range(5)
    else:
        assert buttons(game, state)
    for action in buttons(game, state):
        assert len(action.encode("ascii")) <= 20
        if action.startswith("?"):
            for player in (0, 1):
                receipt = game.secret(state, player, action)
                assert 0 < len(receipt.encode("utf-16le")) <= 380
    assert before == state


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_public_contract_and_illegal_actions(game):
    state = game.new()
    assert "result" not in state
    assert re.fullmatch("[a-z]{1,10}", game.key)
    assert len(game.summary) <= 70
    assert len(game.rules) <= 450
    contract(game, state)
    player = state.get("turn", 0)
    for action in ("", "input", "-", "99x", "⚡", "?", "text:малый город", "١", "01", "-1", "!give"):
        rejected(game, state, player, action)
    first = buttons(game, state)[0]
    for who in (-1, 2, None, False):
        rejected(game, state, who, first)
    if game.secret:
        for who, action in ((player, "?unknown"), (2, first)):
            with pytest.raises(Invalid):
                game.secret(state, who, action)


@pytest.mark.parametrize(
    ("game", "choices"),
    [
        (RPS, ["0", "1", "2"]),
        (ELEMENTS, ["0", "1", "2", "3", "4"]),
        (TUG, ["0", "5"]),
        (BULLETS, ["load", "guard"]),
        (AUCTION, ["0", "100", "25"]),
        (WAVE, ["text:анахронизм", "text:телескоп"]),
    ],
)
def test_first_move_is_sealed_and_irrevocable(game, choices):
    base = game.new()
    seen = []
    for action in choices:
        state = deepcopy(base)
        game.play(state, 0, action)
        rejected(game, state, 0, action)
        seen.append(game.view(state))
    # No callback, alert text, banner or caption can reveal which move was played.
    assert all(view == seen[0] for view in seen)


@pytest.mark.parametrize(("game", "size"), [(RPS, 3), (ELEMENTS, 5)])
def test_gestures_fair_matrix_and_limits(game, size):
    wins = [0] * size
    for i, j in itertools.product(range(size), repeat=2):
        s = game.new()
        choose(game, s, str(i), str(j))
        assert sum(s["scores"]) == (i != j)
        wins[i] += s["scores"][0]
        t = game.new()
        choose(game, t, str(j), str(i))
        assert s["scores"] == t["scores"][::-1]
        if i != j:
            for _ in range(2):
                choose(game, s, str(i), str(j))
            assert s["result"] == s["scores"].index(3)
    assert wins == [size // 2] * size
    s = game.new()
    for _ in range(9):
        choose(game, s, "0", "0")
    assert s["result"] == 2
    rejected(game, s, 0, "1")


def test_three_bullets():
    s = BULLETS.new()
    rejected(BULLETS, s, 1, "shoot")
    choose(BULLETS, s, "load", "guard")
    rejected(BULLETS, s, 1, "guard")
    choose(BULLETS, s, "load", "load")
    choose(BULLETS, s, "shoot", "shoot")
    assert s["ammo"] == [1, 0] and "result" not in s
    choose(BULLETS, s, "shoot", "guard")
    assert s["ammo"] == [0, 0] and "result" not in s
    choose(BULLETS, s, "load", "load")
    choose(BULLETS, s, "load", "shoot")
    assert s["result"] == 1
    s = BULLETS.new()
    for _ in range(3):
        choose(BULLETS, s, "load", "load")
    rejected(BULLETS, s, 1, "load")
    for _ in range(3):
        choose(BULLETS, s, "shoot", "shoot")
    for _ in range(3):
        choose(BULLETS, s, "load", "load")
        choose(BULLETS, s, "shoot", "shoot")
    assert s["result"] == 2


def test_auction_charges_only_winning_bid_and_breaks_tie_by_cash():
    s = AUCTION.new()
    s["values"] = [3, 5, 8, 7, 9, 11, 12]
    rejected(AUCTION, s, 0, "7")
    choose(AUCTION, s, "10", "5")
    choose(AUCTION, s, "25", "20")
    assert s["cash"] == [65, 100] and s["scores"] == [8, 0]
    rejected(AUCTION, s, 0, "75")
    choose(AUCTION, s, "1", "5")
    for _ in range(4):
        choose(AUCTION, s, "5", "5")
    assert s["result"] == 1
    assert s["scores"] == [8, 8] and s["cash"] == [65, 95]


def test_tug_energy_and_edges():
    s = TUG.new()
    for _ in range(3):
        choose(TUG, s, "5", "5" if s["rounds"] < 2 else "4")
    assert s["position"] == -1
    rejected(TUG, s, 0, "1")
    choose(TUG, s, "0", "1")
    assert s["result"] == 2
    for winner in (0, 1):
        s = TUG.new()
        for _ in range(3):
            choose(TUG, s, str(1 - winner), str(winner))
        assert s["result"] == winner


def test_cipher_digit_history_is_asymmetric_and_final_attempt_is_fair():
    s = CIPHER.new()
    s["codes"] = ["435", "126"]
    assert "435" not in str(CIPHER.view(s)) and "126" not in str(CIPHER.view(s))
    assert "435" in CIPHER.secret(s, 0, "?notes")
    assert "126" not in CIPHER.secret(s, 0, "?notes")
    rejected(CIPHER, s, 1, "1")
    CIPHER.play(s, 0, "3")
    rejected(CIPHER, s, 0, "3")
    CIPHER.play(s, 0, "undo")
    for digit in "143":
        CIPHER.play(s, 0, digit)
    assert "1 / 0" in CIPHER.secret(s, 0, "?notes")
    for digit in "345":
        CIPHER.play(s, 1, digit)
    assert "1 / 2" in CIPHER.secret(s, 1, "?notes")
    for digit in "14":
        CIPHER.play(s, 0, digit)
    rejected(CIPHER, s, 0, "3")
    CIPHER.play(s, 0, "undo")
    for digit in "26":
        CIPHER.play(s, 0, digit)
    assert "result" not in s
    for digit in "435":
        CIPHER.play(s, 1, digit)
    assert s["result"] == 2


def test_pairs_remain_visible_until_next_pick_then_hide_again():
    s = PAIRS.new()
    s["deck"] = list("abcdefgh") * 2
    PAIRS.play(s, 0, "0")
    rejected(PAIRS, s, 0, "0")
    PAIRS.play(s, 0, "1")
    assert PAIRS.view(s).grid[0][:2] == ["a", "b"]
    rejected(PAIRS, s, 0, "5")
    PAIRS.play(s, 1, "0")
    assert PAIRS.view(s).grid[0][:2] == ["a", "2"]
    PAIRS.play(s, 1, "8")
    rejected(PAIRS, s, 1, "0")
    for i in range(1, 8):
        PAIRS.play(s, 1, str(i))
        PAIRS.play(s, 1, str(i + 8))
    assert s["result"] == 1 and s["scores"] == [0, 8]


def test_nim_last_move_loses():
    s = NIM.new()
    s["piles"] = [1, 0, 2]
    rejected(NIM, s, 0, "a2")
    rejected(NIM, s, 0, "b1")
    NIM.play(s, 0, "c2")
    NIM.play(s, 1, "a1")
    assert s["result"] == 0


def test_bluff_raise_or_challenge():
    s = BLUFF.new()
    s["dice"] = [[1, 1, 2, 3, 4], [2, 4, 4, 5, 6]]
    assert "1   1   2" in BLUFF.secret(s, 0, "?dice")
    rejected(BLUFF, s, 0, "call")
    BLUFF.play(s, 0, "n2")
    BLUFF.play(s, 0, "d4")
    rejected(BLUFF, s, 1, "n1")
    BLUFF.play(s, 1, "n2")
    rejected(BLUFF, s, 1, "d4")
    BLUFF.play(s, 1, "back")
    BLUFF.play(s, 1, "call")
    assert s["scores"] == [1, 0]
    s["dice"] = [[1, 1, 1, 1, 1], [2, 2, 2, 2, 2]]
    BLUFF.play(s, 1, "n10")
    BLUFF.play(s, 1, "d6")
    assert set(buttons(BLUFF, s)) == {"?dice", "call"}
    BLUFF.play(s, 0, "call")
    assert s["result"] == 0


def test_card_values_bust_and_stand():
    assert _value(["Т♠", "Т♥", "9♦"]) == 21
    assert _value(["Т♠", "Т♥", "10♦"]) == 12
    assert _value(["В♠", "Д♣", "К♥"]) == 30
    s = TWENTY.new()
    s.update(
        hands=[["К♠", "9♥"], ["Т♠", "6♣"]],
        turn=1,
        stood=[False, False],
        scores=[1, 1],
        rounds=2,
        deck=["8♦"],
    )
    assert "Т♠" not in str(TWENTY.view(s))
    assert "Т♠" in TWENTY.secret(s, 1, "?hand")
    TWENTY.play(s, 1, "stand")
    TWENTY.play(s, 0, "hit")
    assert s["result"] == 1


def test_word_corpus():
    assert len({row[0] for row in CLUES}) == len(CLUES)
    assert all(len(row) == 4 and all(row) for row in CLUES)
    words = [a for a, *_ in CLUES] + [w for row in TOPICS.values() for w in row.split()]
    words.extend(w for pair in SEEDS for w in pair)
    assert all(re.fullmatch("[а-яё]{2,20}", w) for w in words)


def test_wave_no_early_publication_and_no_reuse():
    s = WAVE.new()
    s["pair"] = ["море", "звёзды"]
    rejected(WAVE, s, 0, "text:ЗВЕЗДЫ")
    WAVE.play(s, 0, "text:ОГОНЬ")
    assert "огонь" not in str(WAVE.view(s)).lower()
    WAVE.play(s, 1, "text:вода")
    assert s["pair"] == ["огонь", "вода"]
    rejected(WAVE, s, 1, "text:море")
    rejected(WAVE, s, 1, "text:вода")
    choose(WAVE, s, "text:ЛЁД", "text:лед")
    assert s["result"] == 3


def test_clues_open_one_at_a_time():
    s = CLUE_GAME.new()
    _answer, hint1, hint2, hint3 = s["cards"][0]
    assert hint1 in CLUE_GAME.view(s).status and hint2 not in CLUE_GAME.view(s).status
    CLUE_GAME.play(s, 0, "text:мандарин")
    assert hint2 in CLUE_GAME.view(s).status and hint3 not in CLUE_GAME.view(s).status
    rejected(CLUE_GAME, s, 1, "text:МАНДАРИН")
    CLUE_GAME.play(s, 1, "text:бульдозер")
    assert hint3 in CLUE_GAME.view(s).status
    for card in s["cards"][:3]:
        CLUE_GAME.play(s, s["turn"], "text:" + card[0].upper().replace("Ё", "Е"))
    assert s["result"] == 3


def test_letters_points_repeat_and_solve():
    s = LETTERS.new()
    s["word"] = "колесо"
    keys = {label: action for row in LETTERS.view(s).rows for label, action in row}
    LETTERS.play(s, 0, keys["О"])
    assert s["scores"] == [2, 0]
    rejected(LETTERS, s, 1, keys["О"])
    rejected(LETTERS, s, 1, "text:дверь")
    assert s["guesses"] == [2, 2]
    LETTERS.play(s, 1, "text:КОЛЕСО")
    assert s["result"] == 1 and s["scores"] == [2, 5]


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_complete_match_using_public_buttons_only(game):
    # A random player with access to the exact same public controls as a Telegram client.
    rng = random.Random(541321)
    for _ in range(3):
        state = game.new()
        for move in range(300):
            contract(game, state)
            if "result" in state:
                break
            player = state.get("turn", 0)
            if "pending" in state:
                player = state["pending"].index(None)
            actions = [
                a for a in buttons(game, state) if not a.startswith("?") and a not in ("undo", "back")
            ]
            if "input" in actions:
                actions.remove("input")
                if game is KEYS:
                    size = len(game.view(state).grid[0]) - 1
                    actions.append("text:" + chr(ord("а") + move) * size)
                elif game is not LETTERS:
                    actions.append("text:гипербол" + chr(ord("а") + move))
            rng.shuffle(actions)
            for action in actions:
                trial = json.loads(json.dumps(state))
                try:
                    game.play(trial, player, action)
                except Invalid:
                    assert trial == state
                    continue
                state = trial
                break
            else:
                pytest.fail(f"No legal actions for player {player}: {state}")
        assert "result" in state, state
        rejected(game, state, 0, "1")


def test_keys_private_hints_and_shared_locks(monkeypatch):
    monkeypatch.setattr("app.games.duels.words.time", lambda: 100)
    s = KEYS.new()
    s.update(word="полёт", positions=[3, 4, 0, 1, 2], hints=["Крылья", "Ускорение", "В облаках"])
    assert "Крылья" not in str(KEYS.view(s)) and "Ускорение" not in str(KEYS.view(s))
    assert "Крылья" in KEYS.secret(s, 0, "?key") and "Крылья" not in KEYS.secret(s, 1, "?key")
    assert "Ускорение" in KEYS.secret(s, 1, "?key") and "4 · Ё" in KEYS.secret(s, 0, "?key")
    rejected(KEYS, s, 1, "text:полет")
    rejected(KEYS, s, 0, "text:мост")
    KEYS.play(s, 0, "text:нефть")
    assert KEYS.view(s).grid[0] == ["🔑", "🟩П", "", "", "", ""]
    rejected(KEYS, s, 1, "text:НЕФТЬ")
    KEYS.play(s, 1, "text:сквер")
    assert "В облаках" in KEYS.view(s).status
    monkeypatch.setattr("app.games.duels.words.time", lambda: 117)
    KEYS.play(s, 0, "text:полет")
    assert s["result"] == 3 and s["bonus"] == 43 and s["points"] == 103
    assert KEYS.view(s).grid[0][-2] == "🟩Ё"


def test_twenty_initial_blackjack_does_not_skip_a_human(monkeypatch):
    def forced(s):
        s.update(deck=["2♥"], hands=[["Т♣", "В♦"], ["7♥", "7♠"]], stood=[False, False], turn=0)

    monkeypatch.setattr("app.games.duels.table._deal", forced)
    s = TWENTY.new()
    assert s["turn"] == 0
    rejected(TWENTY, s, 0, "hit")
    TWENTY.play(s, 0, "stand")
    assert s["turn"] == 1


def test_cipher_no_prefix_with_every_continuation_used():
    s = CIPHER.new()
    s["codes"] = ["214", "641"]
    s["guesses"][0] = ["123", "124", "125", "126"]
    s["guesses"][1] = ["365", "361", "364", "362"]
    CIPHER.play(s, 0, "1")
    assert "2" not in buttons(CIPHER, s)
    rejected(CIPHER, s, 0, "2")
    CIPHER.play(s, 0, "4")
    CIPHER.play(s, 0, "2")
    assert s["turn"] == 1


def test_auction_sold_out():
    s = AUCTION.new()
    s["values"] = [4, 8, 7, 11, 6, 14, 10]
    choose(AUCTION, s, "all", "10")
    assert s["cash"] == [0, 100]
    rejected(AUCTION, s, 0, "1")
    choose(AUCTION, s, "0", "all")
    assert s["cash"] == [0, 0] and s["result"] == 1
    assert AUCTION.view(s).grid[0][:2] == ["🟩①", "🟦②"]


@pytest.mark.parametrize("g", [RPS, ELEMENTS, AUCTION, BULLETS, TUG, WAVE])
def test_first_move_changes_banner_while_remaining_secret(g):
    s = g.new()
    match = {
        "id": "both",
        "names": ["Лена", "Маша"],
        "game": g.key,
        "state": s,
        "version": 1,
        "inline_id": "card",
        "replay": None,
    }
    before = ui.match_screen(match)
    action = "text:метафизика" if g is WAVE else buttons(g, s)[0]
    g.play(s, 0, action)
    after = ui.match_screen(match)
    assert after.image != before.image and "Сейчас выбирает" in after.text and "Маша" in after.text
    other = deepcopy(match)
    other["state"]["pending"][0] = "скрыто"
    assert ui.match_screen(other) == after
    contract(g, s)
