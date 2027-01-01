"""Sealed choices for gestures, ammunition, auctions and tug of war."""

from secrets import SystemRandom

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import (
    SEAT,
    available,
    check,
    numbered,
    reject,
    round_view,
    scores,
    simultaneous,
    submit,
    winner,
)

RNG = SystemRandom()

_BEATS = {
    "rps": ((1,), (2,), (0,)),
    "elements": ((2, 3), (0, 4), (1, 4), (1, 2), (0, 3)),
}


def winning_replies(key: str, gesture: int) -> tuple[int, ...]:
    return tuple(i for i, defeats in enumerate(_BEATS[key]) if gesture in defeats)


def _choosing(s: State) -> list[int]:
    """Show a move only if at least one remaining voter can still make it."""
    return [p for p, move in enumerate(s["pending"]) if move is None]


_HANDS = (
    source("duels.rps elements.rock"),
    source("duels.rps elements.scissors"),
    source("duels.rps elements.paper"),
)
HAND_ICONS = tuple(label.split()[0] for label in _HANDS)


def gestures(extended: bool) -> Game:
    if extended:
        options = (
            source("duels.rps elements.fire"),
            source("duels.rps elements.water"),
            source("duels.rps elements.forest"),
            source("duels.rps elements.ice"),
            source("duels.rps elements.rock_2"),
        )
        key, title, icon = "elements", source("games.duels.elements.title"), "🌿"
        summary = source("games.duels.elements.summary")
    else:
        options = _HANDS
        key, title, icon = "rps", source("games.duels.rps.title"), "✊"
        summary = source("games.duels.rps.summary")

    beats = _BEATS[key]
    icons = [opt.split()[0] for opt in options]
    choices = [(label, str(i)) for i, label in enumerate(options)]
    legend = "\n".join(
        f"• {label}  →  {'  '.join(icons[i] for i in edges)}"
        for label, edges in zip(options, beats, strict=True)
    )

    def new():
        return dict(simultaneous(), scores=[0, 0], history=[])

    def play(s, p, action):
        available(s, p)
        index = numbered(action, range(len(options)))
        if (moves := submit(s, p, index)) is None:
            return
        a, b = moves
        event = source("duels.all.tie")
        if a != b:
            leader = 0 if b in beats[a] else 1
            s["scores"][leader] += 1
            event = compose("duels_simultaneous.play_line").format(value1=SEAT[leader])
        s["last"] = f"① {options[a]}  ·  ② {options[b]}  ·  {event}"
        s["history"].append(moves)
        if max(s["scores"]) >= 3 or s["rounds"] >= 9:
            s["result"] = winner(*s["scores"])

    def view(s):
        rows = [choices[:3]]
        if extended:
            rows += [choices[3:], [(source("duels.rps elements.what_beats_what"), "?beats")]]
        recent = s["history"][-5:]
        grid = (
            [
                [SEAT[p]]
                + [
                    ("🟩" if moves[1 - p] in beats[moves[p]] else "") + icons[moves[p]]
                    for moves in recent
                ]
                for p in (0, 1)
            ]
            if recent
            else [icons]
        )
        if not recent:
            hint = (
                source("duels.rps elements.tap_an_element_fire_beats")
                if extended
                else source("duels.rps elements.tap_a_gesture_rock_beats")
            )
            hint += compose("duels_simultaneous.view")
        else:
            hint = (
                source("duels.rps elements.tap_an_element_check_what")
                if extended
                else source("duels.rps elements.tap_a_gesture_both_picks")
            )
            if s["rounds"] == 8:
                hint = source("duels.rps elements.last_round_choose_secretly_high")
        return round_view(
            s,
            9,
            rows,
            hint,
            grid=grid,
            lines=[
                compose("duels_simultaneous.view_line").format(value1=scores(s)),
                source("duels.rps elements.first_to_3"),
            ],
        )

    def secret(s, p, action):
        check(s, p)
        if action != "?beats":
            reject()
        return compose("duels_simultaneous.secret") + legend

    return Game(
        key,
        title,
        icon,
        "duel",
        summary,
        compose("duels_simultaneous.secret_2") + legend,
        new,
        view,
        play,
        secret if extended else None,
    )


RPS = gestures(False)
ELEMENTS = gestures(True)


def _bullets_new() -> State:
    return dict(simultaneous(), ammo=[0, 0], shields=[False, False])


