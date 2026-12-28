"""Two editors alternate who pitches a headline and who checks the reasoning."""

from typing import NamedTuple

from app.games.duels.common import scores
from app.locales.resources import compose, read, source
from app.model import Game, Invalid, State, View

from .field import RNG, SEAT, active, private, winner


class Card(NamedTuple):
    prompt: str
    fact: str
    fake: str
    why: str


_FACTS = read("ru", "facts")
CARDS = [Card(*(_FACTS[key] for key in card)) for card in read("shared", "decks")["fake"]]
ROUNDS = 8


def new() -> State:
    return {
        "cards": RNG.sample(range(len(CARDS)), ROUNDS),
        "round": 0,
        "turn": 0,
        "scores": [0, 0],
        "lies": [2, 2],
        "boost": [True, True],
        "claim": None,
        "history": [],
        "last": "",
    }


def _card(s: State) -> Card:
    return CARDS[s["cards"][min(ROUNDS - 1, s["round"])]]


def _buttons(s: State):
    actor = s["turn"]
    if s["claim"] is None:
        row = [(source("tactics.fake.fact"), "fact")]
        if s["lies"][actor]:
            row.append((source("tactics.fake.fake"), "fake"))
        return [row, [(compose("tactics_fake.buttons"), "?cards")]]
    rows = [[(source("tactics.fake.true"), "yes"), (source("tactics.fake.false"), "no")]]
    if s["boost"][actor]:
        rows.append(
            [(compose("tactics_fake.buttons_2"), "yes2"), (compose("tactics_fake.buttons_3"), "no2")]
        )
    return rows


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if action.startswith("?") or action not in {a for row in _buttons(s) for _, a in row}:
        raise Invalid(source("tactics.fake.use_a_button_from_the"))
    other = 1 - player
    if s["claim"] is None:
        s.update(claim=action, turn=other)
        return
    # A forgery only consumes a token when the other player has committed.
    fake = s["claim"] == "fake"
    if fake:
        s["lies"][other] -= 1
    points = 2 if action.endswith("2") else 1
    if points == 2:
        s["boost"][player] = False
    win = player if action.startswith("no") == fake else other
    s["scores"][win] += points
    s["history"].append(SEAT[win])
    verdict = source("tactics.fake.fake") if fake else source("tactics.fake.fact")
    s["last"] = f"{verdict} · {SEAT[win]} +{points}.\n💡 {_card(s).why}"
    s["round"] += 1
    # The previous judge now writes the next headline.
    s["claim"] = None
    if s["round"] == ROUNDS:
        s["result"] = winner(s["scores"])


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?cards")
    if "result" in s or s["claim"] is not None or s["turn"] != player:
        return source("tactics.fake.only_the_writer_can_see")
    card = _card(s)
    lie = card.fake if s["lies"][player] else source("tactics.fake.none_left")
    return compose("tactics_fake.secret_line").format(value1=card.fact, lie=lie)


def view(s: State) -> View:
    done = "result" in s
    card = _card(s)
    notes = []
    if s["last"] and s["claim"] is None:
        verdict = s["last"].replace(" — ", " · ")
        notes.append(compose("tactics_fake.view_line").format(value1=s["round"], verdict=verdict))
    if done:
        phase = source("tactics.fake.results")
    else:
        notes.append(
            compose("tactics_fake.view_line_2").format(value1=s["round"] + 1, value2=card.prompt)
        )
        if s["claim"] is None:
            task = (
                source("tactics.fake.choose_fact_or_fake_if")
                if s["lies"][s["turn"]]
                else source("tactics.fake.both_fakes_spent_tap_fact")
            )
            notes.append(compose("tactics_fake.view_line_3").format(task=task))
            phase = source("tactics.fake.write")
        else:
            headline = card.fact if s["claim"] == "fact" else card.fake
            notes.append(compose("tactics_fake.view_line_4").format(headline=headline))
            if s["boost"][s["turn"]]:
                notes.append(source("tactics.fake.use_2_once_to_double"))
            phase = source("tactics.fake.check")
    log = s["history"] + [""] * (ROUNDS - s["round"])
    return View(
        "\n\n".join(notes),
        [] if done else _buttons(s),
        [log[:4], log[4:]],
        [
            f"{phase} · {s['round'] + (not done)}/{ROUNDS}",
            scores(s),
            compose("tactics_fake.view_line_5").format(value1=s["lies"][0], value2=s["lies"][1]),
            compose("tactics_fake.view_line_6").format(
                value1=int(s["boost"][0]), value2=int(s["boost"][1])
            ),
        ],
    )


GAME = Game(
    "fake",
    source("games.tactics.fake.title"),
    "📰",
    "duel",
    source("games.tactics.fake.summary"),
    source("games.tactics.fake.rules"),
    new,
    view,
    play,
    secret,
)
