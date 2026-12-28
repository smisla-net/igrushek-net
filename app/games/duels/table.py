"""Small table games. Hands stay behind read-only, seat-specific actions."""

from secrets import SystemRandom

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()


def _roll_dice(s: State) -> None:
    s.update(
        dice=[sorted(RNG.choices(range(1, 7), k=5)) for _ in (0, 1)],
        offer=None,
        count=None,
        turn=sum(s["scores"]) % 2,
    )


def _bluff_new() -> State:
    s = {"scores": [0, 0], "last": ""}
    _roll_dice(s)
    return s


def _bluff_private(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?dice":
        reject()
    return compose("duels_table.bluff_private") + "   ".join(str(v) for v in s["dice"][p])


def _min_count(s: State) -> int:
    if not s["offer"]:
        return 1
    n, face = s["offer"]
    return n + (face == 6)


def _min_face(s: State) -> int:
    if s["offer"] and s["offer"][0] == s["count"]:
        return s["offer"][1] + 1
    return 1


def _bluff_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "call":
        if not s["offer"]:
            reject()
        n, face = s["offer"]
        first, second = s["dice"]
        actual = first.count(face) + second.count(face)
        lead = p if actual < n else 1 - p
        s["scores"][lead] += 1
        s["last"] = compose("duels_table.bluff_play_line").format(
            face=face,
            n=n,
            actual=actual,
            value4=SEAT[lead],
            value5=" ".join(map(str, first)),
            value6=" ".join(map(str, second)),
        )
        if s["scores"][lead] == 2:
            s["result"] = lead
        else:
            _roll_dice(s)
        return
    if s["count"] is None:
        if not action.startswith("n"):
            reject()
        s["count"] = numbered(action[1:], range(_min_count(s), 11))
        return
    if action == "back":
        s["count"] = None
        return
    if not action.startswith("d"):
        reject()
    face = numbered(action[1:], range(_min_face(s), 7))
    s["offer"] = [s["count"], face]
    s["count"] = None
    s["last"] = ""
    s["turn"] = 1 - p


def _bluff_view(s: State) -> View:
    grid = [[SEAT[i]] + ["?"] * 5 for i in (0, 1)]
    if "result" in s:
        grid = [[SEAT[i]] + [str(v) for v in s["dice"][i]] for i in (0, 1)]
        return View(
            s["last"] + compose("duels_table.bluff_view_line").format(value1=scores(s)),
            [],
            grid,
            [compose("duels_table.bluff_view_line_2").format(value1=scores(s))],
        )
    rows = []
    prev = ""
    if s["offer"]:
        n, face = s["offer"]
        prev = compose("duels_table.bluff_view_line_3").format(value1=SEAT[1 - s["turn"]], n=n, face=face)
    if s["count"] is None:
        count = [(str(i), f"n{i}") for i in range(_min_count(s), 11)]
        rows.extend(count[i : i + 5] for i in range(0, len(count), 5))
        if not count:
            question = source("duels.bluff.highest_bid_tap_challenge_if")
        elif prev:
            question = source("duels.bluff.tap_a_quantity_to_raise")
        elif s["last"]:
            question = source("duels.bluff.check_my_dice_tap_a")
        else:
            question = compose("duels_table.bluff_view")
    else:
        rows.append([(str(i), f"d{i}") for i in range(_min_face(s), 7)])
        rows.append([(source("duels.bluff.change_quantity"), "back")])
        question = compose("duels_table.bluff_view_line_4").format(value1=s["count"])
        if not s["last"]:
            question += compose("duels_table.bluff_view_line_5").format(value1=s["count"])
    rows.append([(source("duels.bluff.my_dice"), "?dice")])
    if prev:
        rows[-1].append((source("duels.bluff.challenge"), "call"))
    lines = [compose("duels_table.bluff_view_line_2").format(value1=scores(s))]
    if prev:
        lines.append(compose("duels_table.bluff_view_line_6").format(n=n, face=face))
    if s["count"] is not None:
        # The public caption already shows the count. Keep the previous bid
        # visible while the current player picks a face or changes the count.
        lines.append(compose("duels_table.bluff_view_line_7").format(value1=s["count"]))
    last = compose("duels_table.bluff_view_line_8").format(value1=s["last"]) if s["last"] else ""
    return View("\n".join(filter(None, (last, prev, question))), rows, grid, lines)


BLUFF = Game(
    "bluff",
    source("games.duels.bluff.title"),
    "🎲",
    "duel",
    source("games.duels.bluff.summary"),
    source("games.duels.bluff.rules"),
    _bluff_new,
    _bluff_view,
    _bluff_play,
    _bluff_private,
)


_DECK = tuple(f"{rank}{suit}" for suit in "♠♥♣♦" for rank in (*range(2, 11), "В", "Д", "К", "Т"))


def _value(cards: list[str]) -> int:
    """Every ace counts as 1. Only one can be promoted without exceeding 21."""
    ranks = [card[:-1] for card in cards]
    base = sum(1 if r == "Т" else 10 if r in ("В", "Д", "К") else int(r) for r in ranks)
    return base + 10 if "Т" in ranks and base <= 11 else base


def _deal(s: State) -> None:
    deck = list(_DECK)
    RNG.shuffle(deck)
    hands = [[deck.pop(), deck.pop()] for _ in (0, 1)]
    s.update(deck=deck, hands=hands, turn=s["rounds"] % 2, stood=[False, False])


def _advance(s: State) -> None:
    # Both initial hands can have 21. Always resolve those without asking anyone to draw.
    while True:
        a, b = totals = [_value(hand) for hand in s["hands"]]
        p = s["turn"]
        if totals[p] == 21:
            s["stood"][p] = True
        if max(totals) <= 21:
            if not s["stood"][p]:
                return
            if not s["stood"][1 - p]:
                s["turn"] = 1 - p
                continue
        lead = winner(a if a <= 21 else -1, b if b <= 21 else -1)
        s["rounds"] += 1
        result = source("duels.all.tie")
        if lead != 2:
            s["scores"][lead] += 1
            result = (compose("duels_table.advance") if max(a, b) > 21 else "") + compose(
                "duels_table.advance_line"
            ).format(value1=SEAT[lead])
        s["last"] = compose("duels_table.advance_line_2").format(a=a, b=b, result=result)
        if max(s["scores"]) == 2 or s["rounds"] == 5:
            s["result"] = winner(*s["scores"])
            return
        _deal(s)


def _twenty_new() -> State:
    s = {"scores": [0, 0], "rounds": 0, "last": ""}
    _deal(s)
    return s


def _twenty_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "hit":
        if _value(s["hands"][p]) == 21:
            raise Invalid(source("duels.twenty.you_have_21_tap_stand"))
        s["hands"][p].append(s["deck"].pop())
    elif action == "stand":
        s["stood"][p] = True
    else:
        reject()
    _advance(s)


def _twenty_secret(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?hand":
        reject()
    hand = s["hands"][p]
    value = _value(hand)
    return compose("duels_table.twenty_secret_line").format(value=value, value2="   ".join(hand))


def _twenty_view(s: State) -> View:
    done = "result" in s
    lines = [compose("duels_table.bluff_view_line_2").format(value1=scores(s))]
    if done:
        cards = [f"{SEAT[i]} {' '.join(s['hands'][i])}" for i in (0, 1)]
        width = max(map(len, s["hands"]))
        grid = [[SEAT[i], *hand, *([""] * (width - len(hand)))] for i, hand in enumerate(s["hands"])]
        return View(
            "\n".join(
                [s["last"], *cards, compose("duels_table.twenty_view_line").format(value1=scores(s))]
            ),
            grid=grid,
            lines=lines,
        )
    rows = [
        [(source("duels.twenty.my_hand"), "?hand")],
        [(source("duels.twenty.hit"), "hit"), (source("duels.twenty.stand"), "stand")],
    ]
    title = compose("duels_table.twenty_view_line_2").format(value1=s["rounds"] + 1)
    count = [len(hand) for hand in s["hands"]]
    lines.append(compose("duels_table.twenty_view_line_3").format(value1=count[0], value2=count[1]))
    width = max(count)
    grid = [[SEAT[i]] + ["?" if n < count[i] else "" for n in range(width)] for i in (0, 1)]
    if not s["rounds"] and max(count) == 2 and not any(s["stood"]):
        tip = compose("duels_table.twenty_view")
    elif any(s["stood"]):
        tip = source("duels.twenty.your_rival_has_stood_check")
    else:
        tip = source("duels.twenty.check_my_hand_tap_hit")
    # A draw can leave the turn, tip and buttons unchanged. Show the same
    # public counts as the card backs, even before the new photo arrives.
    counts = lines[-1] if max(count) > 2 else ""
    status = "\n".join(filter(None, (s["last"], title, counts, tip)))
    return View(status, rows, grid, lines)


TWENTY = Game(
    "twenty",
    source("games.duels.twenty.title"),
    "🃏",
    "duel",
    source("games.duels.twenty.summary"),
    source("games.duels.twenty.rules"),
    _twenty_new,
    _twenty_view,
    _twenty_play,
    _twenty_secret,
)