def _bullets_play(s: State, p: int, action: str) -> None:
    available(s, p)
    if action == "load":
        if s["ammo"][p] == 3:
            raise Invalid(source("duels.bullets.ammo_full_tap_fire_to"))
    elif action == "shoot":
        if not s["ammo"][p]:
            raise Invalid(source("duels.bullets.no_ammo_tap_load_for"))
    elif action == "guard":
        if s["shields"][p]:
            raise Invalid(source("duels.bullets.you_shielded_last_round_it"))
    else:
        reject()

    if (moves := submit(s, p, action)) is None:
        return
    labels = {
        "load": source("duels.bullets.load_2"),
        "shoot": source("duels.bullets.fire_2"),
        "guard": source("duels.bullets.shield_2"),
    }
    last = f"① {labels[moves[0]]}  ·  ② {labels[moves[1]]}"
    for i, move in enumerate(moves):
        s["shields"][i] = move == "guard"
        if move == "load":
            s["ammo"][i] += 1
        elif move == "shoot":
            s["ammo"][i] -= 1
            if moves[1 - i] == "load":
                s["result"] = i
                last += compose("duels_simultaneous.bullets_play_line").format(value1=SEAT[i])
    if "shoot" in moves and "result" not in s:
        last += (
            compose("duels_simultaneous.bullets_play")
            if "guard" in moves
            else compose("duels_simultaneous.bullets_play_2")
        )
    s["last"] = last
    if s["rounds"] >= 12 and "result" not in s:
        s["result"] = 2


def _bullets_view(s: State) -> View:
    grid = [[SEAT[p]] + ["🟡" if i < s["ammo"][p] else "" for i in range(3)] for p in (0, 1)]
    seats = _choosing(s)
    options = []
    if any(s["ammo"][p] < 3 for p in seats):
        options.append((source("duels.bullets.load"), "load"))
    if any(s["ammo"][p] for p in seats):
        options.append((source("duels.bullets.fire"), "shoot"))
    if any(not s["shields"][p] for p in seats):
        options.append((source("duels.bullets.shield"), "guard"))
    resting = " ".join(SEAT[p] for p in (0, 1) if s["shields"][p])
    lines = [source("duels.bullets.ammo")]
    if resting and "result" not in s:
        lines.append(compose("duels_simultaneous.bullets_view_line").format(resting=resting))
    tip = source("duels.bullets.fire_beats_load_shield_blocks")
    if not s["rounds"]:
        tip = compose("duels_simultaneous.bullets_view")
    elif len(options) == 1:
        tip = compose("duels_simultaneous.bullets_view_line_2").format(value1=options[0][0])
    elif not any(s["ammo"][p] for p in seats):
        tip = source("duels.bullets.tap_load_for_ammo_you")
    elif all(s["ammo"][p] == 3 for p in seats):
        tip = source("duels.bullets.ammo_full_fire_or_shield")
    view = round_view(s, 12, [options], tip, grid=grid, lines=lines)
    if s.get("result") == 2:
        view.status += compose("duels_simultaneous.bullets_view_2")
    return view


BULLETS = Game(
    "bullets",
    source("games.duels.bullets.title"),
    "💥",
    "duel",
    source("games.duels.bullets.summary"),
    source("games.duels.bullets.rules"),
    _bullets_new,
    _bullets_view,
    _bullets_play,
)


_LOTS = (
    source("duels.auction.amulet"),
    source("duels.auction.vase"),
    source("duels.auction.compass"),
    source("duels.auction.trophy"),
    source("duels.auction.ring"),
    source("duels.auction.painting"),
    source("duels.auction.mask"),
    source("duels.auction.crown"),
    source("duels.auction.watch"),
    source("duels.auction.gem"),
)
_BIDS = (0, 1, 2, 3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100)


def _auction_new() -> State:
    return dict(
        simultaneous(),
        scores=[0, 0],
        cash=[100, 100],
        awards=[],
        lots=RNG.sample(_LOTS, 7),
        values=RNG.sample(range(3, 15), 7),
    )


def _auction_play(s: State, p: int, action: str) -> None:
    available(s, p)
    if not s["cash"][p] and action != "0":
        # The other seat can still see the all-in button. Don't silently
        # lock in a pass for someone expecting to place a positive bid.
        raise Invalid(source("duels.auction.no_coins_left_tap_0"))
    if action == "all":
        bid = s["cash"][p]
    else:
        bid = numbered(action, range(101))
        if bid not in _BIDS:
            reject()
        if bid > s["cash"][p]:
            raise Invalid(compose("duels_simultaneous.auction_play_line").format(value1=s["cash"][p]))
    if (offers := submit(s, p, bid)) is None:
        return
    lot = s["rounds"] - 1
    lead = winner(*offers)
    s["awards"].append(lead)
    awarded = source("duels.auction.tie_neither_pays")
    if lead != 2:
        s["cash"][lead] -= offers[lead]
        s["scores"][lead] += s["values"][lot]
        awarded = f"{SEAT[lead]} +{s['values'][lot]}"
    s["last"] = compose("duels_simultaneous.auction_play_line_2").format(
        value1=s["lots"][lot], value2=offers[0], value3=offers[1], awarded=awarded
    )
    if s["rounds"] == len(s["lots"]) or not any(s["cash"]):
        s["result"] = winner(*s["scores"])
        if s["result"] == 2:
            s["result"] = winner(*s["cash"])


