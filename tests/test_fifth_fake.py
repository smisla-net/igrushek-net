"""Catalogue-level rules for cooperative letters and the headline duel."""

from copy import deepcopy

import pytest

from app.games.tactics import fake, fifth
from app.model import Invalid


def _vote(s, first, second):
    fifth.play(s, 1, str(second))
    fifth.play(s, 0, str(first))


def _solve_hunt(s):
    for ballot in s["ballots"][:3]:
        choice = max(range(3), key=lambda i: len(set(ballot[i]).intersection(s["target"])))
        _vote(s, choice, choice)
    assert s["found"] == "".join(sorted(s["target"]))
    return s["ballots"][3].index(s["target"])


def test_every_target_can_be_completed_and_words_are_distinct():
    for theme, answers in fifth.THEMES.items():
        for target in answers:
            assert len(set(target)) == len(target) == 5
            s = fifth.new()
            ballots = fifth._ballots(target, answers)
            s.update(theme=theme, target=target, ballots=ballots, hints=list(target[:2]))
            assert len({w for row in ballots for w in row if len(w) == 5}) == 12
            choice = _solve_hunt(s)
            _vote(s, choice, choice)
            assert s["result"] == 3 and target in fifth.view(s).status


def test_hints_and_ballots_are_private_and_captains_rotate():
    s = fifth.new()
    assert len(set(s["hints"])) == 2
    assert set(s["hints"]) <= set(s["target"])
    for turn in [0, 1]:
        views = []
        for i in range(3):
            trial = deepcopy(s)
            fifth.play(trial, 0, str(i))
            views.append(fifth.view(trial))
            word = s["ballots"][turn][i]
            assert word in fifth.secret(trial, 0, "?hint")
            assert word not in fifth.secret(trial, 1, "?hint")
            with pytest.raises(Invalid):
                fifth.play(trial, 0, str(i))
        assert views[0] == views[1] == views[2]
        _vote(s, 0, 1)
        assert s["ballots"][turn][turn] in s["log"][-1]


def test_not_enough_letters_and_failed_consensus():
    s = fifth.new()
    for ballot in s["ballots"][:3]:
        choice = next(i for i, w in enumerate(ballot) if set(w).isdisjoint(s["target"]))
        _vote(s, choice, choice)
    assert s["found"] == "" and s["result"] == 4
    s = fifth.new()
    choice = _solve_hunt(s)
    _vote(s, choice, (choice + 1) % 3)
    assert s["result"] == 4


def test_editor_cards_hidden_and_forgery_counter_delayed():
    for i, card in enumerate(fake.CARDS):
        s = fake.new()
        s["cards"][0] = i
        own_card = fake.secret(s, 0, "?cards")
        assert len(own_card.encode("utf-16-le")) <= 380
        assert card.fact in own_card and card.fake in own_card
        assert card.fake not in fake.secret(s, 1, "?cards")
        truth = deepcopy(s)
        fake.play(s, 0, "fake")
        fake.play(truth, 0, "fact")
        assert s["lies"] == truth["lies"] == [2, 2]
        assert fake.view(s).lines == fake.view(truth).lines
        assert fake.view(s).rows == fake.view(truth).rows
        assert card.fake in fake.view(s).status and card.fact not in fake.view(s).status
        assert card.fake not in fake.secret(truth, 0, "?cards")
        fake.play(s, 1, "no2")
        assert card.why in fake.view(s).status
        assert s["lies"] == [1, 2] and s["scores"] == [0, 2]


def test_double_bets_lie_limits_and_alternating_seats():
    s = fake.new()
    assert len(set(s["cards"])) == fake.ROUNDS
    for r in range(fake.ROUNDS):
        author = r % 2
        judge = 1 - author
        if r >= 4:
            with pytest.raises(Invalid):
                fake.play(s, author, "fake")
        fake.play(s, author, "fake" if r < 4 else "fact")
        if r >= 2:
            with pytest.raises(Invalid):
                fake.play(s, judge, "yes2")
        fake.play(s, judge, "yes2" if r < 2 else "yes")
    assert s["scores"] == [5, 5] and s["result"] == 2
    assert s["boost"] == [False, False] and s["lies"] == [0, 0]
