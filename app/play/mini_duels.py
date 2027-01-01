"""Small, shared duels. Sealed choices, hands and rolls stay in personal alerts."""

from html import escape

from app import locales as loc
from app.delivery.emoji_delivery import user_html
from app.games.duels.simultaneous import HAND_ICONS, winning_replies
from app.locales import msg
from app.play.mini_page import tag


def guide(key):
    return msg("mini_duels.guide." + key)


def gesture_tip(game, state, seat):
    """Only the opponent's last *revealed* gesture can inform a counter."""
    last = state["history"][-1][1 - seat]
    icons = {
        int(action): label.split()[0]
        for row in game.view(state).rows
        for label, action in row
        if action.isdigit()
    }
    replies = [icons[i] for i in winning_replies(game.key, last)]
    return msg("mini_duels.counter_" + game.key, state["scores"][seat], icons[last], *replies)


def _values(page, values):
    a, b = page.pair.icons
    return msg("mini.score", a, values[0], b, values[1])


def _round(state, limit):
    return msg("mini_duels.round", state["rounds"] + int("result" not in state), limit)


def _event(page, state):
    return escape(page.pair.translate(loc.translate(page.key, state["last"])))


def _last(page, state):
    # The engine writes this only after a complete public event. In particular,
    # a previous roll must never look like the dice currently in play.
    if state["last"]:
        lines = _event(page, state).splitlines()
        if "result" in state:
            page.line(*lines, gap=True)
        else:
            page.line("⏪ " + lines[0], gap=True)


def _numbers(page, choices, width=3):
    for pos in range(0, len(choices), width):
        page.row([page.button(n, action, "primary") for n, action in choices[pos : pos + width]])


def _rps(page, view, state, done):
    # The board already shows the score and last revealed pair.
    if page.rich:
        if not done:
            page.line(_round(state, 9))
    else:
        page.line(f"{_round(state, 9)} · {_values(page, state['scores'])}", gap=True)
        _last(page, state)
    if state["history"]:
        # Use only the revealed pairs. The current hand is never here.
        a, b = page.pair.icons
        icons = HAND_ICONS
        page.history(
            msg("mini.photo.rounds"),
            [f"{n}. {a} {icons[x]} · {b} {icons[y]}" for n, (x, y) in enumerate(state["history"], 1)],
        )
    if not done:
        prompt = "final_round" if state["rounds"] == 8 else "rps"
        page.line(msg("mini_duels." + prompt))
        if not page.overview:
            page.keys.append([page.button(label.split()[0], action) for label, action in view.rows[0]])


def _gestures(page, view, state, done):
    page.line(f"{_round(state, 9)} · {_values(page, state['scores'])}", gap=True)
    _last(page, state)
    if done:
        return
    prompt = "final_round" if state["rounds"] == 8 else page.key
    page.line(msg("mini_duels." + prompt), gap=True)
    for row in view.rows:
        # A single gesture is legible even when the translated name would clip.
        page.row(
            [
                page.button(label.split()[0], action, "primary")
                if action.isdigit()
                else page.button("💡 " + label, action)
                for label, action in row
            ]
        )


def _bullets(page, view, state, done):
    ammo = f"{escape(view.lines[0])} {_values(page, state['ammo'])}"
    page.line(_round(state, 12), ammo, *map(escape, view.lines[1:]), gap=True)
    _last(page, state)
    if done:
        if state["result"] == 2:
            page.line(msg("duels.bullets.no_hits_in_12_rounds"), gap=True)
        return
    actions = {action: label for label, action in view.rows[0]}
    if len(actions) == 1:
        prompt = msg("mini_duels.only", escape(next(iter(actions.values()))))
    elif "shoot" not in actions:
        prompt = msg("mini_duels.load")
    else:
        prompt = msg("mini_duels.fire")
    page.line(prompt, gap=True)
    other = [page.button(label, action) for action, label in actions.items() if action != "shoot"]
    if other:
        page.row(other)
    if "shoot" in actions:
        page.row([page.button(actions["shoot"], "shoot", "primary")])


def _shared_limit(page, state, resource, key, default):
    """One shared keypad can still show numbers only the other player can use."""
    remaining = state[resource]
    if 0 in remaining and all(value is None for value in state["pending"]):
        return msg(key, page.pair.icons[remaining.index(0)])
    return msg(default)


