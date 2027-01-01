"""Recipient-only cards. Deliver as direct uploads, never through the shared photo cache."""

from html import escape

from app import locales as loc
from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.games.arcade import personal as arcade
from app.games.boards import personal as boards
from app.games.duels import personal as duels
from app.games.tactics import fleet
from app.games.tactics import personal as tactics
from app.graphics import picture
from app.locales import msg
from app.model import Invalid, View
from app.play import drafts, live, mini_boards, mini_duels, mini_photo, ui
from app.play.players import Players

MODULES = (arcade, boards, duels, tactics)
HINTS = {key: module.hint for module in MODULES for key in module.KEYS}
if HINTS.keys() != GAMES.keys() or len(HINTS) != sum(len(module.KEYS) for module in MODULES):
    raise RuntimeError("Register exactly one private hint per game")

PAGE_SIZE = 6


def member(m, uid):
    """Deep links identify the board. Telegram identifies the viewer."""
    return bool(
        m
        and (m["inline_id"] or m.get("direct"))
        and len(m["users"]) == 2
        and uid > 0
        and uid in m["users"]
    )


def _details(m, uid):
    if not member(m, uid):
        raise Invalid(msg("ui.only_the_two_players_can"))
    pair = Players.of(m)
    seat = m["users"].index(uid)
    game = GAMES[m["game"]]
    state = m["state"]
    hint = ""
    if "result" not in state:
        if state.get("_mini") and game.key == "echo" and len(state["order"][seat]) == 3:
            hint = mini_boards.echo_tip(state, seat)
        elif (
            state.get("_mini")
            and game.key in ("rps", "elements")
            and state["history"]
            and state["pending"][seat] is None
        ):
            hint = mini_duels.gesture_tip(game, state, seat)
        else:
            hint = loc.translate(game.key, HINTS[game.key](game, state, seat))
            if state.get("_mini") and game.key == "chess":
                hint = hint.partition("\n")[0] + "\n" + mini_photo.chess_hint(state, seat)
            elif state.get("_mini") and game.key in mini_boards.DRAUGHTS and seat == state["turn"]:
                # Keep the personal piece count and objective. The second line
                # should refer to the same targets as the shared board.
                view = ui.board_view(game, state, pair)
                hint = hint.partition("\n")[0] + "\n" + mini_boards.checker_prompt(view, state)
            elif state.get("_mini") and game.key == "pairs" and state["open"]:
                # Preserve the score and the player's task. Replace just the
                # bare numbers with the same visible faces as on the board.
                score, _, task = hint.split("\n", 2)
                cards = mini_duels.face_up(ui.board_view(game, state, pair), state["open"])
                hint = f"{score}\n{cards}\n{task}"
        hint = pair.translate(loc.coordinates.notation(hint, state.get("_axis")))
    return game, pair, seat, drafts.explain_language(m, hint)


def tip(m, uid):
    if uid > 0 and not m["inline_id"] and m["users"] == [uid, 0] and "result" not in m["state"]:
        game = GAMES[m["game"]]
        return Players.of(m).translate(loc.translate(game.key, HINTS[game.key](game, m["state"], 0)))
    return _details(m, uid)[3]


def popup(m, uid):
    if not m["inline_id"] and not m.get("direct"):
        return tip(m, uid)
    game, pair, seat, hint = _details(m, uid)
    identity, turn = pair.personal(m["state"], seat).split("\n", 1)
    if game.key == "cipher" and hint:
        identity += "\n" + hint.splitlines()[0]
    return f"{identity}\n\n{turn}"


def _image(game, state, pair, seat, final=None):
    title = loc.title(game)
    if final is not None:
        view = final
    elif game.key == "fleet":
        title = msg("ui.your_fleet_2")
        view = fleet.defense(state, seat)
    elif game.key == "radio":
        title = msg("ui.mine_map") if seat == 0 else msg("ui.current_map")
        view = tactics.radar_view(state, seat)
    elif game.key == "mines":
        view = tactics.mine_view(state, seat)
    elif game.key == "bluff":
        title = msg("ui.your_dice")
        view = View(
            "", grid=[[str(d) for d in state["dice"][seat]]], lines=[msg("ui.your_opponent_has_5_more")]
        )
    elif game.key == "twenty":
        title = msg("ui.your_cards")
        cards = state["hands"][seat]
        view = View(
            "",
            grid=[cards[i : i + 5] for i in range(0, len(cards), 5)],
            lines=[msg("ui.aim_for_21_without_going")],
        )
    elif game.key == "keys":
        title = msg("ui.your_key")
        slot = state["positions"][seat]
        letters = [""] * len(state["word"])
        letters[slot] = "🟩" + state["word"][slot].upper()
        view = View("", grid=[letters], lines=[state["hints"][seat]])
    elif game.key == "cipher":
        title = msg("ui.your_code")
        view = View(
            "", grid=[list(state["codes"][seat])], lines=[msg("ui.must_guess_this", pair.icons[1 - seat])]
        )
    else:
        view = live.orient(game.view(state), state)
    names = list(pair.names)
    names[seat] = msg("ui.you_2")
    return picture.board(
        title,
        game.category,
        game.icon,
        names,
        view
        if final is not None
        else pair.decorate(loc.local_view(game.key, view, axis=state.get("_axis"))),
        state.get("_step", 0),
        result=state.get("result"),
        cipher=final is not None and game.key == "cipher",
        turn=state.get("turn"),
        ready=tuple(v is not None for v in state.get("pending", [])),
        icons=pair.icons,
        viewer=seat,
        compact=True,
    )


