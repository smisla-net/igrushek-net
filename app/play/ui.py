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
from app.locales import t, tr
from app.model import Game, View
from app.play import drafts, live, players
from app.play.players import ANIMALS, Players, public_rules

CAT_LABELS = {
    "board": "♟ На доске",
    "duel": "⚡ Дуэли",
    "word": "💬 Слова",
    "coop": "🤝 Команда",
    "solo": "🧩 Логика",
}
HOME = "⌂ Меню"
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
        pair = self.pair or Players([t("Игрок"), t("Игрок")], ("🐻", "🦊"))
        names = list(pair.names)
        names[self.seat] = t("Вы")
        return picture.board(
            t("Ваш флот"),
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


def choose(key="", caption="💬 Выбрать чат"):
    return btn(
        t(caption),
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
        current = players.animal_label(choice) if choice in players.ALL_ANIMALS else t("🎲 Случайный")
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
                    t("🎲 Случайный зверёк"),
                    "success" if choice not in players.ALL_ANIMALS else None,
                )
            ]
        )
        rows.append([menu_link("stats", t("🏆 Результаты")), home])
        return screen(
            t("Мой зверёк"),
            current,
            t(
                "🐾 <b>Мой зверёк</b>  ·  {}\n\nВыбери значок для новых игр. Он появится рядом с твоим именем и ходами.\n\nЕсли вы выбрали одного зверька, он останется у автора приглашения. Гость получит другого на эту партию.",
                current,
            ),
        )
    if page.startswith("game."):
        g = GAMES.get(page.partition("/")[0].split(".")[1])
        if g:
            rows.append([choose(g.key, t("🤝 Позвать друга"))])
            if g.key in TRAIN:
                rows.append([menu_link("train." + g.key, t("🤖 Потренироваться"))])
            rows.append(
                [
                    menu_link(
                        "fav." + g.key, t("★ Убрать из любимых") if g.key in fav else t("☆ В любимые")
                    )
                ]
            )
            rows.append([example_button(g)])
            back = page.partition("/")[2] or "cat." + g.category + ".0"
            rows.append([menu_link(back, t("‹ К списку")), home])
            return screen(
                loc.title(g),
                t("Два игрока  /  ") + t(picture.CATS[g.category]),
                t(
                    "{} <b>{}</b>\n\n{}\n\n<i>Нажми «Позвать друга» и выбери игру в подсказке Telegram. Можно также набрать <code>@{} {}</code> в переписке.</i>",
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
                [choose(), choose(t("проба "), t("Разминка вдвоём"))],
                [menu_link("cat.all.0", t("Каталог")), home],
            ]
        )
        return screen(
            t("Как играть"),
            t("Два игрока  /  один чат"),
            t(
                "🎲 <b>Как начать</b>\nВ чате с другом набери <code>@{}</code> и пробел. Выбери игру. Другу нужно нажать «В игру». В группе играет первый откликнувшийся.\n\n🔎 Ищи по названию, эмодзи или словам «вместе», «дуэли», «слова», «доска». В приглашении есть «Пример хода».\n\n🐾 <b>Чей ход?</b>\nЗверьки отмечают игроков. Нажми «Кто я?», если запутался. Кнопка «💡 Подсказка» покажет твой следующий шаг только тебе.\n\n🔒 После /start я пришлю тебе личную карточку, когда начнётся игра вдвоём. Отключить это можно в разделе «Мои партии».\n\n🔒 Слова набирай кнопками. Черновик видишь только ты. «Ввести текстом» оставит в чате отметку о ходе.\n\n🤖 Тренировка  ·  <code>@{} бот море</code>\n🤝 Без статистики  ·  <code>@{} проба</code>\n\n<i>Партия хранится 72 часа после хода. Бот получает нажатия и текст запросов по мере набора.</i>",
                username,
                username,
                username,
            ),
            "💬",
            "coop",
        )
    if page.startswith(("cat.", "find.")) or page == "fav":
        if page.startswith("cat.") and not page.startswith("cat.fav."):
            _, category, n = page.split(".")
            n = int(n)
            games = search("") if category == "all" else [g for g in ALL if g.category == category]
            title = t(picture.CATS.get(category, "Все игры"))
            icon = {"board": "♟️", "word": "💬", "coop": "🤝", "duel": "⚡"}.get(category, "🎲")
            prefix = f"cat.{category}."
        elif page == "fav" or page.startswith("cat.fav."):
            games = [GAMES[k] for k in fav if k in GAMES]
            title, icon, category, n, prefix = (
                t("Любимые"),
                "⭐",
                "board",
                0 if page == "fav" else int(page.split(".")[-1]),
                "cat.fav.",
            )
        else:
            games = search(page[5:])[:PER_PAGE]
            title, icon, category, n, prefix = t("Поиск"), "🔎", "word", 0, ""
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
        rows.append([menu_link("random", t("🎲 Случайная")), home])
        hint = (
            t("Выбери игру или напиши её название.")
            if games
            else (
                t("Открой игру и нажми «☆ В любимые».")
                if page == "fav"
                else t("Ничего не нашлось. Попробуй написать «море» или «шахматы».")
            )
        )
        if not games:
            rows.insert(0, [menu_link("cat.all.0", t("Все игры"), "primary")])
        return screen(
            title,
            t("Страница {} из {}", n + 1, pages) if games else t("Пока пусто"),
            f"{icon} <b>{title}</b>\n\n{hint}",
            icon,
            category,
        )
    rows = [
        [
            menu_link("cat.all.0", t("🎲 Все игры  ·  {}", len(ALL)), "primary"),
            menu_link("random", t("Случайная")),
        ]
    ]
    rows.append(
        [
            menu_link("club", tr("🏆 Игровой клуб", "🏆 Game club", "🏆 游戏俱乐部"), "primary"),
            menu_link("daily", tr("☀️ Игра дня", "☀️ Daily game", "☀️ 今日游戏")),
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
            [menu_link("fav", t("⭐ Любимые")), menu_link("stats", t("🏆 Результаты"))],
            [menu_link("animal", t("🐾 Мой зверёк")), menu_link("help", t("Как играть"))],
            [menu_link("cards", t("🔒 Мои партии")), choose()],
        ]
    )
    controls = [
        menu_link("settings", tr("🌐 Настройки · Language", "🌐 Settings · 语言", "🌐 设置 · Language"))
    ]
    if profile.get("is_admin"):
        controls.append(btn("📊 Админка", "a:home"))
    rows.append(controls)
    return screen(
        t("Во что сыграем?"),
        t("Выбирай игру и зови друга"),
        "🎲 "
        + t(
            "<b>Игрушек.нет</b>  ·  {} игр для двоих\n\nЗови друга прямо в переписке. Набери <code>@{}</code> и пробел, чтобы пролистать все игры. Название вводить не обязательно.\n\n<i>Набери «вместе» для игр в команде, «дуэли» для соревнований или «море» для морского боя.</i>",
            len(ALL),
            username,
        ),
    )