def _auction_view(s: State) -> View:
    limit = max(s["cash"][p] for p in _choosing(s))
    bids = [(str(n), str(n)) for n in _BIDS if n <= limit]
    rows = [bids[i : i + 4] for i in range(0, len(bids), 4)]
    if limit:
        rows.append([(source("duels.auction.all_my_coins"), "all")])
    n = s["rounds"]
    cash = compose("duels_simultaneous.auction_view_line").format(
        value1=s["cash"][0], value2=s["cash"][1]
    )
    lines = [compose("duels_simultaneous.view_line").format(value1=scores(s)), cash]
    message = ""
    marks = ("🟩①", "🟦②", "⬜×")
    grid = [[marks[owner] for owner in s["awards"]]]
    if "result" not in s:
        value = s["values"][n]
        noun = (
            compose("duels_simultaneous.auction_view")
            if value in (3, 4)
            else compose("duels_simultaneous.auction_view_2")
        )
        lot = f"{s['lots'][n]} · {value} {noun}"
        lines.insert(0, lot)
        grid[0].append("🟨" + str(value))
        if not limit:
            message = source("duels.auction.no_coins_left_tap_0")
        elif not n:
            message = compose("duels_simultaneous.auction_view_3")
        else:
            message = source("duels.auction.tap_a_secret_bid_or_2")
    grid[0].extend([""] * (len(s["lots"]) - len(grid[0])))
    view = round_view(s, len(s["lots"]), rows, message, lines=lines, grid=grid)
    if "result" not in s:
        view.status = f"{lot}  ·  {cash}\n{view.status}"
    elif s["scores"][0] == s["scores"][1]:
        view.status += compose("duels_simultaneous.auction_view_line_2").format(cash=cash)
    return view


AUCTION = Game(
    "auction",
    source("games.duels.auction.title"),
    "🪙",
    "duel",
    source("games.duels.auction.summary"),
    source("games.duels.auction.rules"),
    _auction_new,
    _auction_view,
    _auction_play,
)


def _tug_new() -> State:
    return dict(simultaneous(), energy=[15, 15], position=0)


def _tug_play(s: State, p: int, action: str) -> None:
    available(s, p)
    strength = numbered(action, range(6))
    if strength > s["energy"][p]:
        if not s["energy"][p]:
            raise Invalid(source("duels.tug.out_of_energy_tap_0"))
        raise Invalid(compose("duels_simultaneous.tug_play_line").format(value1=s["energy"][p]))
    if (moves := submit(s, p, strength)) is None:
        return
    for i in (0, 1):
        s["energy"][i] -= moves[i]
    stronger = winner(*moves)
    s["position"] += (-1, 1, 0)[stronger]
    direction = (
        source("duels.tug.toward"),
        source("duels.tug.toward_2"),
        source("duels.tug.flag_didnt_move"),
    )[stronger]
    s["last"] = compose("duels_simultaneous.tug_play_line_2").format(
        value1=moves[0], value2=moves[1], direction=direction
    )
    if abs(s["position"]) == 3 or s["rounds"] == 7 or not any(s["energy"]):
        s["result"] = winner(-s["position"], s["position"])


def _tug_view(s: State) -> View:
    rope = [
        ("🟩" if x < 0 else "🟦" if x > 0 else "") + ("🚩" if x == s["position"] else "━")
        for x in range(-3, 4)
    ]
    energy = compose("duels_simultaneous.tug_view_line").format(
        value1=s["energy"][0], value2=s["energy"][1]
    )
    limit = min(5, max(s["energy"][p] for p in _choosing(s)))
    rows = [[(str(n), str(n)) for n in range(limit + 1)]]
    if not limit:
        instruction = source("duels.tug.out_of_energy_tap_0")
    elif not s["rounds"]:
        instruction = compose("duels_simultaneous.tug_view")
    else:
        instruction = source("duels.tug.choose_your_energy_the_bigger")
    view = round_view(
        s,
        7,
        rows,
        instruction,
        grid=[rope],
        lines=[energy, source("duels.tug.left_right")],
    )
    view.status = f"{energy}\n{view.status}"
    if "result" in s:
        view.status += (
            compose("duels_simultaneous.tug_view_2")
            if not s["position"]
            else compose("duels_simultaneous.tug_view_line_2").format(value1=SEAT[s["result"]])
        )
    return view


TUG = Game(
    "tug",
    source("games.duels.tug.title"),
    "🚩",
    "duel",
    source("games.duels.tug.summary"),
    source("games.duels.tug.rules"),
    _tug_new,
    _tug_view,
    _tug_play,
)
