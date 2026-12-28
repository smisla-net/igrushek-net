"""Telegram presentation. Only View objects, public names and scores appear on a card."""

from dataclasses import dataclass
from html import escape

from aiogram.types import (
    DisabledButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
)
from aiogram.types import InlineKeyboardButton as Button

from app import locales as loc
from app.catalog import ALL, GAMES, TRAIN, next_games, search
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.graphics.rendering import Artwork
from app.locales import msg, t
from app.locales.resources import source
from app.model import Game, View
from app.play import drafts, live, players
from app.play.players import ANIMALS, Players, public_rules

CAT_LABELS = {
    "board": source("ui.boards"),
    "duel": source("ui.duels"),
    "word": source("ui.words"),
    "coop": source("ui.co_op"),
    "solo": source("ui.puzzles"),
}
HOME = source("ui.home")
PER_PAGE = 7
_CELL = Button(text="·", callback_data="-", style=None)


@dataclass
class Screen:
    image: bytes | Artwork
    text: str
    keyboard: InlineKeyboardMarkup
    cache_key: str | None = None


@dataclass
class PrivateMap:
    fallback: str
    view: View
    seat: int
    pair: Players | None = None

    def render(self):
        pair = self.pair or Players([msg("ui.player"), msg("ui.player")], ("🐻", "🦊"))
        names = list(pair.names)
        names[self.seat] = msg("ui.you")
        return picture.board(
            msg("ui.your_fleet"),
            "duel",
            "⚓",
            names,
            pair.decorate(loc.local_view("fleet", self.view)),
            0,
            turn=self.seat,
            private=True,
            icons=pair.icons,
        )


def btn(text, data=None, style=None, **kwargs):
    if data is not None and len(data.encode()) > 64:
        raise ValueError("callback too large")
    # Thousands of simple cells can change together. Copy the file-free
    # button shape without rebuilding all of aiogram's nested defaults.
    if data is not None and not kwargs and isinstance(text, str) and style is None:
        return _CELL.model_copy(update={"text": text, "callback_data": data})
    return Button(text=text, callback_data=data, style=style, **kwargs)


