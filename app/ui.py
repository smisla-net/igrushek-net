"""Telegram presentation. Only View objects, public names and scores appear on a card."""

from dataclasses import dataclass
from html import escape

from aiogram.types import InlineKeyboardButton as Button
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

from app import drafts, picture
from app.catalog import ALL, GAMES, TRAIN, search
from app.model import Game, View

CAT_LABELS = {
    "board": "♟ На доске",
    "duel": "⚡ Дуэли",
    "word": "💬 Слова",
    "coop": "🤝 Команда",
    "solo": "🧩 Логика",
}
HOME = "⌂ Меню"
PER_PAGE = 7


@dataclass
class Screen:
    image: bytes
    text: str
    keyboard: InlineKeyboardMarkup
    cache_key: str | None = None


@dataclass
class PrivateMap:
    fallback: str
    view: View
    seat: int

    def render(self):
        names = ["Капитан ①", "Капитан ②"]
        names[self.seat] = "Вы"
        return picture.board("Ваш флот", "duel", "⚓", names, self.view, 0, turn=self.seat, private=True)


def btn(text, data=None, style=None, **kwargs):
    if data is not None and len(data.encode()) > 64:
        raise ValueError("callback too large")
    return Button(text=text, callback_data=data, style=style, **kwargs)


def markup(rows):
    return InlineKeyboardMarkup(inline_keyboard=rows)


def choose(key="", caption="💬 Выбрать чат"):
    return btn(
        caption,
        style="primary",
        switch_inline_query=key,
    )


def menu_link(page, text, style=None):
    return btn(text, "p:" + page, style)


