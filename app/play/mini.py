"""One compact Telegram message per duel, with a native keyboard fallback."""

from html import escape

from app import locales as loc
from app import studio_emoji
from app.catalog import GAMES as CATALOG
from app.delivery.emoji_delivery import user_html
from app.locales import msg
from app.play import (
    mini_arcade,
    mini_boards,
    mini_duels,
    mini_originals,
    mini_photo,
    mini_tactics,
    mini_words,
    ui,
)
from app.play.mini_originals import relative_clue
from app.play.mini_page import MARK_GAMES, Page, callback_data
from app.play.players import Players

__all__ = [
    "GAMES",
    "MARK_GAMES",
    "callback_data",
    "enabled",
    "guide",
    "relative_clue",
    "render",
    "supported_games",
]

_FAMILIES = (mini_originals, mini_boards, mini_duels, mini_words, mini_tactics, mini_arcade)
_LAYOUT = {key: module for module in _FAMILIES for key in module.GAMES}
GAMES = frozenset(_LAYOUT)
if GAMES != CATALOG.keys() or len(GAMES) != sum(len(module.GAMES) for module in _FAMILIES):
    raise RuntimeError("Register one Mini layout per game")


def enabled(m):
    return m.get("game") in GAMES and m.get("state", {}).get("_mini") in ("rich", "keys")


def supported_games():
    return msg("mini.settings.supported", len(GAMES))


def _header(page, game, state, view, labels):
    icon = "♞" if game.key == "chess" else game.icon
    title = f"<b>{icon} {escape(loc.title(game))}</b>"
    if state.get("_practice"):
        title += ("<br>" if page.rich else "\n") + msg("nav.warning")
    elif page.bot:
        title += " · ⚠️ <b>" + msg("nav.unranked") + "</b>"
    if mini_photo.choosing(page, state):
        title += " · " + mini_photo.prompt(state)
    if game.key == "mines":
        a, b = page.pair.icons
        left, right = state["scores"]
        title += " · " + msg("mini.score", a, left, b, right)
    if "result" in state:
        winner = state["result"]
        lead = msg("ui.winner") + labels[winner] if winner in (0, 1) else ui.result_line(winner, [])
        page.line(title, f"<b>{lead}</b>")
        if "_retired" in state:
            page.line(user_html(view.status))
        return
    if "turn" in state:
        lead = msg("mini.turn", labels[state["turn"]])
        if game.key == "chess":
            side = msg("mini.photo.black" if state["turn"] else "mini.photo.white")
            lead = f"⏩ {side} · {labels[state['turn']]}"
        if game.key == "radio":
            # The photo is inserted after the first paragraph. Keep the turn next to the controls.
            page.line(title)
            page.line(f"<b>{lead}</b>")
            return
        if game.key in mini_photo.GAMES:
            page.line(title, f"<b>{lead}</b>")
            return
    elif any(choice is not None for choice in state["pending"]):
        # Index explicitly, as a valid gesture or a passing bid may be zero.
        waiting = state["pending"].index(None)
        lead = msg("mini.wait", labels[1 - waiting], labels[waiting])
    else:
        # The score uses animals. Show who owns each one before the first
        # choice, including the host/guest suffix for identical names.
        # Agreeing on a joint dig or word is part of the puzzle. Other
        # simultaneous games, including Wave, rely on independent choices.
        heading = "mini.team_choice" if game.key in ("dig", "fifth") else "ui.both_choose_in_secret"
        if game.key in mini_photo.GAMES and page.rich:
            page.line(title, f"<b>{msg(heading)}</b>")
        else:
            page.line(title, "", f"<b>{msg(heading)}</b>", " · ".join(labels))
        return
    page.line(title, "", *(f"<b>{part}</b>" for part in lead.splitlines()))


def guide(m):
    key = m["game"]
    if key == "fifth" and m["state"].get("_lexicon") == "zh":
        return msg("mini_words.fifth_han")
    return _LAYOUT[key].guide(key)


def _help(page, labels, username, m):
    mid = m["id"]
    rules = page.button(msg("ui.rules"), "!rules")
    example = page.button(msg("mini.example"), "!example")
    sync = page.button(msg("mini.refresh"), "!sync")
    card = (
        [ui.btn(msg("mini.hand"), url=f"https://t.me/{username}?start=match_{mid}")] if username else []
    )
    if page.rich:
        summary = msg("mini.help")
        if mini_photo.choosing(page, m["state"]) and (last := m["state"]["last"]):
            summary += " · " + msg("mini.photo.last", user_html(last))
        page.blocks.append(f"<details><summary>{summary}</summary>")
        if page.key == "mines":
            page.line(msg("mini.photo.mine_tiles"))
        page.line(escape(guide(m)))
        if page.key == "radio":
            page.line(msg("mini_tactics.radio_detail"), gap=True)
        if page.key in mini_words.GAMES:
            page.line(msg("mini_words.alphabet"), gap=True)
        if "turn" in m["state"] or page.key in mini_photo.GAMES:
            page.line(*labels, gap=True)
        if page.extra:
            page.row(page.extra)
        if not page.preview:
            page.row([rules, example])
            page.row([sync, *card])
        page.blocks.append("</details>")
    else:
        page.keys.append([rules, example, *card, page.button("↻", "!sync")])


