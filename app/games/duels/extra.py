"""Secret number selection and a push-your-luck balloon race."""

from secrets import SystemRandom

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()
_PRIZES = (1, 2, 1, 2, 3)


def _unique_new() -> State:
    return {
        "turn": 0,
        "scores": [0, 0],
        "picks": [[], []],
        "blocked": [[], []],
        "rounds": 0,
        "last": "",
        "low": 0,
    }


def _unique_secret(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?mine":
        reject()
    chosen = " · ".join(map(str, s["picks"][p])) or compose("duels_extra.unique_secret")
    blocked = " · ".join(map(str, s["blocked"][p])) or compose("duels_extra.unique_secret_2")
    return compose("duels_extra.unique_secret_line").format(chosen=chosen, blocked=blocked)


def _unique_play(s: State, p: int, action: str) -> None:
    check(s, p)
    picks = s["picks"][p]
    if action == "undo":
        if not picks:
            reject()
        picks.pop()
        return
    if action != "ok":
        number = numbered(action, range(1, 10))
        if len(picks) == 3:
            reject()
        if number in s["blocked"][p]:
            raise Invalid(source("duels.unique.you_used_this_number_last"))
        if number in picks:
            raise Invalid(source("duels.unique.already_picked_tap_my_numbers"))
        picks.append(number)
        return
    if len(picks) != 3:
        raise Invalid(source("duels.unique.pick_three_different_numbers_first"))
    if not s["picks"][1 - p]:
        s["turn"] = 1 - p
        return

    a, b = s["picks"]
    unique = set(a) ^ set(b)
    s["low"] = min(unique, default=0)
    s["blocked"] = [sorted(a), sorted(b)]
    s["picks"] = [[], []]
    s["last"] = source("duels.unique.identical_picks_no_points")
    if unique:
        lead = 0 if s["low"] in a else 1
        prize = _PRIZES[s["rounds"]]
        s["scores"][lead] += prize
        s["last"] = compose("duels_extra.unique_play_line").format(
            value1=s["low"], value2=SEAT[lead], prize=prize
        )
    s["rounds"] += 1
    s["turn"] = s["rounds"] % 2
    if s["rounds"] == len(_PRIZES):
        s["result"] = winner(*s["scores"])


def _unique_view(s: State) -> View:
    done = "result" in s
    n, p = s["rounds"], s["turn"]
    lines = [compose("duels_extra.unique_view_line").format(value1=scores(s))]
    if n:
        lines.append(
            source("duels.unique.last_picks") if done else source("duels.unique.left_last_round")
        )
    grid = []
    for i in (0, 1):
        old = [("🟨" if v == s["low"] else "⬜") + str(v) for v in s["blocked"][i]]
        marks = ["🟩?" if i == 0 else "🟦?"] * len(s["picks"][i])
        cells = [SEAT[i], *old]
        if not done:
            if old:
                cells.append("│")
            cells.extend(marks + [""] * (3 - len(marks)))
        grid.append(cells)
    if done:
        return View(
            compose("duels_extra.unique_view_line_2").format(value1=s["last"], value2=scores(s)),
            [],
            grid,
            lines,
        )
    count = len(s["picks"][p])
    lines.insert(0, compose("duels_extra.unique_view_line_3").format(value1=n + 1, value2=_PRIZES[n]))
    if n:
        lines.append(source("duels.unique.right_new_picks"))
    rows = []
    if count < 3:
        numbers = [("·", "-") if i in s["blocked"][p] else (str(i), str(i)) for i in range(1, 10)]
        rows = [numbers[j : j + 3] for j in range(0, 9, 3)]
    else:
        rows.append([(source("duels.unique.lock_in_3"), "ok")])
    rows.append([(source("duels.unique.my_numbers"), "?mine")])
    if count:
        rows[-1].append((source("duels.all.delete"), "undo"))
    if count == 3:
        instruction = source("duels.unique.check_my_numbers_and_lock")
    elif not count and not n:
        instruction = compose("duels_extra.unique_view")
    elif not count:
        instruction = source("duels.unique.pick_3_numbers_in_secret")
    else:
        instruction = (
            compose("duels_extra.unique_view_2") if count == 1 else compose("duels_extra.unique_view_3")
        )
        instruction += compose("duels_extra.unique_view_4")
    last = compose("duels_extra.unique_view_line_4").format(n=n, value2=s["last"]) if n else ""
    status = "\n".join(filter(None, (lines[0], last, instruction)))
    return View(status, rows, grid, lines)


UNIQUE = Game(
    "unique",
    source("games.duels.unique.title"),
    "🔣",
    "duel",
    source("games.duels.unique.summary"),
    source("games.duels.unique.rules"),
    _unique_new,
    _unique_view,
    _unique_play,
    _unique_secret,
)


def _balloon_new() -> State:
    return {
        "turn": 0,
        "scores": [0, 0],
        "saved": [True, True],
        "size": 0,
        "pop": RNG.randint(3, 9),
        "history": [[], []],
        "last": "",
    }


def balloon_value(size: int) -> int:
    return size * (size + 1) // 2


def _balloon_play(s: State, p: int, action: str) -> None:
    check(s, p)
    size = s["size"]
    points = balloon_value(size)
    if action == "bank":
        if not size:
            raise Invalid(source("duels.balloon.tap_pump_to_start_scoring"))
        event = compose("duels_extra.balloon_play")
    elif action in ("pump", "patch"):
        if size >= 8:
            reject()
        protected = action == "patch"
        if protected:
            if not s["saved"][p] or size < 2:
                raise Invalid(source("duels.balloon.use_the_valve_once_per"))
            s["saved"][p] = False
        if size + 1 < s["pop"]:
            s["size"] += 1
            return
        if protected:
            event = compose("duels_extra.balloon_play_2")
        else:
            event = compose("duels_extra.balloon_play_3")
            points = 0
    else:
        reject()
    s["scores"][p] += points
    s["history"][p].append(points)
    s["last"] = f"{SEAT[p]} {event} · +{points}"
    if len(s["history"][1]) == 3:
        s["result"] = winner(*s["scores"])
    else:
        s.update(turn=1 - p, size=0, pop=RNG.randint(3, 9))


def _balloon_view(s: State) -> View:
    lines = [compose("duels_extra.unique_view_line").format(value1=scores(s))]
    grid = []
    for i, color in enumerate(("🟩", "🟦")):
        history = [color + str(v) if v else "💥" for v in s["history"][i]]
        row = [SEAT[i], *history, *([""] * (3 - len(history)))]
        if "result" not in s:
            row.append("🛡" if s["saved"][i] else "×")
        grid.append(row)
    if "result" in s:
        lines.append(source("duels.balloon.3_balloons_each"))
        return View(
            compose("duels_extra.unique_view_line_2").format(value1=s["last"], value2=scores(s)),
            [],
            grid,
            lines,
        )
    p, size = s["turn"], s["size"]
    risk = 0 if size < 2 else round(100 / (9 - size))
    now, future = balloon_value(size), balloon_value(size + 1)
    lines.insert(0, compose("duels_extra.balloon_view_line").format(value1=len(s["history"][p]) + 1))
    lines.append(
        compose("duels_extra.balloon_view_line_2").format(now=now, risk=risk)
        if size < 8
        else source("duels.balloon.maximum_36_pts")
    )
    lines.append(source("duels.balloon.valve_ready_used"))
    grid.append(
        ["🟨" + str(balloon_value(i)) if i <= size else str(balloon_value(i)) for i in range(1, 9)]
    )
    rows = []
    if size < 8:
        rows.append([(compose("duels_extra.balloon_view_line_3").format(future=future), "pump")])
        if s["saved"][p] and size >= 2:
            rows[0].append((source("duels.balloon.use_valve"), "patch"))
    if size:
        rows.append([(compose("duels_extra.balloon_view_line_4").format(now=now), "bank")])
    if size == 8:
        note = source("duels.balloon.maximum_size_tap_bank_36")
    elif size == 0:
        note = source("duels.balloon.tap_pump_to_1_the")
        if not s["history"][p]:
            note += compose("duels_extra.balloon_view")
    elif size == 1:
        note = source("duels.balloon.bank_1_or_tap_pump")
    else:
        note = compose("duels_extra.balloon_view_line_5").format(now=now, future=future, risk=risk)
        if s["saved"][p]:
            note += compose("duels_extra.balloon_view_line_6").format(now=now)
    status = "\n".join(filter(None, (lines[0], s["last"], note)))
    return View(status, rows, grid, lines)


BALLOON = Game(
    "balloon",
    source("games.duels.balloon.title"),
    "🎈",
    "duel",
    source("games.duels.balloon.summary"),
    source("games.duels.balloon.rules"),
    _balloon_new,
    _balloon_view,
    _balloon_play,
)