def _auction(page, view, state, done):
    ledger = list(map(escape, view.lines[-2:]))
    if state["last"]:
        ledger.append(("" if done else "⏪ ") + _event(page, state))
    page.line(*ledger, gap=True)
    if done:
        if state["scores"][0] == state["scores"][1]:
            page.line(msg("mini_duels.tiebreak"), gap=True)
        return
    rows = [button for row in view.rows for button in row]
    bids = [(label, action) for label, action in rows if action not in ("0", "all")]
    prompt = _shared_limit(
        page,
        state,
        "cash",
        "mini_duels.no_coins",
        "mini_duels.bid" if bids else "duels.auction.no_coins_left_tap_0",
    )
    lot = msg("mini_duels.lot", state["rounds"] + 1, len(state["lots"]), escape(view.lines[0]))
    options = [page.button(msg("mini_duels.pass"), "0")]
    if any(action == "all" for _, action in rows):
        options.append(page.button(msg("mini_duels.all"), "all", "danger"))
    # Keep 100 in a row of three. Place Pass and All-in on the bid line
    # to leave enough room for all 15 amounts below the previous result.
    inline = page.rich and bool(bids)
    if inline:
        prompt += " " + " ".join(map(tag, options))
    page.line(lot, prompt, gap=True)
    _numbers(page, bids, width=4)
    if not inline:
        page.row(options)


def _tug(page, view, state, done):
    a, b = page.pair.icons
    rope = "".join("🚩" if "🚩" in cell else cell.removesuffix("━") or "◻️" for cell in view.grid[0])
    page.line(_round(state, 7), f"{a} {user_html(rope)} {b}", "⚡ " + escape(view.lines[0]), gap=True)
    _last(page, state)
    if done:
        return
    moves = view.rows[0]
    prompt = "mini_duels.pull" if len(moves) > 1 else "duels.tug.out_of_energy_tap_0"
    page.line(_shared_limit(page, state, "energy", "mini_duels.no_energy", prompt), gap=True)
    _numbers(page, moves)