def paragraphs(value: str) -> str:
    """Space out caption blocks while keeping lists and long logs compact."""
    lines = value.strip().splitlines()
    blocks = []
    for line in lines:
        if not line:
            continue
        if blocks and (
            line.startswith(("• ", t("🟩 На месте"))) or (line[:3].isdigit() and " → " in line)
        ):
            blocks[-1] += "\n" + line
        else:
            blocks.append(line)
    return "\n\n".join(blocks)


def example_button(g):
    return btn(t("Пример хода"), "ex:" + g.key)


def invitation(g: Game, name, training=False, practice=False):
    if practice:
        return t(
            "{} <b>{} · Разминка вдвоём</b>\n\n{}\n\n👋 <b>{}</b> зовёт поиграть без записи в статистику.\n\n↔️ Стрелки меняют игру и сбрасывают поле.\n\n🎮 <i>Нажми «В игру», чтобы присоединиться.</i>",
            g.icon,
            escape(loc.title(g)),
            escape(loc.summary(g)),
            user_html(name),
        )
    if training:
        return t(
            "🤖 <b>{} · Тренировка</b>\n\n{} играет с ботом.\n\n{}",
            escape(loc.title(g)),
            user_html(name),
            escape(loc.summary(g)),
        )
    return t(
        "{} <b>{}</b>\n\n👋 <b>{}</b> зовёт сыграть!\n\n{}\n\n🎮 <i>Нажми «В игру», чтобы присоединиться.</i>",
        g.icon,
        escape(loc.title(g)),
        user_html(name),
        escape(loc.summary(g)),
    )


