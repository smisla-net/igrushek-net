"""Room authorisation, versioned turns and invitations. All writes run inside an event transaction."""

import asyncio
import random
import re
import time
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import blake2s

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db
from app import locales as loc
from app.catalog import GAMES, TRAIN, next_games, search, train
from app.games.duels.puzzles import describe_attempt
from app.games.tactics import fleet, mines
from app.locales import EXAMPLES, t, tr
from app.management import admin, audience
from app.model import Invalid
from app.play import drafts, personal, players, rooms, ui

HANDLE = r"[A-Za-z0-9_-]{12}"
GAME_BUTTON = re.compile(rf"g:({HANDLE}):(\d{{1,8}}):(.{{1,25}})")
ANSWER = re.compile(rf"(?:ход|move) ({HANDLE}) ([0-9]{{1,8}})(?:\s+(.*))?", re.IGNORECASE)


def player_name(user):
    cleaned = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", user.first_name)
    return cleaned.strip()[:19] or t("Игрок")


def slot(inline_id):
    return blake2s(inline_id.encode(), digest_size=9).hexdigest()[:12]


async def navigate(conn, user, page, source_message=None):
    p = await conn.fetchrow(
        """INSERT INTO profiles(uid,name) VALUES($1,$2) ON CONFLICT(uid)
        DO UPDATE SET name=excluded.name,updated=now(),can_message=true RETURNING *""",
        user.id,
        player_name(user),
    )
    if source_message and source_message != p["screen"]:
        raise Invalid(t("Откройте последний экран через /start."))
    if page != "quick" and p["page"] == "quick":
        await conn.execute("DELETE FROM matchmaking WHERE uid=$1", user.id)
    if page.startswith(("room.", "entry.")):
        mid = page.split(".")[1]
        m = await db.game_by_id(conn, mid)
        if m and m.get("direct") and user.id in m["members"]:
            page = "room." + mid
        elif not page.startswith("entry.") or not rooms.allowed(m, user.id):
            page = "unavailable"
    if page.startswith("lang."):
        value = page[5:]
        if value not in (*loc.LANGUAGES, "auto"):
            raise Invalid("Unknown language")
        await conn.execute(
            "UPDATE bot_users SET preference=$2 WHERE uid=$1", user.id, None if value == "auto" else value
        )
        page = "settings"
    if page in ("news.on", "news.off"):
        if p["page"] != "settings" or not source_message:
            raise Invalid(tr("Открой настройки.", "Open settings first.", "请先打开设置。"))
        await conn.execute("UPDATE profiles SET news=$2 WHERE uid=$1", user.id, page == "news.on")
        page = "settings"
    if page in ("cards.on", "cards.off"):
        await conn.execute("UPDATE profiles SET auto_cards=$2 WHERE uid=$1", user.id, page == "cards.on")
        page = "cards"
    if page.startswith(("hand.", "resume.")):
        mid = page.partition(".")[2]
        room = await db.game_by_id(conn, mid)
        if (
            page.startswith("resume.")
            and room
            and room["users"] == [user.id, 0]
            and not room["inline_id"]
        ):
            page = "play." + mid
        elif not personal.member(room, user.id):
            # Never disclose whether someone else's match exists.
            page = "unavailable"
        else:
            page = "hand." + mid
    if page.startswith("animal."):
        key = page.removeprefix("animal.")
        from app.club import rewards

        if not await rewards.can_equip(conn, user.id, key):
            raise Invalid(t("Выберите зверька из списка."))
        await conn.execute(
            "UPDATE profiles SET animal=$2 WHERE uid=$1", user.id, None if key == "random" else key
        )
        page = "collection" if key in players.RARE_ANIMALS else "animal"
    if page == "random":
        page = "game." + random.choice(list(GAMES))
    if page.startswith("fav."):
        key = page.split(".")[1]
        if key not in GAMES:
            raise Invalid(t("Игра недоступна."))
        fav = list(p["fav"])
        if key in fav:
            fav.remove(key)
        else:
            fav.insert(0, key)
        await conn.execute("UPDATE profiles SET fav=$2 WHERE uid=$1", user.id, fav)
        page = "game." + key
    if page.startswith("train."):
        key = page.split(".")[1]
        if key not in TRAIN:
            raise Invalid(t("Эта игра для двоих."))
        mid = db.code()
        state = GAMES[key].new() | {"_step": 0, "_animals": await players.assign(conn, [user.id, 0])}
        await conn.execute(
            """INSERT INTO matches(id,game,users,names,state) VALUES($1,$2,$3,$4,$5)""",
            mid,
            key,
            [user.id, 0],
            [player_name(user), t("Бот")],
            state,
        )
        page = "play." + mid
    await conn.execute("UPDATE profiles SET page=$2, card_notice=NULL WHERE uid=$1", user.id, page)
    await db.enqueue(conn, f"p:{user.id}")