def _round_controls(page, toggle):
    if page.overview and page.key in mini_photo.GAMES:
        actions = [toggle]
        if page.key == "cipher":
            actions.append(page.button(msg("mini.code"), "?code"))
        elif page.key == "fleet":
            actions.extend(mini_tactics.fleet_tools(page))
        elif page.key == "radio":
            actions.extend(mini_tactics.radio_tools(page))
        elif page.key == "wave" and not page.preview:
            actions.append(page.button(msg("mini.photo.word"), "input"))
        page.keys.append(actions)
        return None
    return toggle


def _footer(page, m, labels, username):
    pilot = page.key in mini_photo.GAMES
    if pilot:
        toggle = mini_photo.toggle(page, m["state"])
    else:
        toggle = (
            page.button(msg("mini.keys"), "!keys")
            if page.rich
            else page.button(msg("mini.rich"), "!rich")
        )
    done = "result" in m["state"]
    if page.preview:
        if not done:
            if page.rich:
                _help(page, labels, None, m)
            if button := _round_controls(page, toggle):
                page.keys.append([button])
        return
    practice = m["state"].get("_practice")
    if practice or page.bot:
        if not done:
            _help(page, labels, username, m)
            toggle = _round_controls(page, toggle)
            tools = [page.button(msg("ui.who_am_i"), "!who"), page.button(msg("mini.tip"), "!tip")]
            if toggle:
                tools.append(toggle)
            if not practice and not page.training:
                tools.append(page.button(msg("ui.resign"), "!give", "danger"))
            page.keys.append(tools)
        elif not practice:
            retry = msg("ui.try_again")
            button = (
                ui.menu_link("train." + page.key, retry, "success")
                if page.training
                else page.button(retry, "!again", "success")
            )
            page.keys.append([button, page.button(msg("ui.rules"), "!rules")])
        if practice:
            page.keys.append(
                [
                    page.button(msg("nav.reset"), "!reset"),
                    ui.btn(msg("nav.search"), switch_inline_query_current_chat=msg("ui.practice_2")),
                ]
            )
        if page.training:
            page.keys.append([ui.back()])
        return
    who = page.button(msg("ui.who_am_i"), "!who")
    if done:
        if m.get("replay") is not None:
            page.line(msg("ui.wants_a_rematch", labels[m["replay"]]).strip(), gap=True)
        again = msg("ui.accept_rematch") if m.get("replay") is not None else msg("ui.rematch")
        page.keys.extend(
            [
                [
                    page.button(again, "!again", "success"),
                    ui.btn(msg("mini.more"), switch_inline_query_current_chat=""),
                    page.button(msg("ui.my_score"), "!score"),
                ],
                [page.button(msg("ui.rules"), "!rules"), who, *([toggle] if toggle else [])],
            ]
        )
        return
    _help(page, labels, username, m)
    toggle = _round_controls(page, toggle)
    # A collapsed guide must never hide personal help, the way out or the
    # fallback on clients without rich message support. Keep both modes alike.
    page.keys.append(
        [
            who,
            page.button(msg("mini.tip"), "!tip"),
            *([toggle] if toggle else []),
            page.button(msg("ui.resign"), "!give", "danger"),
        ]
    )


def render(m, username, *, fallback=False):
    game, state = CATALOG[m["game"]], m["state"]
    pair = Players.of(m)
    image = mini_photo.wants_image(m) and not fallback
    rich = game.key in mini_photo.GAMES or state["_mini"] == "rich"
    page = Page(m, rich and not fallback, pair)
    view = ui.board_view(game, state, pair)
    labels = [f"{pair.icons[i]} {user_html(pair.names[i])}" for i in (0, 1)]
    _header(page, game, state, view, labels)
    if image and game.key in mini_photo.BELOW_TITLE:
        # Keep the title as a separate paragraph for the in-message board.
        page.blocks.append("")
    if fallback and mini_photo.wants_image(m):
        page.line(msg("mini.photo.no_image"))
    _LAYOUT[game.key].render(page, view, state, "result" in state)
    _footer(page, m, labels, username)
    screen = page.screen()
    if game.key in mini_photo.GAMES:
        screen.keyboard = studio_emoji.BoardKeyboard(
            inline_keyboard=page.keys,
            board_game=game.key,
            black_to_move=game.key == "chess" and state.get("turn") == 1,
        )
    if image:
        screen.image, screen.slide = mini_photo.fields(page, view, state, loc.title(game))
    return screen


def private_panel(m):
    """Use the same game and actions in a private training panel or settings sample."""
    game, state = CATALOG[m["game"]], m["state"]
    page = render(m, None)
    if state["_mini"] == "rich" or game.key in mini_photo.GAMES:
        # Keep a readable caption and native navigation if Rich delivery fails.
        page.rich = page.text
        pair = Players.of(m)
        lead = (
            ui.result_line(state["result"], pair.names)
            if "result" in state
            else user_html(pair.headline(state, not m.get("preview")))
        )
        page.text = f"<b>{escape(loc.title(game))}</b>\n\n{lead}"
        if not m.get("preview"):
            page.text += "\n\n⚠️ " + msg("nav.unranked")
    if not page.image:
        pair = Players.of(m)
        page.image = ui.board_image(m, game, pair, ui.board_view(game, state, pair), compact=False)
    return page
