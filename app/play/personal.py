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
from app.play import ui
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
    hint = (
        ""
        if "result" in state
        else pair.translate(loc.translate(game.key, HINTS[game.key](game, state, seat)))
    )
    return game, pair, seat, hint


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
        view = game.view(state)
        if game.key in ("chess", "draughts", "giveaway", "pool"):
            view.coords = "chess"
    names = list(pair.names)
    names[seat] = msg("ui.you_2")
    return picture.board(
        title,
        game.category,
        game.icon,
        names,
        view if final is not None else pair.decorate(loc.local_view(game.key, view)),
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
            turn = msg("ui.your_turn") if state["turn"] == seat else pair.headline(state)
        elif state["pending"][seat] is not None:
            turn = msg("ui.choice_saved")
        else:
            turn = msg("ui.make_your_choice")
        body += msg("ui.make_your_move_in_the", user_html(turn), escape(ui.paragraphs(hint)))
        rows.append(
            [
                ui.btn(msg("ui.rules"), "hr:" + m["id"]),
                ui.menu_link("hand." + m["id"], msg("ui.refresh_2")),
            ]
        )
    rows.append([ui.menu_link("cards", msg("ui.my_games")), ui.menu_link("home", ui.HOME)])
    image = (
        ui.board_image(m, game, pair, ui.board_view(game, state, pair))
        if public_field
        else _image(game, state, pair, seat, final)
    )
    return ui.Screen(image, body, ui.markup(rows))


def listing(profile, games, index=0):
    uid = profile["uid"]
    on = profile["auto_cards"]
    rows = []
    for m in games[:PAGE_SIZE]:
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
            rows.append([ui.menu_link("room." + m["id"], icon + label)])
            continue
        game = GAMES[m["game"]]
        other = m["names"][1 - m["users"].index(uid)]
        dest = "hand." if m["inline_id"] else "resume."
        label = other if m["inline_id"] else msg("ui.practice_4")
        if m.get("direct"):
            dest, label = "room.", other
        status = "🟢 " if m["your_move"] else ""
        rows.append(
            [
                ui.menu_link(
                    dest + m["id"], f"{status}{game.icon} {loc.title(game)} · {label} · {m['steps']}"
                )
            ]
        )
    nav = []
    if index:
        nav.append(ui.menu_link(f"cards.{index - 1}", msg("ui.back")))
    if len(games) > PAGE_SIZE:
        nav.append(ui.menu_link(f"cards.{index + 1}", msg("ui.next")))
    if nav:
        rows.append(nav)
    if not games:
        rows.append([ui.choose(caption=msg("ui.invite_a_friend"))])
    rows.append(
        [
            ui.menu_link(
                "cards.off" if on else "cards.on",
                msg("ui.turn_off_automatic_cards") if on else msg("ui.turn_on_automatic_cards"),
            )
        ]
    )
    rows.append([ui.menu_link("home", ui.HOME)])
    if profile["page"] == "unavailable" or profile["page"].startswith("hand."):
        prompt = msg("ui.this_game_is_unavailable_only")
    elif any(m.get("direct") and (m["lobby"] or m["contest"]) for m in games[:PAGE_SIZE]):
        prompt = msg("play.choose_a_game_your_turn")
    elif games:
        prompt = msg("ui.choose_a_game_your_turn")
    else:
        prompt = msg("ui.no_active_games_yet")
    note = msg("ui.new_games_open_automatically_on") if on else msg("ui.automatic_cards_are_off_open")
    sub = msg("ui.automatic_cards_on") if on else msg("ui.automatic_cards_off")
    return ui.Screen(
        picture.cover(msg("ui.my_games_2"), sub),
        msg("ui.my_games_3", prompt, note),
        ui.markup(rows),
    )