async def private_message(conn, m):
    text = (m.text or "").strip()
    cmd = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    page = {
        "/start": "home",
        "/games": "cat.all.0",
        "/club": "club",
        "/daily": "daily",
        "/series": "series",
        "/party": "party",
        "/quick": "quick",
        "/week": "week",
        "/awards": "awards",
        "/rivals": "rivals",
        "/suggestions": "suggestions",
        "/alerts": "alerts",
        "/collection": "collection",
        "/help": "help",
        "/profile": "stats",
        "/settings": "settings",
        "/language": "settings",
        "/admin": "admin.home" if audience.admin(m.from_user.id) else "home",
    }.get(cmd)
    if cmd == "/start" and (link := re.fullmatch(rf"match_({HANDLE})", text.partition(" ")[2].strip())):
        page = "hand." + link[1]
    if cmd in ("/start", "/join"):
        code = text.partition(" ")[2].strip()
        if cmd == "/join" or code.startswith("join_"):
            code = code.removeprefix("join_") if cmd == "/start" else code
            page = "entry." + code if re.fullmatch(HANDLE, code) else "unavailable"
    if not page and not cmd.startswith("/"):
        current = await conn.fetchval("SELECT page FROM profiles WHERE uid=$1", m.from_user.id)
        if current and current.startswith("admin.") and audience.admin(m.from_user.id):
            return await admin.input_text(conn, m.from_user.id, current, text)
        if current and current.startswith("play."):
            match = await db.game_by_id(conn, current[5:], True)
            if match and match["users"] == [m.from_user.id, 0] and match["state"].get("_typing"):
                try:
                    await move(conn, match, m.from_user, match["version"], "text:" + text.strip().lower())
                except Invalid as exc:
                    match["state"]["_input_error"] = str(exc)
                    await db.persist(conn, match)
                return
    if not page and cmd.startswith("/"):
        page = "home"
    if not page:
        keys = search(text)
        page = "game." + keys[0].key if len(keys) == 1 else "find." + text.lower()[:40]
    await navigate(conn, m.from_user, page)


def simultaneous_ok(m, seat, rev):
    pending = m["state"].get("pending")
    return bool(
        rev + 1 == m["version"]
        and isinstance(pending, list)
        and len(pending) == 2
        and pending[seat] is None
        and pending[1 - seat] is not None
    )


def new_round(game, host, practice=False, *, training=False):
    state = game.new() | {"_host": host, "_step": 0, "_started": int(time.time()), "_practice": practice}
    if game.key == "mines" and not (training or practice):
        state["allow_private"] = True
    return state


def match_rules(m):
    if m["game"] == "mines" and mines.is_private(m["state"]):
        return loc.translate("mines", mines.PRIVATE_RULES)
    if m["game"] == "nim" and "nim_limit" not in m["state"]:
        return t(
            "В этой партии можно убрать любое число спичек из одного ряда, минимум одну. Например, «Б −2» уберёт две из ряда Б. Кто возьмёт последнюю спичку на всём поле, проиграет."
        )
    return players.Players.of(m).translate(loc.rules(GAMES[m["game"]]))


