"""Turn-based deduction, visual memory and a small impartial game."""

from secrets import SystemRandom

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()
_DIGITS = "123456"
_MAX_GUESSES = 7


def _cipher_new() -> State:
    return {
        "codes": ["".join(RNG.sample(_DIGITS, 3)) for _ in range(2)],
        "guesses": [[], []],
        "turn": 0,
        "draft": "",
    }


def _feedback(target: str, guess: str) -> tuple[int, int]:
    exact = sum(a == b for a, b in zip(target, guess, strict=True))
    return exact, len(set(target) & set(guess)) - exact


def _cipher_private(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action == "?code":
        return compose("duels_puzzles.cipher_private_line").format(value1=s["codes"][p])
    if action != "?notes":
        reject()
    log = [compose("duels_puzzles.cipher_private_line_2").format(value1=s["codes"][p])]
    if not s["guesses"][p]:
        return log[0] + compose("duels_puzzles.cipher_private")
    log.extend([source("duels.cipher.your_guesses"), source("duels.cipher.exact_misplaced")])
    for guess in s["guesses"][p]:
        exact, misplaced = _feedback(s["codes"][1 - p], guess)
        log.append(f"{guess}   →   {exact} / {misplaced}")
    return "\n".join(log)


def _exhausted(s: State, prefix: str) -> bool:
    # Four possible third digits per two-digit prefix, only seven guesses per seat.
    if len(prefix) < 2:
        return False
    limit = 4 if len(prefix) == 2 else 1
    return sum(g.startswith(prefix) for g in s["guesses"][s["turn"]]) >= limit


def _cipher_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "undo":
        if not s["draft"]:
            reject()
        s["draft"] = s["draft"][:-1]
        return
    if len(action) != 1 or action not in _DIGITS:
        reject()
    if action in s["draft"]:
        raise Invalid(source("duels.cipher.digit_already_used_pick_another"))
    proposal = s["draft"] + action
    if _exhausted(s, proposal):
        if len(proposal) == 3:
            raise Invalid(source("duels.cipher.already_tried_change_the_third"))
        raise Invalid(source("duels.cipher.you_tried_every_code_starting"))
    if len(proposal) < 3:
        s["draft"] = proposal
        return

    s["guesses"][p].append(proposal)
    # Cache only hints already shown on the board. Training never receives the answer.
    s.setdefault("observations", [[], []])[p].append([proposal, *_feedback(s["codes"][1 - p], proposal)])
    s["draft"] = ""
    s["turn"] = 1 - p
    if p == 1:
        # Always give the second player the same number of complete attempts.
        solved = [int(s["guesses"][i][-1] == s["codes"][1 - i]) for i in (0, 1)]
        if any(solved) or len(s["guesses"][1]) == _MAX_GUESSES:
            s["result"] = winner(*solved)


def describe_attempt(exact: int, moved: int) -> str:
    """Explain the counts without identifying any particular digit."""
    if exact == 3:
        return source("duels.cipher.code_solved")
    if exact + moved == 0:
        return source("duels.cipher.none_of_these_digits_are")
    if exact == 0:
        return (
            "",
            source("duels.cipher.one_correct_digit_wrong_place"),
            source("duels.cipher.two_correct_digits_both_misplaced"),
            source("duels.cipher.all_three_digits_are_right"),
        )[moved]
    if moved == 0:
        return (
            source("duels.cipher.one_exact_match_the_other")
            if exact == 1
            else source("duels.cipher.two_exact_matches_the_other")
        )
    if exact == 2:
        return source("duels.cipher.two_exact_matches")
    return (
        source("duels.cipher.one_exact_match_and_one")
        if moved == 1
        else source("duels.cipher.one_exact_match_swap_the")
    )


def public_attempts(s: State):
    """All completed guesses with their two counts, in play order. No codes or draft."""
    for index in range(len(s["guesses"][0])):
        for seat, guesses in enumerate(s["guesses"]):
            if index < len(guesses):
                number = guesses[index]
                yield seat, number, *_feedback(s["codes"][1 - seat], number)


def _cipher_view(s: State) -> View:
    done = "result" in s
    p = s["turn"]
    rows = []
    if done:
        if s["result"] == 2:
            end = (
                source("duels.cipher.both_solved_it_in_the")
                if s["guesses"][0] and s["guesses"][0][-1] == s["codes"][1]
                else source("duels.cipher.neither_code_was_solved_in")
            )
        else:
            end = compose("duels_puzzles.cipher_view_line").format(value1=len(s["guesses"][0]))
        status = compose("duels_puzzles.cipher_view_line_2").format(
            end=end, value2=s["codes"][0], value3=s["codes"][1]
        )
    else:
        guess = s["draft"].ljust(3, "□")
        attempt = len(s["guesses"][p]) + 1
        instruction = (
            compose("duels_puzzles.cipher_view")
            if not s["guesses"][p]
            else source("duels.cipher.tap_the_first_digit"),
            source("duels.cipher.both_see_the_guess_tap"),
            source("duels.cipher.tap_the_third_digit_to"),
        )[len(s["draft"])]
        status = compose("duels_puzzles.cipher_view_line_3").format(
            attempt=attempt, _MAX_GUESSES=_MAX_GUESSES, value3=" ".join(guess), instruction=instruction
        )
        # In practice the bot replies before the message is updated. Keep the
        # player's own last feedback visible along with the opponent's guess.
        if s["guesses"][1 - p]:
            status += compose("duels_puzzles.cipher_view_2")
            for player in (p, 1 - p):
                if not s["guesses"][player]:
                    continue
                last = s["guesses"][player][-1]
                exact, moved = _feedback(s["codes"][1 - player], last)
                status += f"\n• {SEAT[player]} {last}  ·  {describe_attempt(exact, moved)}"
            if p == 1 and s["guesses"][0][-1] == s["codes"][1]:
                status += compose("duels_puzzles.cipher_view_3")
        rows = [
            [
                (n, n) if n not in s["draft"] and not _exhausted(s, s["draft"] + n) else ("·", "-")
                for n in _DIGITS
            ],
            [(source("duels.cipher.my_code"), "?code"), (source("duels.cipher.my_guesses"), "?notes")],
        ]
        if s["draft"]:
            rows[1].append((source("duels.all.delete"), "undo"))

    # Classic boards keep their original height. Mini uses the full public log.
    grid = [
        [SEAT[seat], *number, "│", f"🟩{exact}", f"🟦{elsewhere}"]
        for seat, number, exact, elsewhere in public_attempts(s)
    ]
    if not done:
        grid.append([SEAT[p], *s["draft"].ljust(3), "│", "·", "·"])
    return View(status, rows, grid[-6:], [source("duels.cipher.exact_misplaced_2")])


CIPHER = Game(
    "cipher",
    source("games.duels.cipher.title"),
    "🔐",
    "duel",
    source("games.duels.cipher.summary"),
    source("games.duels.cipher.rules"),
    _cipher_new,
    _cipher_view,
    _cipher_play,
    _cipher_private,
)


_PAIRS = ("🍒", "🦊", "☀️", "💎", "⚽", "🌵", "🌙", "🚗", "🍄", "🍉", "🐳", "🍋", "🎸", "🚀", "🍎")
_PAIR_LIMIT = 36


def _pairs_new() -> State:
    deck = RNG.sample(_PAIRS, 8) * 2
    RNG.shuffle(deck)
    return {"deck": deck, "open": [], "matched": [], "scores": [0, 0], "turns": 0, "turn": 0, "last": ""}


def _pairs_play(s: State, p: int, action: str) -> None:
    check(s, p)
    cell = numbered(action, range(16))
    if cell in s["matched"]:
        raise Invalid(source("duels.pairs.pair_already_taken_choose_an"))
    if s["open"] == [cell]:
        raise Invalid(source("duels.pairs.already_face_up_tap_a"))
    # A training opponent can remember the last eight exposed positions.
    s["seen"] = [record for record in s.get("seen", []) if record[0] != cell][-7:]
    s["seen"].append([cell, s["deck"][cell]])
    if len(s["open"]) != 1:
        # Leave a non-matching pair visible until the next player's first tap.
        s["open"] = [cell]
        s["last"] = ""
        return
    first = s["open"][0]
    s["turns"] += 1
    face = s["deck"][first]
    if face == s["deck"][cell]:
        s["matched"].extend((first, cell))
        s["scores"][p] += 1
        s["open"] = []
        s["last"] = compose("duels_puzzles.pairs_play_line").format(value1=SEAT[p], face=face)
    else:
        s["open"].append(cell)
        s["turn"] = 1 - p
        s["last"] = compose("duels_puzzles.pairs_play_line_2").format(face=face, value2=s["deck"][cell])
    if len(s["matched"]) == 16 or s["turns"] >= _PAIR_LIMIT:
        s["result"] = winner(*s["scores"])


def _pairs_view(s: State) -> View:
    finished = "result" in s
    status = compose("duels_puzzles.pairs_view_line").format(
        value1=scores(s), value2=s["turns"], _PAIR_LIMIT=_PAIR_LIMIT
    )
    if s["last"]:
        status += "\n" + s["last"]
    if not finished:
        if len(s["open"]) == 1:
            index = s["open"][0]
            status += compose("duels_puzzles.pairs_view_line_2").format(
                value1=index + 1, value2=s["deck"][index]
            )
        elif s["open"]:
            status += compose("duels_puzzles.pairs_view")
        elif s["matched"]:
            status += compose("duels_puzzles.pairs_view_2")
        else:
            status += compose("duels_puzzles.pairs_view_3")
    elif len(s["matched"]) == 16:
        status += compose("duels_puzzles.pairs_view_4")
    else:
        status += compose("duels_puzzles.pairs_view_5")
    keys, grid = [], []
    for index, card in enumerate(s["deck"]):
        if index in s["matched"]:
            keys.append(("✓", "-"))
            grid.append("🟩" + card)
        elif index in s["open"] or finished:
            keys.append((card, "-" if len(s["open"]) == 1 else str(index)))
            grid.append(card)
        else:
            keys.append((str(index + 1), str(index)))
            grid.append(str(index + 1))
    return View(
        status,
        [] if finished else [keys[i : i + 4] for i in range(0, 16, 4)],
        [grid[i : i + 4] for i in range(0, 16, 4)],
        [compose("duels_puzzles.pairs_view_line_3").format(value1=scores(s))],
    )


PAIRS = Game(
    "pairs",
    source("games.duels.pairs.title"),
    "🍒",
    "board",
    source("games.duels.pairs.summary"),
    source("games.duels.pairs.rules"),
    _pairs_new,
    _pairs_view,
    _pairs_play,
)


_NIM_LIMIT = 3
_NIM_WIDTH = 10
_NIM_LEGACY_WIDTH = 6


def _nim_new() -> State:
    return {
        "piles": RNG.sample(range(7, _NIM_WIDTH + 1), 3),
        "nim_limit": _NIM_LIMIT,
        "turn": 0,
        "last": "",
    }


def _nim_limit(s: State) -> int:
    # Boards saved before the limit existed had up to six sticks per row.
    # A short row on a new board must never switch back to the old rules.
    return s.get("nim_limit", _NIM_LEGACY_WIDTH)


def _nim_moves(s: State) -> dict[str, tuple[int, int]]:
    limit = _nim_limit(s)
    return {
        f"{'abc'[row]}{take}": (row, take)
        for row, n in enumerate(s["piles"])
        for take in range(1, min(n, limit) + 1)
    }


def _nim_example(s: State) -> str:
    """Use the same legal button on both cards. Leave at least one match on the board."""
    largest = max(s["piles"])
    letter = "АБВ"[s["piles"].index(largest)]
    take = min(2, largest, sum(s["piles"]) - 1)
    return compose("duels_puzzles.nim_example_line").format(
        letter=letter, take=take, value3=largest - take
    )


def _nim_play(s: State, p: int, action: str) -> None:
    check(s, p)
    moves = _nim_moves(s)
    if not isinstance(action, str) or action not in moves:
        if "nim_limit" in s:
            raise Invalid(source("duels.nim.take_1_to_3_from"))
        raise Invalid(source("duels.nim.not_enough_matches_in_that"))
    pile, count = moves[action]
    s["piles"][pile] -= count
    s["last"] = compose("duels_puzzles.nim_play_line").format(
        value1=SEAT[p], value2="АБВ"[pile], count=count
    )
    if not any(s["piles"]):
        s["result"] = 1 - p
    else:
        s["turn"] = 1 - p


def _nim_view(s: State) -> View:
    legacy = "nim_limit" not in s
    width = _NIM_LEGACY_WIDTH if legacy else _NIM_WIDTH
    grid = [
        [letter] + ["🔥"] * n + [""] * (width - n) for letter, n in zip("АБВ", s["piles"], strict=True)
    ]
    total = sum(s["piles"])
    lines = [compose("duels_puzzles.nim_view_line").format(total=total)]
    if "result" in s:
        lines.append(compose("duels_puzzles.nim_view_line_2").format(value1=SEAT[s["turn"]]))
        return View(
            compose("duels_puzzles.nim_view_line_3").format(value1=SEAT[s["turn"]]),
            grid=grid,
            lines=lines,
        )

    rows = [[], [], []]
    for action, (row, count) in _nim_moves(s).items():
        rows[row].append((f"{'АБВ'[row]} −{count}", action))
    rows = [row for row in rows if row]
    counts = "    ·    ".join(f"{letter} {n}" for letter, n in zip("АБВ", s["piles"], strict=True))
    if total == 1:
        instruction = compose("duels_puzzles.nim_view_line_4").format(value1=rows[0][0][0])
    elif legacy:
        instruction = source("duels.nim.this_game_uses_the_old")
    else:
        instruction = _nim_example(s)
    status = "\n".join(
        filter(
            None, (s.get("last"), counts, instruction, source("duels.nim.whoever_takes_the_last_match"))
        )
    )
    return View(status, rows, grid, lines)


NIM = Game(
    "nim",
    source("games.duels.nim.title"),
    "🔥",
    "duel",
    source("games.duels.nim.summary"),
    source("games.duels.nim.rules"),
    _nim_new,
    _nim_view,
    _nim_play,
)
