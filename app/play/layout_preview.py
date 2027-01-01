"""Private, unranked layout samples. No match, invitation, chat or score writes."""

import asyncio
import re
from copy import deepcopy

from app import db
from app import locales as loc
from app.catalog import GAMES
from app.games.duels import wordsets
from app.locales import msg
from app.management import audience
from app.model import Invalid
from app.play import drafts, layouts, mini, players, ui

_BUTTON = re.compile(r"d:([A-Za-z0-9_-]{12}):([0-9]{1,8}):(.{1,25})")


# Short legal sequences for demonstrating a position, never a saved player's match.
_OPENINGS = {
    "ttt": "b2 a3 c3 a1",
    "tttfour": "b2 c3 b3 a3 b1 b4 a2",
    "tttfive": "c3 d3 d4 b2 c4 b4 c2 c1",
    "gomoku": "d4 e4 e5 c3 d5 c5 d3 d2 e3 f3 f4 c4",
    "echo": "a1 b2 a3 a2 c2 b1",
    "misere": "a3 b3 c1 c3 a2",
    "four": "4 3 4 4 2 3 3 5 5 6 4 3",
    "fifth": "0 1",
    "chess": "se2 me2e4 se7 me7e5 sg1 mg1f3 sb8 mb8c6 sf1 mf1c4 sf8 mf8c5",
    "draughts": "sc3 mc3d4 sf6 mf6e5 sd4",
    "giveaway": "se3 me3f4 sf6 mf6g5",
    "pool": "sg3 mg3h4",
    "reversi": "e6 d6 c6",
    "boxes": "h00 v00 h01 v01 h10 h21 v11 h11",
    "pairs": "3 5 9",
    "rps": "0 1 1 0 2 2",
    "bullets": "load load guard shoot",
    "auction": "10 15 20 10",
    "tug": "2 4 3 2",
    "cipher": "1 2 3 4 5 6 3 2 4 5 1 2",
    "elements": "0 2 4 1",
    "nim": "b2 c1",
    "bluff": "n3",
    "twenty": "stand",
    "unique": "2 4",
    "balloon": "pump pump bank pump",
    "radio": "n",
    "capture": "c5",
    "mines": "c14",
    "trail": "c7",
    "dig": "c4 c9",
    "ferry": "b02 b11",
    "courier": "n e",
    "snake": "right",
    "stars": "c5",
    "fake": "fact",
    "pipes": "r5 r6 r10",
}


def _opening(key, state):
    if key in _OPENINGS:
        yield from _OPENINGS[key].split()
    elif key == "fleet":
        for _ in range(2):
            sea = {i for ship in state["ships"][1 - state["turn"]] for i in ship}
            yield "c" + str(next(i for i in range(36) if i not in sea))
        yield "c" + str(state["ships"][1][0][0])
    elif key in ("slide", "sudoku", "merge", "letters"):
        for _ in range(2):
            if key == "sudoku" and (i := state["selected"]) >= 0:
                yield f"d{i}x{state['solution'][i]}"
            else:
                options = (
                    a
                    for row in GAMES[key].view(state).rows
                    for _, a in row
                    if a not in ("-", "cancel", "input") and not a.startswith("?")
                )
                if not (action := next(options, None)):
                    return
                yield action
    elif key == "clues":
        yield "text:" + state["cards"][0][0]
    elif key == "keys":
        word = state["word"]
        for guess in msg("mini.settings.guesses").split():
            if len(guess) == len(word) and guess != word:
                yield "text:" + guess
                break
    elif key == "wave":
        left, right, first, second = msg("mini.settings.associations").split()
        state["pair"] = [left, right]
        if state.get("_lexicon") == "zh":
            state["_pad"] = wordsets.BANK["wave"]["zh"][0][1]
        yield "text:" + first
        yield "text:" + second


def _demonstrate(data):
    # Rules can change and random deals can end early. Only keep playable positions.
    state = deepcopy(data["state"])
    key = data["game"]
    for action in _opening(key, state):
        try:
            _play(GAMES[key], state, _seat(state), action)
        except Invalid:
            break
        if "result" in state:
            break
        data["state"] = deepcopy(state)


def sample(key, mode):
    from app.play.service import new_round

    state = new_round(GAMES[key], 1, vocabulary=loc.language())
    state["_animals"] = ["cat", "bear"]
    return {"id": db.code(), "version": 1, "game": key, "mode": mode, "state": state}


async def open_page(conn, p, page, back):
    """Check the source page even for a valid-looking button on an obsolete keyboard."""
    current = p["page"]
    section, key, *extra = page.split(".")
    mode = extra[0] if extra else None
    invalid = Invalid(msg("play.open_settings_first"))
    if section == "layout":
        if current != "layout" or key not in layouts.CHOICES:
            raise invalid
        await conn.execute(
            "UPDATE profiles SET layout_mode=$2,classic_boards=$3 WHERE uid=$1",
            p["uid"],
            key,
            key == "classic",
        )
        return "layout", None
    if key not in GAMES:
        raise invalid
    target = "look." + key
    if section == "look":
        if not back and current != "layout":
            raise invalid
        return target, None
    catalog = current.partition("/")[0] == "game." + key
    if section == "demo" and (current == target or catalog):
        defaults = await conn.fetchval("SELECT " + layouts.RECOMMENDATIONS)
        data = sample(key, layouts.resolve(p, key, defaults))
        if catalog:
            data["catalog"] = True
            await asyncio.to_thread(_demonstrate, data)
        return page, data
    if section == "view" and current == target:
        await layouts.save(conn, p, key, mode)
        return target, None
    if not audience.admin(p["uid"]):
        raise invalid
    if section == "recommend" and (current == target or back):
        return page, None
    if mode not in layouts.MODES:
        raise invalid
    if section == "confirmview" and current == "recommend." + key:
        return page, None
    if section == "publishview" and current == f"confirmview.{key}.{mode}":
        await layouts.set_recommendation(conn, key, mode)
        return target, None
    raise invalid