def restart_pair(m, game):
    host = m["state"].get("_host", m["users"][0])
    animals = players.animal_keys(m)
    m["game"] = game.key
    m["users"].reverse()
    m["names"].reverse()
    m["replay"] = None
    m["state"] = new_round(game, host)
    m["state"]["_animals"] = animals[::-1]


async def choose_next(conn, m, seat, action):
    state = m["state"]
    choice = state.get("_choice", {})
    if not m["inline_id"] or state.get("_practice") or 0 in m["users"] or m["replay"] is not None:
        raise Invalid(t("Выбери новую игру через каталог."))
    if action == "!close" and choice:
        state.pop("_choice")
    elif (page := re.fullmatch(r"!pick\.(\d{1,3})", action)) and "game" not in choice:
        number = int(page[1])
        if not next_games(number):
            raise Invalid(t("Нет такой страницы."))
        state["_choice"] = {"page": number}
    elif action.startswith("!offer.") and "page" in choice:
        key = action.removeprefix("!offer.")
        if key not in {g.key for g in next_games(choice["page"])}:
            raise Invalid(t("Страница изменилась. Выбери игру ещё раз."))
        state["_choice"] = {"game": key, "seat": seat, "token": db.code()}
    elif "token" in choice and action == "!accept." + choice["token"]:
        if seat == choice["seat"]:
            raise Invalid(t("Ждём подтверждения второго игрока."))
        restart_pair(m, GAMES[choice["game"]])
        await db.persist(conn, m, announce=True)
        return players.Players.of(m).personal(m["state"], 1 - seat), False
    else:
        raise Invalid(t("Эта кнопка устарела. Выбери действие на текущей карточке."))

    # Only presentation changes here. The completed match must keep its history
    # version, including across restarts. The row is locked by callback().
    await conn.execute("UPDATE matches SET state=$2 WHERE id=$1", m["id"], state)
    await db.enqueue(conn, "m:" + m["id"])
    return "", False