def menu(profile, username):
    page = profile["page"]
    fav = profile["fav"]
    rows = []
    home = menu_link("home", HOME)

    def screen(title, sub, body, icon="", theme="board"):
        return Screen(
            picture.cover(title, sub, icon, theme),
            body,
            markup(rows),
            page if page not in ("stats", "fav") and not page.startswith(("find.", "cat.fav.")) else None,
        )

    if page.startswith("game."):
        g = GAMES.get(page.partition("/")[0].split(".")[1])
        if g:
            rows.append([choose(g.key, "🤝 Позвать друга")])
            if g.key in TRAIN:
                rows.append([menu_link("train." + g.key, "🤖 Потренироваться")])
            rows.append(
                [menu_link("fav." + g.key, "★ Убрать из любимых" if g.key in fav else "☆ В любимые")]
            )
            back = page.partition("/")[2] or "cat." + g.category + ".0"
            rows.append([menu_link(back, "‹ К списку"), home])
            return screen(
                g.title,
                "Два игрока  /  " + picture.CATS[g.category],
                f"{g.icon} <b>{escape(g.title)}</b>\n\n{escape(g.rules)}\n\n<i>Нажми «Позвать друга» и выбери игру в подсказке Telegram. Можно также набрать <code>@{username} {g.key}</code> в переписке.</i>",
                g.icon,
                g.category,
            )
    if page == "help":
        rows.extend(
            [[choose(), choose("проба ", "Разминка вдвоём")], [menu_link("cat.all.0", "Каталог"), home]]
        )
        return screen(
            "Как играть",
            "Два игрока  /  один чат",
            f"🎲 <b>Начни в любом чате</b>\n\n① Набери <code>@{username}</code> и пробел. Появится весь список.\n② Выбери игру из подсказок.\n③ Друг нажимает «В игру». В группе второе место займёт первый откликнувшийся.\n\nНажимайте кнопки под полем. Скрытые подсказки видит только нажавший. Набирай слова кнопками без сообщений. Кнопка «Ввести текстом» добавит отметку о ходе. Для этого допиши слово после кода и выбери подсказку. Для тренировки набери <code>@{username} бот море</code>. Для разминки вдвоём без записи результатов — <code>@{username} проба</code>. Стрелки меняют игру, ↻ начинает заново.\n\n<i>Партия хранится 72 часа после последнего хода. Бот получает нажатия и текст inline-запросов по мере набора.</i>",
            "💬",
            "coop",
        )
    if page.startswith(("cat.", "find.")) or page == "fav":
        if page.startswith("cat.") and not page.startswith("cat.fav."):
            _, category, n = page.split(".")
            n = int(n)
            games = search("") if category == "all" else [g for g in ALL if g.category == category]
            title = picture.CATS.get(category, "Все игры")
            icon = {"board": "♟️", "word": "💬", "coop": "🤝", "duel": "⚡"}.get(category, "🎲")
            prefix = f"cat.{category}."
        elif page == "fav" or page.startswith("cat.fav."):
            games = [GAMES[k] for k in fav if k in GAMES]
            title, icon, category, n, prefix = (
                "Любимые",
                "⭐",
                "board",
                0 if page == "fav" else int(page.split(".")[-1]),
                "cat.fav.",
            )
        else:
            games = search(page[5:])[:PER_PAGE]
            title, icon, category, n, prefix = "Поиск", "🔎", "word", 0, ""
        pages = max(1, (len(games) + PER_PAGE - 1) // PER_PAGE)
        n = min(max(0, n), pages - 1)
        for g in games[n * PER_PAGE : (n + 1) * PER_PAGE]:
            back = "fav" if page == "fav" else page if page.startswith("cat.") else "cat.all.0"
            rows.append([menu_link(f"game.{g.key}/{back}", f"{g.icon}  {g.title}")])
        if pages > 1:
            rows.append(
                [
                    menu_link(prefix + str((n - 1) % pages), "‹"),
                    btn(f"{n + 1} / {pages}", "-"),
                    menu_link(prefix + str((n + 1) % pages), "›"),
                ]
            )
        rows.append([menu_link("random", "🎲 Случайная"), home])
        hint = (
            "Выбери игру или напиши её название."
            if games
            else (
                "Открой игру и нажми «☆ В любимые»."
                if page == "fav"
                else "Ничего не нашлось. Попробуй написать «море» или «шахматы»."
            )
        )
        if not games:
            rows.insert(0, [menu_link("cat.all.0", "Все игры", "primary")])
        return screen(
            title,
            f"Страница {n + 1} из {pages}" if games else "Пока пусто",
            f"{icon} <b>{title}</b>\n\n{hint}",
            icon,
            category,
        )
    rows = [
        [
            menu_link("cat.all.0", f"🎲 Все игры  ·  {len(ALL)}", "primary"),
            menu_link("random", "Случайная"),
        ]
    ]
    cats = [
        menu_link("cat." + cat + ".0", name)
        for cat, name in CAT_LABELS.items()
        if any(g.category == cat for g in ALL)
    ]
    rows.extend(cats[i : i + 2] for i in range(0, len(cats), 2))
    rows.extend(
        [
            [menu_link("fav", "⭐ Любимые"), menu_link("stats", "🏆 Результаты")],
            [choose(), menu_link("help", "Как играть")],
        ]
    )
    return screen(
        "Во что сыграем?",
        "Выбирай игру и зови друга",
        f"<b>Игрушек.нет</b>  ·  {len(ALL)} игр для двоих\n\nЗови друга прямо в переписке. Набери <code>@{username}</code> и пробел, чтобы пролистать все игры. Название вводить не обязательно.\n\n<i>Можно искать по названию. Попробуй «море».</i>",
    )


def invitation(g: Game, name, training=False, practice=False):
    if practice:
        return (
            f"{g.icon} <b>{escape(g.title)} · Разминка вдвоём</b>\n\n"
            f"{escape(name)} приглашает попробовать игры без записи в статистику. "
            "Каждый может сменить игру стрелками. При переключении поле сбросится.\n\n"
            "<i>Нажми «В игру», чтобы присоединиться.</i>"
        )
    if training:
        return f"🤖 <b>{escape(g.title)} · Тренировка</b>\n\n{escape(name)} играет с ботом.\n{escape(g.summary)}"
    return f"{g.icon} <b>{escape(g.title)}</b>\n\n{escape(name)} зовёт играть!\n{escape(g.summary)}\n\n<i>Нажми «В игру», чтобы занять второе место.</i>"


def invite_buttons(g, key, training):
    return markup(
        [
            [
                btn("Начать тренировку" if training else "В игру", key, "success"),
                btn("Правила", "r:" + g.key),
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
                title=f"{g.icon}  {g.title}"
                + (" · С ботом" if training else " · Разминка" if practice else ""),
                description=g.summary,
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
        return "🤝 Ничья"
    if result == 3:
        return "🏆 Общая победа!"
    if result == 4:
        return "🌧 В этот раз не получилось"
    return "🏆 Победа · " + escape(names[result])


def word_rows(g, state, act, private):
    extra = []
    if not drafts.typing(g, state):
        extra = [[act("⌨ Назвать слово", "~open", "primary")]]
    else:
        if g.key == "letters":
            extra.append([act("‹ Выбрать одну букву", "~back")])
        keys = [[act(c, "~" + c.lower()) for c in row] for row in drafts.LAYOUT]
        keys.extend(
            [
                [act("Ё", "~ё"), act("⌫", "~del"), act("Стереть", "~clear"), act("Моё слово", "~show")],
                [act("✓ Подтвердить", "~ok", "success")],
            ]
        )
        extra.extend(keys)
    if not private:
        extra[-1].append(act("Ввести текстом ↗", "input"))
    return extra


def match_screen(m):
    g = GAMES[m["game"]]
    names = m["names"]
    state = m["state"]
    mid = m["id"]
    version = m["version"]
    private = not m["inline_id"]
    practice = state.get("_practice", False)
    if len(names) == 1:
        training = state.get("training", False)
        return Screen(
            picture.cover(
                g.title, "Тренировка" if training else "Ждём второго игрока", g.icon, g.category
            ),
            invitation(g, names[0], training, practice),
            invite_buttons(g, f"j:{state.get('offer', mid)}:{g.key}", training),
        )
    if names[0].casefold() == names[1].casefold() and not private:
        users = m.get("users", [1, 2])
        host = state.get("_host", users[0])
        names = [name + (" · автор" if users[i] == host else " · гость") for i, name in enumerate(names)]
    if "_retired" in state:
        view = g.view({k: v for k, v in state.items() if k != "result"})
        view.status = f"Игрок {('①', '②')[state['_retired']]} завершил партию досрочно."
        view.lines = [view.status]
    else:
        view = g.view(state)
    if g.key in ("chess", "draughts", "giveaway", "pool"):
        view.coords = "chess"
    result = state.get("result")

    def act(label, action, style=None):
        if action == "-":
            return btn(label, "-")
        if action == "input" and not private:
            return btn(label, style="primary", switch_inline_query_current_chat=f"ход {mid} {version} ")
        return btn(label, f"g:{mid}:{version}:{action}", style)

    rows = []
    if result is None:
        rows = [
            [
                act(title, action, "primary" if action.startswith("?") else None)
                for title, action in row
                if action != "input"
            ]
            for row in view.rows
            if any(action != "input" for _, action in row)
        ]
        if drafts.enabled(view):
            if g.key == "letters" and drafts.typing(g, state):
                rows = []
            rows.extend(word_rows(g, state, act, private))
            if drafts.typing(g, state):
                view.status += (
                    "\n\nНабери слово кнопками и нажми «Подтвердить». Твой черновик виден только тебе."
                )
                if private:
                    view.status += " Или напиши слово в этот чат."
                    if error := state.get("_input_error"):
                        view.status += "\n⚠ " + error
    title = f"{g.icon} <b>{escape(g.title)}</b>"
    if practice:
        title += "  ·  Разминка без счёта"
    info = f"① {escape(names[0])}   ·   ② {escape(names[1])}"
    if state.get("turn") in (0, 1) and result is None:
        current = state["turn"]
        info = "   ·   ".join(
            f"<b>▶ {side} {escape(names[i])}</b>" if i == current else f"{side} {escape(names[i])}"
            for i, side in enumerate("①②")
        )
    body = f"{title}\n{info}\n\n{escape(view.status)}"
    if result is not None:
        body += "\n\n<b>" + result_line(result, names) + "</b>"
        if m["replay"] is not None:
            body += f"\n{escape(names[m['replay']])} предлагает реванш."
        if private:
            rows.append([menu_link("train." + g.key, "Ещё раз", "success")])
        elif not practice:
            rows.append(
                [
                    act(
                        "Ещё партию"
                        if 0 in m.get("users", [])
                        else ("Принять реванш" if m["replay"] is not None else "Реванш"),
                        "!again",
                        "success",
                    ),
                    btn("Другие игры", switch_inline_query_current_chat=""),
                ]
            )
    utility = [btn("Правила", "r:" + g.key)]
    if not private:
        if result is None:
            utility += [act("Кто я?", "!who"), act("Обновить", "!sync")]
            if not practice:
                utility.append(act("Сдаться", "!give"))
        elif not practice and 0 not in m.get("users", []):
            utility.append(act("Мой счёт", "!score"))
    rows.append(utility)
    if practice:
        index = search("").index(g) + 1
        rows.append(
            [
                act("‹ Назад", "!prev"),
                act(f"↻ {index} / {len(ALL)}", "!reset"),
                act("Дальше ›", "!next", "primary"),
            ]
        )
    if private:
        rows.append([menu_link("game." + g.key, "‹ К игре"), menu_link("home", HOME)])
    return Screen(
        picture.board(
            g.title,
            g.category,
            g.icon,
            names,
            view,
            state.get("_step", version),
            result,
            state.get("turn"),
            ready=tuple(v is not None for v in state.get("pending", [])),
        ),
        body,
        markup(rows),
    )