def _match(data):
    state = dict(data["state"])
    if data["mode"] == "mini":
        state.setdefault("_mini", "rich")
    else:
        state.pop("_mini", None)
    return dict(
        data,
        state=state,
        preview=True,
        users=[1, 2],
        names=[msg("mini.settings.p1"), msg("mini.settings.p2")],
        inline_id="sample",
        replay=None,
        locale=loc.language(),
    )


def _next(mode):
    return layouts.MODES[(layouts.MODES.index(mode) + 1) % len(layouts.MODES)]


def screen(p):
    m = _match(p["layout_preview"])
    mode = m["mode"]
    if mode == "mini":
        page = mini.private_panel(m)
    else:
        page = ui.match_screen(m, compact=True)
    prefix = f"d:{m['id']}:{m['version']}:"
    title = msg("mini.settings.demo", layouts.label(mode))
    if page.rich:
        page.rich = ui.rich_body(title) + page.rich
    page.text = title + "\n\n" + page.text
    rows = page.keyboard.inline_keyboard
    rows.append(
        [
            ui.btn("✓ " + layouts.label(view), prefix + "!current", "success")
            if view == mode
            else ui.btn(layouts.label(view), prefix + "!switch")
            for view in layouts.MODES
        ]
    )
    restart = ui.btn(msg("mini.settings.restart"), prefix + "!restart")
    if m.get("catalog"):
        rows.append([restart, ui.back(msg("mini.settings.to_game"))])
    else:
        rows.append([ui.btn(msg("mini.settings.save", layouts.label(mode)), prefix + "!use", "primary")])
        rows.append([restart, ui.back()])
    return page


def _act(data, action):
    key, state = data["game"], data["state"]
    game = GAMES[key]
    if action == "!switch":
        data["mode"] = _next(data["mode"])
        return "", False
    if action == "!restart":
        data.update(sample(key, data["mode"]))
        return "", False
    if "result" in state:
        raise Invalid(msg("ui.game_over_play_again"))
    if action in ("!keys", "!rich") and data["mode"] == "mini":
        state["_mini"] = action[1:]
        return "", False
    if action == "!entry":
        if key == "wave" and data["mode"] == "mini" and state.get("_mini", "rich") == "rich":
            state["_mini"] = "keys"
            return "", False
        return msg("mini.settings.demo_input"), True
    seat = _seat(state)
    if action.startswith(("?", "!")):
        from app.play.service import inspect_board

        m = _match(data)
        if info := inspect_board(m, seat, m["version"], action, players.Players.of(m)):
            return info
        raise Invalid(msg("ui.button_expired"))
    if action.startswith("~"):
        hint, alert = drafts.edit(game, state, seat, action)
        if not hint.startswith("text:"):
            return hint, alert
        action = hint
        drafts.validate_word(game, state, action[5:])
    elif action in ("-", "input") or not any(
        a == action for row in game.view(state).rows for _, a in row
    ):
        raise Invalid(msg("ui.button_expired"))
    _play(game, state, seat, action)
    return "", False


def _seat(state):
    return state["turn"] if "turn" in state else state["pending"].index(None)


def _play(game, state, seat, action):
    game.play(state, seat, action)
    drafts.clear(state, seat)
    state["_step"] += 1


async def tap(conn, user, message, wire):
    from app.play.service import navigate

    button = _BUTTON.fullmatch(wire)
    if not button:
        raise Invalid(msg("ui.button_expired"))
    p = await conn.fetchrow(
        """SELECT uid,layout_preview,layout_games,layout_mode,classic_boards,settings_locale,page
               FROM profiles WHERE uid=$1 AND screen=$2 AND can_message FOR UPDATE""",
        user.id,
        message,
    )
    data = p and p["layout_preview"]
    if (
        not data
        or p["page"] != "demo." + data["game"]
        or (button[1], int(button[2])) != (data["id"], data["version"])
    ):
        raise Invalid(msg("ui.button_expired"))
    with loc.using(p["settings_locale"] or loc.language()):
        # The Rich wire representation uses the same ASCII encoding as a live turn.
        action = mini.callback_data("g" + wire[1:]).split(":", 3)[3]
        if action == "!current":
            return "✓ " + layouts.label(data["mode"]), False
        if action == "!use":
            if data.get("catalog"):
                raise Invalid(msg("ui.button_expired"))
            await layouts.save(conn, p, data["game"], data["mode"])
            await navigate(conn, user, "back", message)
            return msg("mini.settings.applied", layouts.label(data["mode"])), False
        try:
            result = _act(data, action)
        except Invalid as error:
            raise Invalid(loc.translate(data["game"], str(error))) from error
        # Text-key drafts update only their receipt, allowing consecutive letters.
        redraw = not result[0]
        if redraw:
            data["version"] += 1
        await conn.execute(
            "UPDATE profiles SET layout_preview=$2,updated=now() WHERE uid=$1", user.id, data
        )
        if redraw:
            await db.enqueue(conn, "p:" + str(user.id))
        return result