def markup(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def choose(key="", caption=None):
    return btn(
        t(caption) if caption is not None else msg("ui.choose_chat"),
        style="primary",
        switch_inline_query=key,
    )


def menu_link(page, text, style=None):
    return btn(t(text) if page == "home" else text, "p:" + page, style)


def menu(profile, username):
    page = profile["page"]
    fav = profile["fav"]
    rows = []
    home = menu_link("home", HOME)

    def screen(title, sub, body, icon="", theme="board", *, game_key=""):
        return Screen(
            picture.cover(title, sub, icon, theme, game_key=game_key),
            body,
            markup(rows),
            page
            if page not in ("stats", "fav", "animal") and not page.startswith(("find.", "cat.fav."))
            else None,
        )

    if page == "animal":
        choice = profile.get("animal")
        current = players.animal_label(choice) if choice in players.ALL_ANIMALS else msg("ui.random")
        options = [
            menu_link(
                "animal." + key,
                ("✓ " if key == choice else "") + icon,
                "success" if key == choice else None,
            )
            for key, (icon, _) in ANIMALS.items()
        ]
        rows.extend(options[i : i + 4] for i in range(0, len(options), 4))
        rows.append(
            [
                menu_link(
                    "animal.random",
                    msg("ui.random_animal"),
                    "success" if choice not in players.ALL_ANIMALS else None,
                )
            ]
        )
        rows.append([menu_link("stats", msg("ui.results")), home])
        return screen(
            msg("ui.my_animal"),
            current,
            msg("ui.my_animal_pick_an_icon", current),
        )
    if page.startswith("game."):
        g = GAMES.get(page.partition("/")[0].split(".")[1])
        if g:
            rows.append([choose(g.key, msg("ui.invite_a_friend"))])
            if g.key in TRAIN:
                rows.append([menu_link("train." + g.key, msg("ui.practice"))])
            rows.append(
                [
                    menu_link(
                        "fav." + g.key,
                        msg("ui.remove_favorite") if g.key in fav else msg("ui.add_favorite"),
                    )
                ]
            )
            rows.append([example_button(g)])
            back = page.partition("/")[2] or "cat." + g.category + ".0"
            rows.append([menu_link(back, msg("ui.back_to_list")), home])
            return screen(
                loc.title(g),
                msg("ui.two_players") + t(picture.CATS[g.category]),
                msg(
                    "ui.tap_invite_a_friend_and",
                    g.icon,
                    escape(loc.title(g)),
                    escape(public_rules(loc.rules(g))),
                    username,
                    g.key,
                ),
                g.icon,
                g.category,
                game_key=g.key,
            )
    if page == "help":
        rows.extend(
            [
                [choose(), choose(msg("ui.practice_2"), msg("ui.warm_up_for_two"))],
                [menu_link("cat.all.0", msg("ui.games")), home],
            ]
        )
        return screen(
            msg("ui.how_to_play"),
            msg("ui.two_players_one_chat"),
            msg("ui.start_a_game_in_a", username, username, username) + "\n\n" + msg("play.studio_link"),
            "💬",
            "coop",
        )
    if page.startswith(("cat.", "find.")) or page == "fav":
        if page.startswith("cat.") and not page.startswith("cat.fav."):
            _, category, n = page.split(".")
            n = int(n)
            games = search("") if category == "all" else [g for g in ALL if g.category == category]
            title = t(picture.CATS.get(category, source("ui.all_games")))
            icon = {"board": "♟️", "word": "💬", "coop": "🤝", "duel": "⚡"}.get(category, "🎲")
            prefix = f"cat.{category}."
        elif page == "fav" or page.startswith("cat.fav."):
            games = [GAMES[k] for k in fav if k in GAMES]
            title, icon, category, n, prefix = (
                msg("ui.favorites"),
                "⭐",
                "board",
                0 if page == "fav" else int(page.split(".")[-1]),
                "cat.fav.",
            )
        else:
            games = search(page[5:])[:PER_PAGE]
            title, icon, category, n, prefix = msg("ui.search"), "🔎", "word", 0, ""
        pages = max(1, (len(games) + PER_PAGE - 1) // PER_PAGE)
        n = min(max(0, n), pages - 1)
        for g in games[n * PER_PAGE : (n + 1) * PER_PAGE]:
            back = "fav" if page == "fav" else page if page.startswith("cat.") else "cat.all.0"
            rows.append([menu_link(f"game.{g.key}/{back}", f"{g.icon}  {loc.title(g)}")])
        if pages > 1:
            rows.append(
                [
                    menu_link(prefix + str((n - 1) % pages), "‹"),
                    btn(f"{n + 1} / {pages}", "-"),
                    menu_link(prefix + str((n + 1) % pages), "›"),
                ]
            )
        rows.append([menu_link("random", msg("ui.random_game")), home])
        hint = (
            msg("ui.pick_a_game_or_type")
            if games
            else (msg("ui.open_a_game_and_tap") if page == "fav" else msg("ui.no_match_try_fleet_or"))
        )
        if not games:
            rows.insert(0, [menu_link("cat.all.0", msg("ui.all_games"), "primary")])
        return screen(
            title,
            msg("ui.page_of", n + 1, pages) if games else msg("ui.nothing_here_yet"),
            f"{icon} <b>{title}</b>\n\n{hint}",
            icon,
            category,
        )
    rows = [
        [
            menu_link("cat.all.0", msg("ui.all_games_2", len(ALL)), "primary"),
            menu_link("random", msg("ui.random_2")),
        ]
    ]
    rows.append(
        [
            menu_link("club", msg("play.game_club"), "primary"),
            menu_link("daily", msg("play.daily_game")),
        ]
    )
    cats = [
        menu_link("cat." + cat + ".0", t(name))
        for cat, name in CAT_LABELS.items()
        if any(g.category == cat for g in ALL)
    ]
    rows.extend(cats[i : i + 2] for i in range(0, len(cats), 2))
    rows.extend(
        [
            [menu_link("fav", msg("ui.favorites_2")), menu_link("stats", msg("ui.results"))],
            [menu_link("animal", msg("ui.my_animal_2")), menu_link("help", msg("ui.how_to_play"))],
            [menu_link("cards", msg("ui.my_games")), choose()],
        ]
    )
    controls = [menu_link("settings", msg("play.settings"))]
    if profile.get("is_admin"):
        controls.append(btn(msg("admin.open"), "a:home"))
    rows.append(controls)
    return screen(
        msg("ui.what_shall_we_play"),
        msg("ui.pick_a_game_and_invite"),
        "🎲 " + msg("ui.igrushek_net_games_for_two", len(ALL), username),
    )


def paragraphs(value: str) -> str:
    """Space out caption blocks while keeping lists and long logs compact."""
    lines = value.strip().splitlines()
    blocks = []
    for line in lines:
        if not line:
            continue
        if blocks and (
            line.startswith(("• ", msg("ui.exact"))) or (line[:3].isdigit() and " → " in line)
        ):
            blocks[-1] += "\n" + line
        else:
            blocks.append(line)
    return "\n\n".join(blocks)


def example_button(g):
    return btn(msg("ui.example"), "ex:" + g.key)


def invitation(g: Game, name, training=False, practice=False):
    if practice:
        return msg(
            "ui.warm_up_invites_you_to",
            g.icon,
            escape(loc.title(g)),
            escape(loc.summary(g)),
            user_html(name),
        )
    if training:
        return msg(
            "ui.practice_is_playing_against_the",
            escape(loc.title(g)),
            user_html(name),
            escape(loc.summary(g)),
        )
    return msg(
        "ui.invites_you_to_play_tap",
        g.icon,
        escape(loc.title(g)),
        user_html(name),
        escape(loc.summary(g)),
    )


def invite_buttons(g, key, training):
    return markup(
        [
            [
                btn(msg("ui.start_practice") if training else msg("ui.join"), key, "success"),
                example_button(g),
                btn(msg("ui.rules"), "r:" + g.key),
            ]
        ]
    )


def offers(games, name, code, thumbs, training=False, practice=False):
    results = []
    for g in games:
        key = f"j:{code}:{g.key}"
        results.append(
            InlineQueryResultArticle(
                id=key,
                title=loc.title(g)
                + (msg("ui.practice_3") if training else msg("ui.warm_up") if practice else ""),
                description=("" if training else msg("ui.co_op_2") if g.cooperative else msg("ui.duel"))
                + loc.summary(g),
                thumbnail_width=256 if g.key in thumbs else None,
                thumbnail_height=256 if g.key in thumbs else None,
                thumbnail_url=thumbs.get(g.key),
                input_message_content=InputTextMessageContent(
                    message_text=invitation(g, name, training, practice), parse_mode="HTML"
                ),
                reply_markup=invite_buttons(g, key, training),
            )
        )
    return results


def result_line(result, names):
    if result is None:
        return ""
    if result == 2:
        return msg("ui.draw")
    if result == 3:
        return msg("ui.you_won_together")
    if result == 4:
        return msg("ui.try_again_next_time")
    return msg("ui.winner") + (
        user_html(names[result]) if " " in names[result] else escape(names[result])
    )


def word_rows(g, state, act, private):
    extra = []
    if not drafts.typing(g, state):
        extra = [[act(msg("ui.guess_word"), "~open", "primary")]]
    else:
        if g.key == "letters":
            extra.append([act(msg("ui.pick_one_letter"), "~back")])
        keys = [[act(c, "~" + c.lower()) for c in row] for row in drafts.LAYOUT]
        keys.extend(
            [
                [
                    act("Ё", "~ё"),
                    act("⌫", "~del"),
                    act(msg("ui.clear"), "~clear"),
                    act(msg("ui.my_word"), "~show"),
                ],
                [act(msg("ui.confirm"), "~ok", "success")],
            ]
        )
        extra.extend(keys)
    if not private:
        extra[-1].append(act(msg("ui.type_instead"), "input"))
    return extra


def next_screen(choice, labels, act):
    """Stay on the same inline message. Starting a new round requires two players."""
    if "game" in choice:
        game = GAMES[choice["game"]]
        sender = user_html(labels[choice["seat"]])
        receiver = user_html(labels[1 - choice["seat"]])
        text = msg(
            "ui.proposes_a_ranked_game_tap",
            game.icon,
            escape(loc.title(game)),
            sender,
            escape(loc.summary(game)),
            receiver,
        )
        return Screen(
            picture.cover(
                loc.title(game), msg("ui.another_game"), game.icon, game.category, game_key=game.key
            ),
            text,
            markup(
                [
                    [
                        act(msg("ui.join"), "!accept." + choice["token"], "success"),
                        example_button(game),
                        btn(msg("ui.rules"), "r:" + game.key),
                    ],
                    [act(msg("ui.back_to_results"), "!close")],
                ]
            ),
        )
    page = choice["page"]
    games = next_games(page)
    rows = [[act(f"{game.icon}  {loc.title(game)}", "!offer." + game.key)] for game in games]
    pages = (len(ALL) + 8) // 9
    rows.append(
        [
            act(msg("ui.back"), f"!pick.{(page - 1) % pages}"),
            btn(f"{page + 1} / {pages}", disabled=DisabledButton()),
            act(msg("ui.next"), f"!pick.{(page + 1) % pages}"),
        ]
    )
    rows.append([act(msg("ui.back_to_results"), "!close")])
    return Screen(
        picture.cover(msg("ui.play_again"), msg("ui.pick_a_game"), "🎲"),
        msg("ui.what_shall_we_play_pick"),
        markup(rows),
    )


def board_view(g, state, pair):
    """Shared public board, including safe resignation and final summaries."""
    if "_retired" in state:
        view = pair.decorate(
            loc.local_view(g.key, g.view({k: v for k, v in state.items() if k != "result"}))
        )
        view.status = msg("ui.resigned", pair.label(state["_retired"]))
        view.lines = [view.status]
        if g.key == "cipher":
            view.grid.pop()  # discard the unfinished draft on resignation
    else:
        view = pair.decorate(loc.local_view(g.key, g.view(state)))
    if g.key in ("chess", "draughts", "giveaway", "pool"):
        view.coords = "chess"
    return view


def match_screen(m, username=None, *, controls_only=False, compact=False):
    g = GAMES[m["game"]]
    names = m["names"]
    state = m["state"]
    mid = m["id"]
    version = m["version"]
    direct = m.get("direct", False)
    private = not m["inline_id"] and not direct
    practice = state.get("_practice", False)
    if len(names) == 1:
        training = state.get("training", False)
        return Screen(
            picture.cover(
                loc.title(g),
                msg("ui.practice_4") if training else msg("ui.waiting_for_a_friend"),
                g.icon,
                g.category,
                game_key=g.key,
            ),
            invitation(g, names[0], training, practice),
            invite_buttons(g, f"j:{state.get('offer', mid)}:{g.key}", training),
        )
    pair = Players.of(m)
    names = pair.names
    labels = [pair.label(i) for i in (0, 1)]
    view = board_view(g, state, pair)
    result = state.get("result")

    def act(label, action, style=None):
        if action == "-":
            return btn("\u2800" if label == "·" else label, style=style, disabled=DisabledButton())
        if action == "input" and not private:
            return btn(
                label,
                style="primary",
                switch_inline_query_current_chat=f"{msg('play.move')} {mid} {version} ",
            )
        return btn(label, f"g:{mid}:{version}:{action}", style)

    if result is not None and "_choice" in state:
        return next_screen(state["_choice"], labels, act)
    rows = []
    if result is None:
        for y, row in enumerate(live.field(g.key, view, state.get("turn"))):
            buttons = []
            for x, (title, action) in enumerate(row):
                if action == "input":
                    continue
                if g.key == "mines" and action == "-":
                    action = f"!cell{y * len(view.grid[0]) + x}"
                buttons.append(act(title, action, live.style(g.key, view, y, x, action)))
            if buttons:
                rows.append(buttons)
        if drafts.enabled(view):
            if g.key == "letters" and drafts.typing(g, state):
                rows = []
            rows.extend(word_rows(g, state, act, private))
            if drafts.typing(g, state):
                view.status += msg("ui.enter_a_word_and_tap")
                if private:
                    view.status += msg("ui.or_send_a_word_in")
                    if error := state.get("_input_error"):
                        view.status += "\n⚠ " + loc.translate(g.key, error)
    title = f"{g.icon} <b>{escape(loc.title(g))}</b>"
    if practice:
        title += msg("ui.unranked_warm_up")
    if result is None:
        info = user_html(pair.headline(state, private))
    else:
        info = result_line(result, labels)
    body = f"{title}\n\n<b>{info}</b>"
    if result is None and (detail := live.progress(g.key, view, pair.icons)):
        body += "\n" + escape(detail)
    status = (user_html if "_retired" in state else escape)(paragraphs(view.status))
    if status:
        body += "\n\n" + status
    if result is not None:
        if m["replay"] is not None:
            body += msg("ui.wants_a_rematch", user_html(labels[m["replay"]]))
        if private:
            rows.append([menu_link("train." + g.key, msg("ui.try_again"), "success")])
        elif not practice and "_contest" not in state:
            rows.append(
                [
                    act(
                        msg("ui.play_again_2")
                        if 0 in m.get("users", [])
                        else (msg("ui.accept_rematch") if m["replay"] is not None else msg("ui.rematch")),
                        "!again",
                        "success",
                    ),
                    btn(msg("ui.more_games"), switch_inline_query_current_chat=""),
                ]
            )
            if username and not direct and 0 not in m.get("users", []) and m["replay"] is None:
                rows.append([act(msg("ui.switch_game_here"), "!pick.0")])
    if direct and result is None:
        rows.append([act(msg("ui.hint"), "!tip"), example_button(g)])
    if username and not private and result is None:
        rows.append(
            [
                act(msg("ui.hint"), "!tip"),
                example_button(g),
                btn(msg("ui.private_card"), url=f"https://t.me/{username}?start=match_{mid}"),
            ]
        )
    utility = [act(msg("ui.rules"), "!rules")]
    if private and result is None:
        utility.extend([act(msg("ui.hint_2"), "!who"), example_button(g)])
    if not private:
        if result is None:
            utility += [act(msg("ui.who_am_i"), "!who"), act(msg("ui.refresh"), "!sync")]
            if not practice:
                utility.append(act(msg("ui.resign"), "!give"))
        elif not practice and 0 not in m.get("users", []):
            utility.append(act(msg("ui.my_score"), "!score"))
    rows.append(utility)
    if practice:
        index = search("").index(g) + 1
        rows.append(
            [
                act(msg("ui.back"), "!prev"),
                act(f"↻ {index} / {len(ALL)}", "!reset"),
                act(msg("ui.next"), "!next", "primary"),
            ]
        )
    if private:
        rows.append([menu_link("game." + g.key, msg("ui.back_to_game")), menu_link("home", HOME)])
    if controls_only:
        return Screen(b"", body, markup(rows))
    return Screen(
        board_image(m, g, pair, view, private=private, compact=compact),
        body,
        markup(rows),
    )


def board_image(m, g, pair, view, *, private=False, compact=True):
    state = m["state"]
    result = state.get("result")
    return picture.board(
        loc.title(g),
        "coop" if g.cooperative else g.category,
        g.icon,
        pair.names,
        view,
        state.get("_step", m["version"]),
        result,
        state.get("turn"),
        ready=tuple(v is not None for v in state.get("pending", [])),
        icons=pair.icons,
        personal=private,
        compact=compact,
        cipher=g.key == "cipher",
        attempt=len(state["guesses"][state["turn"]]) + 1
        if g.key == "cipher" and result is None
        else None,
    )