def screen(m, uid, *, public_field=False):
    game, pair, seat, hint = _details(m, uid)
    state = m["state"]
    identity = msg("ui.you_3") + pair.label(seat)
    other = msg("ui.teammate") if game.cooperative else msg("ui.opponent")
    body = (
        f"{game.icon} <b>{escape(loc.title(game))}</b>\n\n"
        f"{user_html(identity)}\n{other}  {user_html(pair.label(1 - seat))}\n\n"
    )
    rows = []
    final = None
    if "result" in state:
        final = ui.board_view(game, state, pair)
        result = state["result"]
        outcome = ui.result_line(result, [pair.label(0), pair.label(1)])
        if result in (0, 1):
            outcome = msg("ui.you_won") if result == seat else msg("ui.your_opponent_won")
        body += f"<b>{outcome}</b>\n\n{(user_html if '_retired' in state else escape)(ui.paragraphs(final.status))}".rstrip()
    else:
        if "turn" in state:
            ready = state["turn"] == seat
            turn = msg("ui.your_turn") if ready else pair.headline(state)
        else:
            ready = state["pending"][seat] is None
            turn = (
                msg("ui.make_your_choice")
                if ready
                else msg("ui.choice_saved_waiting_for", pair.label(1 - seat))
            )
        footer = msg("ui.card_play" if ready else "ui.card_wait")
        body += f"<b>{user_html(turn)}</b>\n\n{escape(ui.paragraphs(hint))}\n\n<i>{footer}</i>"
        rows.append(
            [
                ui.btn(msg("ui.rules"), "hr:" + m["id"]),
                ui.menu_link("hand." + m["id"], msg("ui.refresh_2")),
            ]
        )
    rows.append([ui.back()])
    image = (
        ui.board_image(m, game, pair, ui.board_view(game, state, pair))
        if public_field
        else _image(game, state, pair, seat, final)
    )
    return ui.Screen(image, body, ui.markup(rows))


def listing(profile, games, index=0):
    uid = profile["uid"]
    on = profile["auto_cards"]
    lines, choices, rows = [], [], []
    for number, m in enumerate(games[:PAGE_SIZE], 1):
        if m.get("direct") and (m["lobby"] or m["contest"]):
            from app.club import contests
            from app.play import rooms

            c = m["contest"]
            if m["lobby"]:
                label = rooms.name(m["lobby"]) + msg("play.lobby_2")
            else:
                label = contests.event_heading(c)
                if c["kind"] == "series":
                    label += "  " + contests.series_line(c)
                if c["closed"]:
                    label += msg("play.next")
            icon = "🟢 " if m["your_move"] else "🏆 "
            lines.append(f"{number}. {icon}{escape(label)}")
            choices.append(ui.menu_link("room." + m["id"], f"{icon}{number}"))
            continue
        game = GAMES[m["game"]]
        other = m["names"][1 - m["users"].index(uid)]
        dest = "hand." if m["inline_id"] else "resume."
        label = other if m["inline_id"] else msg("ui.practice_4")
        if m.get("direct"):
            dest, label = "room.", other
        status = "🟢 " if m["your_move"] else ""
        lines.append(
            f"{number}. {status}{game.icon} <b>{escape(loc.title(game))}</b> · {user_html(label)} · {m['steps']}"
        )
        choices.append(ui.menu_link(dest + m["id"], f"{status or game.icon + ' '}{number}"))
    if choices:
        rows.append(choices)
    elif not index:
        rows.append([ui.choose(caption=msg("ui.invite_a_friend"))])
    if choices:
        rows.insert(0, [ui.pick("cards", msg("nav.my_games"), style="primary")])
    rows.append([ui.toggle(msg("nav.auto_cards"), on, "p:cards.off" if on else "p:cards.on")])
    rows.append([ui.back()])
    if profile["page"] == "unavailable" or profile["page"].startswith("hand."):
        prompt = msg("ui.this_game_is_unavailable_only")
    elif any(m.get("direct") and (m["lobby"] or m["contest"]) for m in games[:PAGE_SIZE]):
        prompt = msg("play.choose_a_game_your_turn")
    elif games:
        prompt = msg("ui.choose_a_game_your_turn")
    else:
        prompt = msg("ui.no_active_games_yet")
    if lines:
        prompt += "\n\n" + "\n\n".join(lines)
    note = msg("ui.new_games_open_automatically_on") if on else msg("ui.automatic_cards_are_off_open")
    sub = msg("ui.automatic_cards_on") if on else msg("ui.automatic_cards_off")
    body = msg("ui.my_games_3", prompt, note)
    return ui.Screen(
        picture.cover(msg("ui.my_games_2"), sub),
        body,
        ui.markup(rows),
        rich=ui.rich_body(body),
    )