async def move(conn, m, user, rev, action, *, pending=None):
    if "_lobby" in m["state"] or "_closed" in m["state"]:
        raise rooms.closed()
    if "_contest" in m["state"]:
        if action in ("!advance", "!timeout"):
            return await rooms.compete(conn, m, user.id, rev, action)
        if action == "!again" or action.startswith(("!pick.", "!offer.", "!accept.")):
            raise Invalid(t("Кнопка устарела."))
    if action == "!rules" and len(m["users"]) == 2:
        return match_rules(m), True
    if user.id not in m["users"] or len(m["users"]) != 2:
        raise Invalid(t("Это партия других игроков. Начните свою через каталог."))
    seat = m["users"].index(user.id)
    game = GAMES[m["game"]]
    state = m["state"]
    pair = players.Players.of(m)
    if action == "!who":
        return personal.popup(m, user.id), True
    if action == "!tip" and "result" not in state:
        return personal.tip(m, user.id), True
    if game.key == "mines" and (cell := re.fullmatch(r"!cell(\d{1,2})", action)):
        return loc.translate("mines", mines.explain(state, int(cell[1]), seat)), True
    if action == "!score" and "result" in state:
        score = await conn.fetchrow(
            "SELECT played,wins,draws FROM scores WHERE uid=$1 AND game=$2", user.id, game.key
        )
        if not score:
            return t("Сыграйте с другом на счёт. Тренировки в рейтинг не входят."), True
        played, wins, draws = score["played"], score["wins"], score["draws"]
        return (
            t(
                "{} · ваши результаты\nПартий {}   Побед {}\nНичьих {}   Поражений {}\n\nИстория игр в /profile.",
                loc.title(game),
                played,
                wins,
                draws,
                played - wins - draws,
            ),
            True,
        )
    if action in ("!prev", "!next", "!reset"):
        if not state.get("_practice") or rev != m["version"] or not m["inline_id"]:
            raise Invalid(t("Переключаться между играми можно только в парной разминке."))
        choices = search("")
        offset = {"!next": 1, "!prev": -1, "!reset": 0}[action]
        new_game = choices[(choices.index(game) + offset) % len(choices)]
        animals = players.animal_keys(m)
        m["game"] = new_game.key
        m["state"] = new_round(new_game, m["users"][0], True)
        m["state"]["_animals"] = animals
        m["replay"] = None
        await db.persist(conn, m)
        return loc.title(new_game), False
    if action == "!sync":
        await db.notify(conn, m)
        return t("Обновляю поле"), False
    if action.startswith("?") and game.secret and "result" not in state:
        hint = pair.translate(loc.translate(game.key, game.secret(state, seat, action)))
        if game.key == "fleet" and action == "?map":
            return ui.PrivateMap(hint, fleet.defense(state, seat), seat, pair), True
        return hint, True
    if (
        action not in ("!give", "!again")
        and "result" not in state
        and (state.get("turn", seat) != seat or state.get("pending", [None, None])[seat] is not None)
    ):
        raise Invalid(pair.personal(state, seat))
    is_replay = action == "!again" and m["replay"] == 1 - seat and rev + 1 == m["version"]
    # Telegram can deliver several digit presses before the first image edit.
    # Accept only presses from this uninterrupted draft, never after undo or a turn change.
    same_entry = (
        game.key == "cipher"
        and action in "123456"
        and len(action) == 1
        and state.get("_entry_version", m["version"]) <= rev < m["version"]
    )
    if rev != m["version"] and not simultaneous_ok(m, seat, rev) and not is_replay and not same_entry:
        raise Invalid(t("Поле обновилось. Нажмите ещё раз.\n") + pair.personal(state, seat))
    if "result" in state and ("_choice" in state or action.startswith("!pick.")):
        return await choose_next(conn, m, seat, action)
    if (
        action == "!again"
        and "result" in state
        and (m["inline_id"] or m.get("direct"))
        and not state.get("_practice")
    ):
        if m["replay"] == seat:
            raise Invalid(t("Ждём подтверждения второго игрока."))
        if 0 in m["users"]:
            m["state"] = new_round(game, state.get("_host", m["users"][0]), training=True)
            m["state"]["_animals"] = await players.assign(conn, m["users"])
        elif m["replay"] is None:
            m["replay"] = seat
        else:
            restart_pair(m, game)
        await db.persist(conn, m, announce=m["replay"] is None)
        return "", False
    if "result" in state:
        raise Invalid(t("Игра завершена. Сыграйте ещё раз!"))
    if action == "!blocked":
        if game.key == "cipher":
            raise Invalid(
                t("Выберите другую цифру. Цифры в коде и проверенные варианты нельзя повторять.")
            )
        return t("Недоступно. Выберите другую кнопку."), False
    if action.startswith("~"):
        hint, alert = drafts.edit(game, state, seat, action)
        if hint.startswith("text:"):
            action = hint
        elif not hint:
            state.pop("_input_error", None)
            await db.persist(conn, m)
            return "", False
        else:
            if not alert:
                await conn.execute(
                    "UPDATE matches SET state=$2, updated=now() WHERE id=$1", m["id"], state
                )
            return hint, alert
    if action == "!give":
        now = time.time()
        stamp = state.get("_confirm", [])
        if not stamp or stamp[0] != seat or now - stamp[1] > 10:
            state["_confirm"] = [seat, now]
            await conn.execute("UPDATE matches SET state=$2 WHERE id=$1", m["id"], state)
            return t("Сдаться? Нажмите ещё раз в течение 10 секунд."), True
        state.pop("_confirm", None)
        state["result"] = 4 if game.cooperative else 1 - seat
        state["_retired"] = seat
        if game.key == "mines" and mines.is_private(state):
            state["private_flags"] = [[], []]
        state.pop("_drafts", None)
    else:
        if not action.startswith("text:") and action not in {
            a for row in game.view(state).rows for _, a in row if a not in ("input", "-")
        }:
            if game.key == "cipher" and len(action) == 1 and action in "123456":
                raise Invalid(t("Эта цифра уже выбрана или вариант уже проверен. Нажмите другую."))
            raise Invalid(t("Этой кнопки сейчас нет на поле."))
        state.pop("_confirm", None)
        if state.get("_typing") and not action.startswith("text:"):
            raise Invalid(t("Закройте набор слова, чтобы выбрать букву."))
        if action.startswith("text:"):
            drafts.validate_word(game, state, action[5:])
        marking = game.key == "mines" and (action in ("flag", "private") or state.get("flag_mode"))
        if game.key == "mines" and action == "private" and (0 in m["users"] or not m["inline_id"]):
            raise Invalid(t("Личные флажки доступны в партии с другом."))
        try:
            game.play(state, seat, action)
        except Invalid as exc:
            raise Invalid(loc.translate(game.key, str(exc))) from exc
        if marking:
            await db.persist(conn, m)
            if action == "private":
                return t("🔒 Включены личные флажки"), False
            if action == "flag":
                return t("🚩 Выбери клетку для отметки"), False
            if action == "cancel":
                return t("Можно открывать клетки"), False
            if mines.is_private(state):
                return t("🔒 Прогноз записан"), False
            placed = int(action[1:]) in state["flags"]
            return (t("🚩 Флажок поставлен") if placed else t("Флажок снят")), False
        if game.key == "cipher":
            if action == "undo" or not state["draft"]:
                state.pop("_entry_version", None)
            else:
                state.setdefault("_entry_version", m["version"])
        drafts.clear(state, seat)
        state.pop("_input_error", None)
        state["_step"] = state.get("_step", 0) + 1
        if 0 in m["users"]:
            await asyncio.to_thread(train, game, state)
    await db.persist(conn, m, "result" in state and not state.get("_practice"), pending=pending)
    if "result" not in state and state.get("pending", [None, None])[seat] is not None:
        return t("Выбор принят. Выбирает {}.", pair.label(1 - seat)), False
    if game.key == "cipher" and action != "!give":
        if state["draft"] or action == "undo":
            return f"{pair.icons[seat]}  {' '.join(state['draft'].ljust(3, '□'))}", False
        guess, exact, other = state["observations"][seat][-1]
        return (
            f"{guess}  ·  {tr(describe_attempt(exact, other), f'Exact {exact} · misplaced {other}', f'位置正确 {exact} · 位置错误 {other}')}",
            False,
        )
    if (m["inline_id"] or m.get("direct")) and action != "!give":
        # Sent directly with answerCallbackQuery after commit. No media fetch
        # needed to know whether a tap succeeded or whose move comes next.
        if "result" in state:
            return ui.result_line(state["result"], list(pair.icons)), False
        if game.key == "twenty" and action == "hit" and len(state["hands"][seat]) > 2:
            # The total is private. After a redeal each hand has only two
            # cards, so never report the next hand as the result of this tap.
            hand = loc.translate(game.key, game.secret(state, seat, "?hand")).splitlines()[0]
            if state["turn"] == seat:
                return hand + " · " + t("{} Продолжай ход", pair.icons[seat]), False
            return hand + " · " + t("Ход принят · теперь {}", pair.label(state["turn"])), False
        if "turn" in state:
            if state["turn"] == seat:
                return t("{} Продолжай ход", pair.icons[seat]), False
            return t("Ход принят · теперь {}", pair.label(state["turn"])), False
        return t("Выбор принят · новый раунд"), False
    return "", False