def invite_buttons(g, key, training):
    return markup(
        [
            [
                btn(t("Начать тренировку") if training else t("В игру"), key, "success"),
                example_button(g),
                btn(t("Правила"), "r:" + g.key),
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
                + (t(" · С ботом") if training else t(" · Разминка") if practice else ""),
                description=("" if training else t("Вместе · ") if g.cooperative else t("Дуэль · "))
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
        return t("🤝 Ничья")
    if result == 3:
        return t("🏆 Общая победа!")
    if result == 4:
        return t("🌧 В этот раз не получилось")
    return t("🏆 Победа · ") + (
        user_html(names[result]) if " " in names[result] else escape(names[result])
    )


def word_rows(g, state, act, private):
    extra = []
    if not drafts.typing(g, state):
        extra = [[act(t("⌨ Назвать слово"), "~open", "primary")]]
    else:
        if g.key == "letters":
            extra.append([act(t("‹ Выбрать одну букву"), "~back")])
        keys = [[act(c, "~" + c.lower()) for c in row] for row in drafts.LAYOUT]
        keys.extend(
            [
                [
                    act("Ё", "~ё"),
                    act("⌫", "~del"),
                    act(t("Стереть"), "~clear"),
                    act(t("Моё слово"), "~show"),
                ],
                [act(t("✓ Подтвердить"), "~ok", "success")],
            ]
        )
        extra.extend(keys)
    if not private:
        extra[-1].append(act(t("Ввести текстом ↗"), "input"))
    return extra


def next_screen(choice, labels, act):
    """Stay on the same inline message. Starting a new round requires two players."""
    if "game" in choice:
        game = GAMES[choice["game"]]
        sender = user_html(labels[choice["seat"]])
        receiver = user_html(labels[1 - choice["seat"]])
        text = t(
            "{} <b>{}</b>\n\n{} предлагает сыграть на счёт.\n\n{}\n\n🎮 {}, нажми «В игру», чтобы начать.",
            game.icon,
            escape(loc.title(game)),
            sender,
            escape(loc.summary(game)),
            receiver,
        )
        return Screen(
            picture.cover(
                loc.title(game), t("Сыграем ещё?"), game.icon, game.category, game_key=game.key
            ),
            text,
            markup(
                [
                    [
                        act(t("В игру"), "!accept." + choice["token"], "success"),
                        example_button(game),
                        btn(t("Правила"), "r:" + game.key),
                    ],
                    [act(t("Вернуться к итогам"), "!close")],
                ]
            ),
        )
    page = choice["page"]
    games = next_games(page)
    rows = [[act(f"{game.icon}  {loc.title(game)}", "!offer." + game.key)] for game in games]
    pages = (len(ALL) + 8) // 9
    rows.append(
        [
            act(t("‹ Назад"), f"!pick.{(page - 1) % pages}"),
            btn(f"{page + 1} / {pages}", disabled=DisabledButton()),
            act(t("Дальше ›"), f"!pick.{(page + 1) % pages}"),
        ]
    )
    rows.append([act(t("Вернуться к итогам"), "!close")])
    return Screen(
        picture.cover(t("Ещё вдвоём"), t("Выбор игры"), "🎲"),
        t(
            "🎲 <b>Во что сыграем?</b>\n\nВыбери игру на двоих. Второй игрок подтвердит старт.\n\n🏆 Результат прошлой партии уже в профиле."
        ),
        markup(rows),
    )


def board_view(g, state, pair):
    """Shared public board, including safe resignation and final summaries."""
    if "_retired" in state:
        view = pair.decorate(
            loc.local_view(g.key, g.view({k: v for k, v in state.items() if k != "result"}))
        )
        view.status = t("{} завершает партию досрочно.", pair.label(state["_retired"]))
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
                t("Тренировка") if training else t("Ждём второго игрока"),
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
                switch_inline_query_current_chat=f"{tr('ход', 'move', 'move')} {mid} {version} ",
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
                view.status += t("\n⌨️ Набери слово и нажми «Подтвердить».")
                if private:
                    view.status += t(" Или напиши слово в этот чат.")
                    if error := state.get("_input_error"):
                        view.status += "\n⚠ " + loc.translate(g.key, error)
    title = f"{g.icon} <b>{escape(loc.title(g))}</b>"
    if practice:
        title += t("  ·  Разминка без счёта")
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
            body += t("\n\n{} предлагает реванш.", user_html(labels[m["replay"]]))
        if private:
            rows.append([menu_link("train." + g.key, t("Ещё раз"), "success")])
        elif not practice and "_contest" not in state:
            rows.append(
                [
                    act(
                        t("Ещё партию")
                        if 0 in m.get("users", [])
                        else (t("Принять реванш") if m["replay"] is not None else t("Реванш")),
                        "!again",
                        "success",
                    ),
                    btn(t("Другие игры"), switch_inline_query_current_chat=""),
                ]
            )
            if username and not direct and 0 not in m.get("users", []) and m["replay"] is None:
                rows.append([act(t("🎲 Сменить игру здесь"), "!pick.0")])
    if direct and result is None:
        rows.append([act(t("💡 Подсказка"), "!tip"), example_button(g)])
    if username and not private and result is None:
        rows.append(
            [
                act(t("💡 Подсказка"), "!tip"),
                example_button(g),
                btn(t("🔒 В личку"), url=f"https://t.me/{username}?start=match_{mid}"),
            ]
        )
    utility = [act(t("Правила"), "!rules")]
    if private and result is None:
        utility.extend([act(t("🔒 Подсказка"), "!who"), example_button(g)])
    if not private:
        if result is None:
            utility += [act(t("Кто я?"), "!who"), act(t("Обновить"), "!sync")]
            if not practice:
                utility.append(act(t("Сдаться"), "!give"))
        elif not practice and 0 not in m.get("users", []):
            utility.append(act(t("Мой счёт"), "!score"))
    rows.append(utility)
    if practice:
        index = search("").index(g) + 1
        rows.append(
            [
                act(t("‹ Назад"), "!prev"),
                act(f"↻ {index} / {len(ALL)}", "!reset"),
                act(t("Дальше ›"), "!next", "primary"),
            ]
        )
    if private:
        rows.append([menu_link("game." + g.key, t("‹ К игре")), menu_link("home", HOME)])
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
