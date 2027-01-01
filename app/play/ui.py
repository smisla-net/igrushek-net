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
}
_CELL = Button(text="·", callback_data="-", style=None)


@dataclass
class Screen:
    image: bytes | Artwork
    text: str
    keyboard: InlineKeyboardMarkup
    cache_key: str | None = None
    slide: bytes | Artwork | None = None
    rich: str | None = None


@dataclass
class PrivateMap:
    fallback: str
    view: View
    seat: int
    pair: Players | None = None
    axis: str | None = None
    game: str = "fleet"
    turn: int | None = None

    @property
    def title(self):
        if self.game == "radio":
            return msg("ui.mine_map" if self.seat == 0 else "ui.current_map")
        return msg("ui.your_fleet")

    @property
    def map_hint(self):
        name = "brief" if self.game == "radio" else "fleet"
        return msg("mini_tactics.map_hint", button=msg("mini_tactics." + name))

    @property
    def caption(self):
        if self.game == "radio":
            return f"{msg('ui.only_you')} · {self.title}\n{self.fallback.splitlines()[0]}"
        return msg("ui.only_you_your_fleet")

    def render(self):
        pair = self.pair or Players([msg("ui.player"), msg("ui.player")], ("🐻", "🦊"))
        names = list(pair.names)
        names[self.seat] = msg("ui.you")
        game = GAMES[self.game]
        return picture.board(
            self.title,
            game.category,
            game.icon,
            names,
            pair.decorate(loc.local_view(self.game, self.view, axis=self.axis)),
            0,
            # The fleet layout labels the other player as an opponent. A
            # co-op radar must use the real turn and the same roles as in DM.
            turn=self.seat if self.game == "fleet" else self.turn,
            private=self.game == "fleet",
            viewer=self.seat,
            compact=self.game == "radio",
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
    return btn(text, "p:" + page, style)


def back(label=None):
    return menu_link("back", label or msg("nav.back"))


def toggle(label, enabled, data):
    return btn(
        f"{'✅' if enabled else '⚪'} {label} · {msg('admin.on' if enabled else 'admin.off')}",
        data,
        "success" if enabled else None,
    )


def pick(section, label, term="", style=None):
    query = "#" + msg("nav.query_" + section) + " " + term
    return btn(label, style=style, switch_inline_query_current_chat=query)


def rich_body(caption, *, copy_name="", collapse=False, spacious=False):
    """Layout for trusted menu templates. A photo caption remains the readable fallback."""
    blocks = []
    for i, para in enumerate(caption.split("\n\n")):
        if not para:
            continue
        if para.startswith("<pre>") and copy_name:
            blocks.append(para)
            blocks.append(
                f'<tg-button-row><tg-button type="copy_text" text="@{escape(copy_name)}">'
                f"{msg('nav.copy')}</tg-button></tg-button-row>"
            )
        elif para.startswith(("<blockquote>", "<pre>")):
            blocks.append(para)
        elif not i and para.endswith("</b>") and "\n" not in para:
            blocks.append("<h2>" + para.replace("<b>", "").replace("</b>", "") + "</h2>")
        else:
            line = para.replace("\n", "<br>")
            # Keep the blank line inside the paragraph so clients cannot trim a trailing break.
            if spacious and blocks and blocks[-1].endswith("</p>"):
                blocks[-1] = blocks[-1][:-4] + "<br><br>" + line + "</p>"
            else:
                blocks.append("<p>" + line + "</p>")
    if collapse and len(blocks) > 5:
        # Keep both ways to play and the unranked warning visible on first read.
        blocks[5:] = [
            f"<details><summary>{msg('nav.show_more')}</summary>" + "".join(blocks[5:]) + "</details>"
        ]
    return "".join(blocks)


def category_query(key):
    return "#" + msg("nav.filter_" + key) + " "


def category_buttons(*, inline, training=False):
    choices = []
    for key, title in CAT_LABELS.items():
        games = [g for g in ALL if g.category == key and (not training or g.key in TRAIN)]
        if not games:
            continue
        text = f"{t(title)} · {len(games)}"
        query = category_query(key)
        if inline:
            choices.append(btn(text, switch_inline_query_current_chat=query))
        else:
            choices.append(pick("bot" if training else "catalog", text, query))
    return [choices[i : i + 2] for i in range(0, len(choices), 2)]


def category_offer(thumbs):
    rows = category_buttons(inline=True)
    rows.append([btn(msg("nav.all", len(ALL)), switch_inline_query_current_chat=category_query("all"))])
    return InlineQueryResultArticle(
        id="categories",
        title=msg("nav.pick_category"),
        description=msg("nav.filter_hint"),
        thumbnail_url=thumbs.get("categories"),
        thumbnail_width=256 if "categories" in thumbs else None,
        thumbnail_height=256 if "categories" in thumbs else None,
        input_message_content=InputTextMessageContent(
            message_text=msg("nav.category_body")
            + "\n\n<blockquote>"
            + msg("nav.inline_hint")
            + "</blockquote>",
            parse_mode="HTML",
        ),
        reply_markup=markup(rows),
    )


def _library(page, fav, rows):
    # Old numbered buttons and typed searches still open a useful entry point.
    category = page.split(".")[1] if page.startswith("cat.") else "fav" if page == "fav" else "all"
    if category == "bot":
        rows.append([pick("bot", msg("nav.all", len(TRAIN)), style="primary")])
        rows.extend(category_buttons(inline=False, training=True))
        rows.append([back()])
        return (
            msg("nav.bot_title"),
            msg("nav.catalog_sub", len(TRAIN)),
            msg("nav.bot_hint"),
            "🤖",
            "board",
        )
    term = ""
    section = "catalog"
    title, icon = msg("ui.all_games"), "🎲"
    if page.startswith(("find.", "found.")):
        term = page.split(".", 2)[-1] if page.startswith("found.") else page[5:]
        title, icon = msg("ui.search"), "🔎"
    elif category == "fav":
        section = "fav"
        title, icon = msg("ui.favorites"), "⭐"
    elif category in CAT_LABELS:
        term = category_query(category)
        title, icon = t(picture.CATS[category]), CAT_LABELS[category].split()[0]
    games = [GAMES[k] for k in fav if k in GAMES] if category == "fav" else search(term)
    body = f"{icon} <b>{title}</b> · {len(games)}\n\n"
    if games:
        rows.append([pick(section, msg("nav.search"), term, "primary")])
        body += msg("nav.select")
        for g in games[:3]:
            rows.append([menu_link("game." + g.key, f"{g.icon} {loc.title(g)}")])
    else:
        body += msg("ui.open_a_game_and_tap" if category == "fav" else "ui.no_match_try_fleet_or")
        rows.append([pick("catalog", msg("nav.all", len(ALL)), style="primary")])
    rows.append([back()])
    return (
        title,
        msg("nav.catalog_sub", len(games)) if games else msg("ui.nothing_here_yet"),
        body,
        icon,
        "board",
    )


def menu(profile, username):
    page = profile["page"]
    fav = profile.get("fav", ())
    rows = []

    def screen(title, sub, body, icon="", theme="board", *, game_key=""):
        return Screen(
            picture.cover(title, sub, icon, theme, game_key=game_key),
            body,
            markup(rows),
            None
            if page in ("stats", "fav", "animal") or page.startswith(("find.", "found.", "cat.fav."))
            else page.partition("/")[0],
            rich=rich_body(
                body,
                copy_name=username if page == "home" else "",
                collapse=page == "help",
                spacious=page.startswith("cat.bot."),
            ),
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
        rows.extend(options[i : i + 6] for i in range(0, len(options), 6))
        rows.append(
            [
                menu_link(
                    "animal.random",
                    "🎲",
                    "success" if choice not in players.ALL_ANIMALS else None,
                ),
                menu_link("collection", "✨"),
            ]
        )
        rows.append([back()])
        return screen(
            msg("ui.my_animal"),
            current,
            msg("ui.my_animal_pick_an_icon", current),
        )
    if page.startswith("game."):
        g = GAMES.get(page.partition("/")[0].split(".")[1])
        if g:
            axis = loc.coordinates.new_axis(g.key, loc.language())
            play = [choose(g.key, msg("nav.invite"))]
            if g.key in TRAIN:
                play.append(menu_link("train." + g.key, msg("nav.bot")))
            rows.append(play)
            rows.append([menu_link("demo." + g.key, msg("nav.preview"), "primary")])
            rows.append(
                [
                    menu_link("fav." + g.key, msg("nav.del_fav" if g.key in fav else "nav.add_fav")),
                    btn(msg("mini.example"), "ex:" + _help_key(g, axis)),
                ]
            )
            rows.append([back()])
            return screen(
                loc.title(g),
                msg("ui.two_players") + t(picture.CATS[g.category]),
                msg(
                    "ui.tap_invite_a_friend_and",
                    g.icon,
                    escape(loc.title(g)),
                    escape(loc.coordinates.notation(public_rules(loc.rules(g)), axis)),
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
                [choose("", msg("nav.friend"))],
                [
                    menu_link("cat.bot.0", msg("nav.bot")),
                    choose(msg("ui.practice_2"), msg("ui.warm_up_for_two")),
                ],
                [back()],
            ]
        )
        return screen(
            msg("ui.how_to_play"),
            msg("ui.two_players_one_chat"),
            msg(
                "ui.start_a_game_in_a",
                bot=username,
                who=msg("ui.who_am_i"),
                tip=msg("mini.tip"),
                help=msg("mini.help"),
                keys=msg("mini.keys"),
                rich=msg("mini.rich"),
                word=msg("mini_words.type"),
            )
            + "\n\n"
            + msg("play.studio_link"),
            "💬",
            "coop",
        )
    if page.startswith(("cat.", "find.", "found.")) or page == "fav":
        return screen(*_library(page, fav, rows))
    if page == "catalog":
        rows.extend(
            [
                [pick("catalog", msg("nav.all", len(ALL)), style="primary")],
                [menu_link("sections", msg("nav.categories")), menu_link("fav", msg("ui.favorites_2"))],
                [menu_link("random", msg("ui.random_game")), menu_link("help", msg("nav.help"))],
                [back()],
            ]
        )
        return screen(msg("nav.catalog_title"), msg("nav.catalog_sub", len(ALL)), msg("nav.catalog_body"))
    if page == "sections":
        rows.extend(category_buttons(inline=False))
        rows.append([pick("catalog", msg("nav.all", len(ALL)), style="primary")])
        rows.append([back()])
        return screen(msg("nav.category_title"), msg("nav.category_hint"), msg("nav.category_body"))
    if page == "arena":
        rows.extend(
            [
                [menu_link("quick", msg("club.quick_match"), "primary")],
                [menu_link("rivals", msg("club.rivals"))],
                [menu_link("series", msg("club.first_to_3")), menu_link("party", msg("club.tournament"))],
                [back(msg("nav.to_club"))],
            ]
        )
        return screen(msg("nav.arena_title"), msg("club.game_club"), msg("nav.arena_body"), "🏆")
    if page == "account":
        rows.extend(
            [
                [menu_link("stats", msg("ui.results"), "primary")],
                [menu_link("week", msg("club.my_week")), menu_link("animal", msg("ui.my_animal_2"))],
                [
                    menu_link("awards", msg("club.badges")),
                    menu_link("collection", msg("club.collection")),
                ],
                [back(msg("nav.to_club"))],
            ]
        )
        return screen(msg("nav.account_title"), msg("club.game_club"), msg("nav.account_body"))
    rows.extend(
        [
            [choose("", msg("nav.friend"))],
            [menu_link("cat.bot.0", msg("nav.bot")), menu_link("catalog", msg("nav.catalog"))],
            [menu_link("club", msg("nav.club")), menu_link("settings", msg("nav.settings"))],
        ]
    )
    return screen(
        msg("ui.what_shall_we_play"),
        msg("nav.catalog_sub", len(ALL)),
        msg("nav.home", len(ALL), escape(username)),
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


def _help_key(g, axis):
    return g.key + (".latin" if axis == "latin" else "")


def example_button(g, axis=None):
    return btn(msg("ui.example"), "ex:" + _help_key(g, axis))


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


def invite_buttons(g, key, training, *, axis=None):
    return markup(
        [
            [
                btn(msg("ui.start_practice") if training else msg("ui.join"), key, "success"),
                example_button(g, axis),
                btn(msg("ui.rules"), "r:" + _help_key(g, axis)),
            ]
        ]
    )


def join_id(result_id: str) -> str:
    """The daily shortcut reuses the game's offer but has a distinct search result ID."""
    return result_id.removesuffix(":daily")


class MiniInvitation(InputTextMessageContent):
    """A text invitation eligible for a cached Rich header at delivery."""


def offers(games, name, code, thumbs, training=False, practice=False, *, headers=False):
    results = []
    for g in games:
        key = f"j:{code}:{g.key}"
        illustrated = headers if isinstance(headers, bool) else g.key in headers
        content = MiniInvitation if illustrated else InputTextMessageContent
        title = loc.title(g)
        body = invitation(g, name, training, practice)
        results.append(
            InlineQueryResultArticle(
                id=key,
                title=title
                + (msg("ui.practice_3") if training else msg("ui.warm_up") if practice else ""),
                description=("" if training else msg("ui.co_op_2") if g.cooperative else msg("ui.duel"))
                + loc.summary(g),
                thumbnail_width=256 if g.key in thumbs else None,
                thumbnail_height=256 if g.key in thumbs else None,
                thumbnail_url=thumbs.get(g.key),
                input_message_content=content(message_text=body, parse_mode="HTML"),
                reply_markup=invite_buttons(
                    g,
                    key,
                    training,
                    axis=loc.coordinates.new_axis(g.key, loc.language()) if illustrated else None,
                ),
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
        keys = [[act(c, "~" + c.lower()) for c in row] for row in drafts.layout(state)]
        keys.extend(
            [
                [
                    *([act("Ё", "~ё")] if "_lexicon" not in state else []),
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
    rows.append([btn(msg("nav.all", len(ALL)), switch_inline_query_current_chat=category_query("all"))])
    rows.append([act(msg("ui.back_to_results"), "!close")])
    return Screen(
        picture.cover(msg("ui.play_again"), msg("ui.pick_a_game"), "🎲"),
        msg("ui.what_shall_we_play_pick"),
        markup(rows),
    )


def board_view(g, state, pair):
    """Shared public board, including safe resignation and final summaries."""
    retired = "_retired" in state
    position = {k: v for k, v in state.items() if k != "result"} if retired else state
    view = pair.decorate(loc.local_view(g.key, g.view(position), axis=state.get("_axis")))
    if retired:
        view.status = msg("ui.resigned", pair.label(state["_retired"]))
        view.lines = [view.status]
        if g.key == "cipher":
            view.grid.pop()  # discard the unfinished draft on resignation
    return live.orient(view, state)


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
                msg("nav.warmup") if practice else loc.title(g),
                msg("nav.unranked")
                if practice
                else msg("ui.practice_4")
                if training
                else msg("ui.waiting_for_a_friend"),
                g.icon,
                g.category,
                game_key=g.key,
            ),
            invitation(g, names[0], training, practice),
            invite_buttons(g, f"j:{state.get('offer', mid)}:{g.key}", training, axis=state.get("_axis")),
        )
    pair = Players.of(m)
    names = pair.names
    labels = [pair.label(i) for i in (0, 1)]
    view = board_view(g, state, pair)
    result = state.get("result")

    def act(label, action, style=None):
        if action == "-":
            return btn("\u2800" if label == "·" else label, style=style, disabled=DisabledButton())
        if m.get("preview"):
            return btn(label, f"d:{mid}:{version}:" + ("!entry" if action == "input" else action), style)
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
            rows.extend(word_rows(g, state, act, private or m.get("preview")))
            if drafts.typing(g, state):
                view.status += msg("ui.enter_a_word_and_tap")
                if private:
                    view.status += msg("ui.or_send_a_word_in")
                    if error := state.get("_input_error"):
                        view.status += "\n⚠ " + loc.translate(g.key, error)
    title = f"{g.icon} <b>{escape(loc.title(g))}</b>"
    if practice:
        title += "\n\n" + msg("nav.warning")
    elif private and 0 in m.get("users", []):
        title += "\n\n⚠️ <b>" + msg("nav.unranked") + "</b>"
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
    if m.get("preview"):
        return Screen(board_image(m, g, pair, view, compact=compact), body, markup(rows))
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
        rows.append([act(msg("ui.hint"), "!tip"), example_button(g, state.get("_axis"))])
    if username and not private and result is None:
        rows.append(
            [
                act(msg("ui.hint"), "!tip"),
                example_button(g, state.get("_axis")),
                btn(msg("ui.private_card"), url=f"https://t.me/{username}?start=match_{mid}"),
            ]
        )
    utility = [act(msg("ui.rules"), "!rules")]
    if private and result is None:
        utility.extend([act(msg("ui.hint_2"), "!who"), example_button(g, state.get("_axis"))])
    if not private:
        if result is None:
            utility += [act(msg("ui.who_am_i"), "!who"), act(msg("ui.refresh"), "!sync")]
            if not practice:
                utility.append(act(msg("ui.resign"), "!give"))
        elif not practice and 0 not in m.get("users", []):
            utility.append(act(msg("ui.my_score"), "!score"))
    rows.append(utility)
    if practice:
        rows.append(
            [
                act(msg("nav.reset"), "!reset"),
                btn(msg("nav.search"), switch_inline_query_current_chat=msg("ui.practice_2")),
            ]
        )
    if private:
        rows.append([back()])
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