def face_up(view, opened):
    """Only pair numbers with pictures already shown on the public board."""
    return " · ".join(
        msg("mini_duels.card", index + 1, view.grid[index // 4][index % 4]) for index in opened
    )


def _pairs(page, view, state, done):
    tries = msg("mini_duels.tries", state["turns"] + int(not done))
    page.line(f"{tries} · {_values(page, state['scores'])}", gap=True)
    if done:
        _last(page, state)
        result = "all_8_pairs_found" if len(state["matched"]) == 16 else "no_tries_left"
        page.line(msg("duels.pairs." + result), gap=True)
        return
    if len(state["open"]) == 1:
        y, x = divmod(state["open"][0], 4)
        prompt = msg("mini_duels.match", state["open"][0] + 1, user_html(view.grid[y][x]))
    elif state["open"]:
        page.line(user_html(face_up(view, state["open"])))
        prompt = msg("mini_duels.miss")
    elif state["matched"]:
        prompt = "✅ " + _event(page, state) + " " + msg("mini_duels.again")
    else:
        prompt = msg("mini_duels.pairs")
    page.line(prompt, gap=True)
    # Keep the numbers used by the personal hints. Just-missed cards are
    # still tappable, unlike the first card of a new turn.
    for row in view.rows:
        buttons = []
        for label, action in row:
            style = "success" if label == "✓" else "primary" if action != "-" else None
            buttons.append(page.button(label, action, style, literal=True))
        page.row(buttons)


def _nim(page, view, state, done):
    if done:
        page.line(escape(view.status), gap=True)
        return
    _last(page, state)
    piles = " · ".join(
        f"{escape(row[0])} <b>{count}</b>" for row, count in zip(view.grid, state["piles"], strict=True)
    )
    last = sum(state["piles"]) == 1
    prompt = msg("mini_duels.nim_last", page.pair.icons[state["turn"]]) if last else msg("mini_duels.nim")
    page.line(msg("mini_duels.left", piles), prompt, gap=True)
    for row in view.rows:
        for pos in range(0, len(row), 3):
            page.row(
                [
                    page.button(label, action, "danger" if last else None)
                    for label, action in row[pos : pos + 3]
                ]
            )


def _bluff(page, view, state, done):
    page.line(msg("mini_duels.score", _values(page, state["scores"])), gap=True)
    _last(page, state)
    if done:
        return
    options = {action: label for row in view.rows for label, action in row}
    dice = options["?dice"] if state["offer"] else "🎲 " + options["?dice"]
    tools = [page.button(dice, "?dice")]
    if offer := state["offer"]:
        bidder = page.pair.icons[1 - state["turn"]]
        page.line(msg("mini_duels.claim", bidder, *offer), gap=True)
        tools.append(page.button(options["call"], "call", "danger"))
    numbers = [(label, action) for action, label in options.items() if action.startswith(("n", "d"))]
    if state["count"] is not None:
        prompt = msg("mini_duels.face", state["count"])
    elif not numbers:
        prompt = msg("mini_duels.highest")
    else:
        prompt = msg("mini_duels.raise" if offer else "mini_duels.count")
    page.line(prompt, gap=True)
    page.row(tools)
    _numbers(page, numbers, width=3 if state["count"] else 4)
    if "back" in options:
        page.row([page.button("↩️ " + options["back"], "back")])


def _twenty(page, view, state, done):
    hand = msg("mini_duels.hand", state["rounds"] + int(not done))
    page.line(f"{hand} · {_values(page, state['scores'])}", gap=True)
    _last(page, state)
    if done:
        page.line(*(escape("  ".join(filter(None, row))) for row in view.grid), gap=True)
        return
    if any(state["stood"]):
        prompt = msg("mini_duels.stood", page.pair.icons[state["stood"].index(True)])
    else:
        prompt = msg("mini_duels.draw")
    page.line(escape(view.lines[-1]), prompt, gap=True)
    hand_label, hand_action = view.rows[0][0]
    page.row([page.button("🔒 " + hand_label, hand_action, "primary")])
    page.row(
        [
            page.button(label, action, "success" if action == "stand" else None)
            for label, action in view.rows[1]
        ]
    )


def _unique(page, view, state, done):
    score = msg("mini_duels.score", _values(page, state["scores"]))
    if done:
        page.line(score, gap=True)
    else:
        page.line(escape(view.lines[0]), score, gap=True)
    if state["rounds"]:
        # Only completed triples are public. Highlighting a selected digit on
        # the live pad, even by disabling it, would reveal the current choice.
        rows = []
        for icon, digits in zip(page.pair.icons, state["blocked"], strict=True):
            group = " ".join(f"<b>{n}</b>" if n == state["low"] else str(n) for n in digits)
            rows.append(f"{icon} {group}")
        last = " · ".join(rows)
        if done:
            page.line(last, _event(page, state), gap=True)
        else:
            outcome = msg("mini_duels.low", state["low"]) if state["low"] else _event(page, state)
            page.line("⏪ " + last, outcome, gap=True)
    if done:
        return
    count = len(state["picks"][state["turn"]])
    prompt = ("pick", "pick_two", "pick_one", "lock")[count]
    blocked = state["blocked"][state["turn"]]
    if blocked and not count:
        prompt = "pick_next"
    page.line(msg("mini_duels.progress", count, msg("mini_duels." + prompt)), gap=True)
    for y, row in enumerate(view.rows):
        buttons = []
        for x, (label, action) in enumerate(row):
            number = 3 * y + x + 1
            if action == "-" and number in blocked:
                label = f"×{number}"
            elif action == "?mine" and len(row) == 1:
                label = "🔒 " + label
            style = "success" if action == "ok" else "primary" if action.isdigit() else None
            buttons.append(page.button(label, action, style))
        page.row(buttons)


def _balloon(page, view, state, done):
    if done:
        _last(page, state)
        page.line(
            *[
                f"{icon}  " + " + ".join(map(str, points)) + f" = <b>{sum(points)}</b>"
                for icon, points in zip(page.pair.icons, state["history"], strict=True)
            ],
            gap=True,
        )
        return
    page.line(f"{escape(view.lines[0])} · {_values(page, state['scores'])}", gap=True)
    if not state["size"]:
        _last(page, state)
    actions = {action: label for row in view.rows for label, action in row}
    if "pump" not in actions:
        prompt = "max"
    elif state["size"] < 2:
        prompt = "safe" if not state["size"] else "safe_once"
    elif "patch" in actions:
        prompt = "valve"
    else:
        prompt = "risk"
    page.line("<b>" + escape(view.lines[2]) + "</b>", msg("mini_duels." + prompt), gap=True)
    styles = {"bank": "success", "pump": "primary"}
    for action, label in actions.items():
        page.row([page.button(label, action, styles.get(action))])


_RENDERERS = {
    "rps": _rps,
    "elements": _gestures,
    "bullets": _bullets,
    "auction": _auction,
    "tug": _tug,
    "pairs": _pairs,
    "nim": _nim,
    "bluff": _bluff,
    "twenty": _twenty,
    "unique": _unique,
    "balloon": _balloon,
}
GAMES = frozenset(_RENDERERS)


def render(page, view, state, done):
    if "_retired" in state:
        # A resignation ends the match without a final reveal.
        if "scores" in state:
            page.line(msg("mini_duels.score", _values(page, state["scores"])), gap=True)
        return
    _RENDERERS[page.key](page, view, state, done)
