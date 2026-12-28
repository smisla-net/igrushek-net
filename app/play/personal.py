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
from app.locales import t, tr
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
        raise Invalid(t("Эта карточка доступна только участникам партии."))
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
        title = t("Твой флот")
        view = fleet.defense(state, seat)
    elif game.key == "radio":
        title = t("Карта мин") if seat == 0 else t("Карта течений")
        view = tactics.radar_view(state, seat)
    elif game.key == "mines":
        view = tactics.mine_view(state, seat)
    elif game.key == "bluff":
        title = t("Твои кубики")
        view = View(
            "", grid=[[str(d) for d in state["dice"][seat]]], lines=[t("У соперника ещё 5 кубиков")]
        )
    elif game.key == "twenty":
        title = t("Твои карты")
        cards = state["hands"][seat]
        view = View(
            "",
            grid=[cards[i : i + 5] for i in range(0, len(cards), 5)],
            lines=[t("Цель · 21 очко без перебора")],
        )
    elif game.key == "keys":
        title = t("Твой ключ")
        slot = state["positions"][seat]
        letters = [""] * len(state["word"])
        letters[slot] = "🟩" + state["word"][slot].upper()
        view = View("", grid=[letters], lines=[state["hints"][seat]])
    elif game.key == "cipher":
        title = t("Твой код")
        view = View(
            "", grid=[list(state["codes"][seat])], lines=[t("Его угадывает {}", pair.icons[1 - seat])]
        )
    else:
        view = game.view(state)
        if game.key in ("chess", "draughts", "giveaway", "pool"):
            view.coords = "chess"
    names = list(pair.names)
    names[seat] = t("Ты")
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
    identity = t("Ты  ") + pair.label(seat)
    other = t("Напарник") if game.cooperative else t("Соперник")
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
            outcome = t("🏆 Твоя победа!") if result == seat else t("Победа соперника")
        body += f"<b>{outcome}</b>\n\n{(user_html if '_retired' in state else escape)(ui.paragraphs(final.status))}".rstrip()
    else:
        if "turn" in state:
            turn = t("Твой ход") if state["turn"] == seat else pair.headline(state)
        elif state["pending"][seat] is not None:
            turn = t("Твой выбор принят")
        else:
            turn = t("Сделай свой выбор")
        body += t(
            "<b>{}</b>\n\n{}\n\n<i>🎮 Ходи в общем чате.</i>",
            user_html(turn),
            escape(ui.paragraphs(hint)),
        )
        rows.append(
            [ui.btn(t("Правила"), "hr:" + m["id"]), ui.menu_link("hand." + m["id"], t("↻ Обновить"))]
        )
    rows.append([ui.menu_link("cards", t("🔒 Мои партии")), ui.menu_link("home", ui.HOME)])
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
                label = rooms.name(m["lobby"]) + tr(" · Сбор", " · Lobby", " · 等待加入")
            else:
                label = contests.event_heading(c)
                if c["kind"] == "series":
                    label += "  " + contests.series_line(c)
                if c["closed"]:
                    label += tr(" · Дальше", " · Next", " · 下一局")
            icon = "🟢 " if m["your_move"] else "🏆 "
            rows.append([ui.menu_link("room." + m["id"], icon + label)])
            continue
        game = GAMES[m["game"]]
        other = m["names"][1 - m["users"].index(uid)]
        dest = "hand." if m["inline_id"] else "resume."
        label = other if m["inline_id"] else t("Тренировка")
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
        nav.append(ui.menu_link(f"cards.{index - 1}", t("‹ Назад")))
    if len(games) > PAGE_SIZE:
        nav.append(ui.menu_link(f"cards.{index + 1}", t("Дальше ›")))
    if nav:
        rows.append(nav)
    if not games:
        rows.append([ui.choose(caption=t("🤝 Позвать друга"))])
    rows.append(
        [
            ui.menu_link(
                "cards.off" if on else "cards.on",
                t("🔕 Отключить автоотправку") if on else t("🔔 Включить автоотправку"),
            )
        ]
    )
    rows.append([ui.menu_link("home", ui.HOME)])
    if profile["page"] == "unavailable" or profile["page"].startswith("hand."):
        prompt = t(
            "Эта партия недоступна. Открыть её могут только участники в течение 72 часов после хода."
        )
    elif any(m.get("direct") and (m["lobby"] or m["contest"]) for m in games[:PAGE_SIZE]):
        prompt = tr(
            "Выбери партию. 🟢 Сейчас твой ход. «Дальше» открывает итог и следующую игру.",
            "Choose a game. 🟢 Your turn. Next opens the result and the next game.",
            "选择对局。🟢 轮到你了。点「下一局」可查看结果并继续比赛。",
        )
    elif games:
        prompt = t("Выбери партию. 🟢 Сейчас твой ход. Число справа показывает, сколько ходов сделано.")
    else:
        prompt = t("Пока нет открытых партий.")
    note = (
        t(
            "Здесь обновляется одна карточка. Новая партия откроется автоматически. Переключайся между партиями в этом списке."
        )
        if on
        else t("Автоотправка выключена. Открывай карточки здесь или из общей игры.")
    )
    sub = t("Автоотправка включена") if on else t("Автоотправка выключена")
    return ui.Screen(
        picture.cover(t("Мои партии"), sub),
        t("🔒 <b>Мои партии</b>\n\n{}\n\n{}", prompt, note),
        ui.markup(rows),
    )