async def invite(conn, inline_id, data, user, room=None):
    if not inline_id:
        raise Invalid(t("Приглашение нужно отправить другу через подсказки Telegram."))
    _, code, key = data.split(":")
    if key not in GAMES and key not in ("series", "party"):
        raise Invalid(t("Игра недоступна."))
    offer = await conn.fetchrow(
        """SELECT * FROM offers WHERE code=$1 AND $2=ANY(games)
                   AND created>now()-interval '72 hours'""",
        code,
        key,
    )
    if not offer:
        raise Invalid(t("Срок приглашения истёк. Создайте новое."))
    owner = offer["owner"]
    if await conn.fetchval("SELECT blocked FROM bot_users WHERE uid=$1", owner) and not audience.admin(
        owner
    ):
        raise Invalid(t("Это приглашение недействительно."))
    training = "@trainer" in offer["games"]
    practice = "@practice" in offer["games"]
    if training and (user.id != owner or key not in TRAIN):
        raise Invalid(t("Это личная тренировка автора."))
    if room is None and user.id != owner:
        raise Invalid(t("Неверное приглашение."))
    if room is not None and offer["opponent"] and user.id != offer["opponent"]:
        raise rooms.closed()
    if key in ("series", "party"):
        return await rooms.inline(conn, offer, key, inline_id, user, room)
    mid = slot(inline_id)
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,inline_id,locale)
        VALUES($1,$2,$3,$4,$6,$5,$7) ON CONFLICT DO NOTHING""",
        mid,
        key,
        [owner],
        [offer["name"]],
        inline_id,
        {"offer": code, "training": training, "_practice": practice},
        offer["locale"],
    )
    m = await db.game_by_id(conn, mid, True)
    if not m or m["inline_id"] != inline_id or m["game"] != key or owner not in m["users"]:
        raise Invalid(t("Это приглашение недействительно."))
    if len(m["users"]) == 1 and m["state"].get("offer") != code:
        raise Invalid(t("Код приглашения изменился."))
    if room is None:
        if len(m["users"]) == 1:
            await db.notify(conn, m)
        return "", False
    if len(m["users"]) != 1:
        raise Invalid(t("У этого стола уже есть два игрока."))
    if user.id == owner and not training:
        return t("Друг должен нажать «В игру» со своего аккаунта."), True
    m["users"].append(0 if training else user.id)
    m["names"].append(t("Бот") if training else player_name(user))
    m["room"] = room
    m["state"] = new_round(GAMES[key], owner, practice, training=training)
    m["state"]["_animals"] = await players.assign(conn, m["users"])
    await db.persist(conn, m, announce=True)
    return players.Players.of(m).personal(m["state"], 0 if training else 1), False


async def callback(conn, c):
    u = c.from_user
    data = c.data or ""
    if data == "-":
        return "", False
    if data.startswith("ex:") and data[3:] in EXAMPLES:
        return t("💡 Пример хода\n\n") + loc.example(data[3:]), True
    if data.startswith("r:") and data[2:] in GAMES:
        return players.public_rules(loc.rules(GAMES[data[2:]])), True
    if data.startswith("j:") and re.fullmatch(rf"j:{HANDLE}:[a-z0-9]{{1,12}}", data):
        return await invite(conn, c.inline_message_id, data, u, c.chat_instance)
    private = c.message and c.message.chat.type == "private" and c.message.chat.id == u.id
    if data.startswith("l:"):
        return await rooms.lobby_action(conn, c)
    if private and data.startswith("c:"):
        return await rooms.controls(conn, c)
    if private and data.startswith("n:"):
        from app.club import reminders

        return await reminders.handle(conn, c)
    if private and data == "news:stop":
        await conn.execute("UPDATE profiles SET news=false WHERE uid=$1", u.id)
        return tr("Новости отключены", "Unsubscribed", "已退订"), True
    if data.startswith("a:"):
        return await admin.handle(conn, c, data[2:])
    if private and (rule := re.fullmatch(rf"hr:({HANDLE})", data)):
        mid = rule[1]
        if not await conn.fetchval(
            "SELECT true FROM profiles WHERE uid=$1 AND screen=$2 AND page=$3",
            u.id,
            c.message.message_id,
            "hand." + mid,
        ):
            raise Invalid(t("Открой карточку через «Мои партии»."))
        room = await db.game_by_id(conn, mid)
        if not personal.member(room, u.id):
            raise Invalid(t("Партия недоступна."))
        return match_rules(room), True
    if private and data.startswith("p:"):
        page = data[2:]
        if not re.fullmatch(
            rf"(?:(?:hand|resume)\.{HANDLE}|cards(?:\.(?:on|off|[0-9]{{1,4}}))?)|"
            rf"(?:club|daily|awards|collection|week(?:\.prev)?|suggestions|rivals(?:\.\d{{1,4}})?|challenge\.{rooms.TOKEN}|room\.{HANDLE}|series|party|quick|alerts)|"
            r"(?:home|settings|lang\.(?:ru|en|zh|auto)|news\.(?:on|off)|random|animal(?:\.[a-z]+)?|stats(?:\.[a-z0-9.]{1,40})?|help|fav|(?:fav|train)\.[a-z0-9]+|cat\.[a-z]+\.[0-9]{1,3}|game\.[a-z0-9]+(?:/(?:daily|suggestions|fav|cat\.[a-z]+\.[0-9]{1,3}))?)",
            page,
        ):
            raise Invalid(t("Откройте каталог через /games."))
        await navigate(conn, u, page, c.message.message_id)
        if page in ("cards.on", "cards.off"):
            return (t("Карточки включены") if page == "cards.on" else t("Автоотправка выключена")), False
        if page.startswith("animal."):
            key = page.removeprefix("animal.")
            return players.animal_label(key), False
        return "", False
    match = GAME_BUTTON.fullmatch(data)
    if not match or match[3].startswith("text:"):
        raise Invalid(t("Кнопка устарела."))
    m = await db.game_by_id(conn, match[1], True)
    return await game_button(conn, c, match, m, private=private)


async def game_button(conn, c, match, m, *, private=False, pending=None):
    u = c.from_user
    if not m:
        raise Invalid(t("Партия истекла. Начните новую."))
    if m["inline_id"]:
        if m["inline_id"] != c.inline_message_id or m["room"] != c.chat_instance:
            raise Invalid(t("Используйте исходную карточку."))
    elif m.get("direct"):
        if not private or u.id not in m["members"]:
            raise rooms.closed()
        await rooms.verify(conn, c, "room." + m["id"])
    elif not private or not await conn.fetchval(
        """SELECT true FROM profiles
        WHERE uid=$1 AND screen=$2 AND page=$3""",
        u.id,
        c.message.message_id,
        "play." + m["id"],
    ):
        raise Invalid(t("Тренировка уже закрыта."))
    try:
        return await move(conn, m, u, int(match[2]), match[3], pending=pending)
    except Invalid as exc:
        raise Invalid(loc.translate(m["game"], str(exc))) from exc


def note(title, detail=""):
    return InlineQueryResultArticle(
        id="tip",
        title=title,
        description=detail or None,
        input_message_content=InputTextMessageContent(message_text=title),
    )


async def text_result(conn, u, match, commit=False):
    mid = match[1]
    rev = int(match[2])
    m = await db.game_by_id(conn, mid, commit)
    if not m or not m["inline_id"] or u.id not in m["users"] or len(m["users"]) != 2:
        raise Invalid(t("Откройте свою партию."))
    seat = m["users"].index(u.id)
    if rev != m["version"] and not simultaneous_ok(m, seat, rev):
        raise Invalid(t("Нажмите кнопку ввода на обновлённом поле."))
    g = GAMES[m["game"]]
    if "result" in m["state"] or not drafts.enabled(g.view(m["state"])):
        raise Invalid(t("Сейчас ввод недоступен."))
    word = (match[3] or "").strip().lower()
    if not re.fullmatch("[а-яё]{1,22}", word):
        raise Invalid(t("Допишите одно слово после пробела."))
    drafts.validate_word(g, m["state"], word)
    if commit:
        await move(conn, m, u, rev, "text:" + word)
        return
    try:
        g.play(deepcopy(m["state"]), seat, "text:" + word)
    except Invalid as exc:
        raise Invalid(loc.translate(g.key, str(exc))) from exc
    return InlineQueryResultArticle(
        id=f"t:{mid}:{rev}",
        title=t("Выбрать «{}»", word.upper()),
        description=t("Отправить ход и обновить общее поле"),
        input_message_content=InputTextMessageContent(
            message_text=t("{} {} · ход {}", g.icon, loc.title(g), players.Players.of(m).icons[seat])
        ),
    )


async def chosen(conn, c):
    if c.result_id.startswith("j:") and c.inline_message_id:
        await invite(conn, c.inline_message_id, c.result_id, c.from_user)
    elif c.result_id.startswith("t:"):
        m = ANSWER.fullmatch(c.query.strip())
        if m and c.result_id == f"t:{m[1]}:{int(m[2])}":
            await text_result(conn, c.from_user, m, True)


SPECIAL = {
    "series": ("серия", "серии", "series", "三胜", "先赢三局"),
    "party": ("турнир", "вечеринка", "party", "tournament", "锦标赛"),
    "daily": ("сегодня", "игра дня", "daily", "game of the day", "今日游戏"),
}


def special(phrase):
    for key, words in SPECIAL.items():
        if phrase in words or (len(phrase) >= 3 and any(word.startswith(phrase) for word in words)):
            return key
    return None


async def inline(pool, q, thumbs):
    from app.club import discovery

    phrase = q.query.strip()
    u = q.from_user
    if phrase.lower().startswith(("ход ", "move ")):
        match = ANSWER.fullmatch(phrase)
        if not match:
            return [note(t("Введите слово после кода партии"))]
        try:
            async with pool.acquire() as conn:
                return [await text_result(conn, u, match)]
        except Invalid as e:
            return [note(str(e), t("Вернитесь к полю или исправьте слово"))]
    phrase = " ".join(re.sub(r"[\u200b-\u200f\ufeff`]", "", phrase).lower().split())
    if phrase in ("игры", "все игры", "все", "каталог", "games", "all", "全部", "全部游戏", "游戏"):
        phrase = ""
    opponent = None
    if targeted := re.fullmatch(rf"vs ({rooms.TOKEN})(?:\s+(.+))?", phrase):
        async with pool.acquire() as conn:
            opponent = await discovery.opponent(conn, u.id, targeted[1])
        if not opponent:
            return [note(str(rooms.closed()))]
        phrase = targeted[2] or ""
    mode = special(phrase)
    catalog = not phrase and not opponent
    if opponent and mode == "party":
        return [note(str(rooms.closed()))]
    daily = discovery.daily(datetime.now(UTC).date()) if catalog or mode == "daily" else None
    if mode == "daily":
        phrase = daily.key
    practice = phrase.split(maxsplit=1)[:1] in (["проба"], ["practice"])
    if practice:
        phrase = phrase.partition(" ")[2].strip()
    training = not practice and phrase.split(maxsplit=1)[:1] in (["бот"], ["bot"])
    if opponent and (training or practice):
        return [note(str(rooms.closed()))]
    if training:
        phrase = phrase[3:].strip()
    modes = ["series", "party"] if catalog else [mode] if mode in ("series", "party") else []
    games = [] if mode in modes else [g for g in search(phrase) if not training or g.key in TRAIN]
    if daily:
        games = [daily] + [g for g in games if g.key != daily.key]
    games = games[: 50 - len(modes)]
    if not games and not modes:
        return [note(t("Нет такой игры"), t("Введите название или оставьте только пробел"))]
    code = db.code()
    name = player_name(u)
    await pool.execute(
        "INSERT INTO offers(code,owner,name,games,locale,opponent) VALUES ($1,$2,$3,$4,$5,$6)",
        code,
        u.id,
        name,
        modes
        + [g.key for g in games]
        + (["@trainer"] if training else ["@practice"] if practice else []),
        loc.language(),
        opponent,
    )
    results = ui.offers(games, name, code, thumbs, training, practice)
    if daily:
        label = tr("Игра дня", "Game of the day", "今日游戏")
        results[0] = results[0].model_copy(update={"title": f"📅 {label} · {results[0].title}"})
    results[1:1] = [rooms.inline_offer(k, name, code, thumbs.get(k)) for k in modes]
    return results
