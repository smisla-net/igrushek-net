"""Room authorisation, versioned turns and invitations. All writes run inside an event transaction."""

import asyncio
import random
import re
import time
from copy import deepcopy
from hashlib import blake2s

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db, drafts, ui
from app.catalog import GAMES, TRAIN, search, train
from app.games.tactics import fleet
from app.model import Invalid

HANDLE = r"[A-Za-z0-9_-]{12}"
ANSWER = re.compile(rf"ход ({HANDLE}) ([0-9]{{1,8}})(?:\s+(.*))?", re.IGNORECASE)


def player_name(user):
    cleaned = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", user.first_name)
    return cleaned.strip()[:19] or "Игрок"


def slot(inline_id):
    return blake2s(inline_id.encode(), digest_size=9).hexdigest()[:12]


async def navigate(conn, user, page, source_message=None):
    p = await conn.fetchrow(
        """INSERT INTO profiles(uid,name) VALUES($1,$2) ON CONFLICT(uid)
        DO UPDATE SET name=excluded.name,updated=now() RETURNING *""",
        user.id,
        player_name(user),
    )
    if source_message and source_message != p["screen"]:
        raise Invalid("Откройте последний экран через /start.")
    if page == "random":
        page = "game." + random.choice(list(GAMES))
    if page.startswith("fav."):
        key = page.split(".")[1]
        if key not in GAMES:
            raise Invalid("Игра недоступна.")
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
            raise Invalid("Эта игра для двоих.")
        mid = db.code()
        state = GAMES[key].new() | {"_step": 0}
        await conn.execute(
            """INSERT INTO matches(id,game,users,names,state) VALUES($1,$2,$3,$4,$5)""",
            mid,
            key,
            [user.id, 0],
            [player_name(user), "Бот"],
            state,
        )
        page = "play." + mid
    await conn.execute("UPDATE profiles SET page=$2 WHERE uid=$1", user.id, page)
    await db.enqueue(conn, f"p:{user.id}")


async def private_message(conn, m):
    text = (m.text or "").strip()
    cmd = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    page = {"/start": "home", "/games": "cat.all.0", "/help": "help", "/profile": "stats"}.get(cmd)
    if not page and not cmd.startswith("/"):
        current = await conn.fetchval("SELECT page FROM profiles WHERE uid=$1", m.from_user.id)
        if current and current.startswith("play."):
            match = await db.game_by_id(conn, current[5:], True)
            if match and match["users"] == [m.from_user.id, 0] and match["state"].get("_typing"):
                try:
                    await move(conn, match, m.from_user, match["version"], "text:" + text.strip().lower())
                except Invalid as exc:
                    match["state"]["_input_error"] = str(exc)
                    await db.persist(conn, match)
                return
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


def new_round(game, host, practice=False):
    return game.new() | {"_host": host, "_step": 0, "_started": int(time.time()), "_practice": practice}


async def move(conn, m, user, rev, action):
    if user.id not in m["users"] or len(m["users"]) != 2:
        raise Invalid("Это партия других игроков. Начните свою через каталог.")
    seat = m["users"].index(user.id)
    game = GAMES[m["game"]]
    state = m["state"]
    if action == "!who":
        symbol = "①②"[seat]
        role = (
            "Вы отправили приглашение"
            if state.get("_host", m["users"][0]) == user.id
            else "Вы приняли приглашение"
        )
        if "result" in state:
            turn = "Партия завершена."
        elif "turn" in state:
            turn = (
                "Сейчас ваш ход."
                if state["turn"] == seat
                else f"Сейчас ход игрока {'①②'[state['turn']]}."
            )
        else:
            turn = (
                "Ваш выбор принят."
                if state.get("pending", [None, None])[seat] is not None
                else "Сделайте свой выбор."
            )
        return f"Вы играете за {symbol}. {role}.\n{turn}", True
    if action == "!score" and "result" in state:
        score = await conn.fetchrow(
            "SELECT played,wins,draws FROM scores WHERE uid=$1 AND game=$2", user.id, game.key
        )
        if not score:
            return "Сыграйте с другом на счёт. Тренировки в рейтинг не входят.", True
        played, wins, draws = score["played"], score["wins"], score["draws"]
        return (
            f"{game.title} · ваши результаты\nПартий {played}   Побед {wins}\nНичьих {draws}   Поражений {played - wins - draws}\n\nВсе игры и история — /profile в личке бота.",
            True,
        )
    if action in ("!prev", "!next", "!reset"):
        if not state.get("_practice") or rev != m["version"] or not m["inline_id"]:
            raise Invalid("Переключаться между играми можно только в парной разминке.")
        choices = search("")
        offset = {"!next": 1, "!prev": -1, "!reset": 0}[action]
        new_game = choices[(choices.index(game) + offset) % len(choices)]
        m["game"] = new_game.key
        m["state"] = new_round(new_game, m["users"][0], True)
        m["replay"] = None
        await db.persist(conn, m)
        return new_game.title, False
    if action == "!sync":
        await db.notify(conn, m)
        return "Обновляю поле", False
    if action.startswith("?") and game.secret and "result" not in state:
        hint = game.secret(state, seat, action)
        if game.key == "fleet" and action == "?map":
            return ui.PrivateMap(hint, fleet.defense(state, seat), seat), True
        return hint, True
    is_replay = action == "!again" and m["replay"] == 1 - seat and rev + 1 == m["version"]
    if rev != m["version"] and not simultaneous_ok(m, seat, rev) and not is_replay:
        raise Invalid("Поле уже обновилось. Попробуйте ещё раз.")
    if action == "!again" and "result" in state and m["inline_id"] and not state.get("_practice"):
        if m["replay"] == seat:
            raise Invalid("Ждём подтверждения второго игрока.")
        if 0 in m["users"]:
            m["state"] = new_round(game, state.get("_host", m["users"][0]))
        elif m["replay"] is None:
            m["replay"] = seat
        else:
            m["replay"] = None
            host = state.get("_host", m["users"][0])
            m["users"].reverse()
            m["names"].reverse()
            m["state"] = new_round(game, host)
        await db.persist(conn, m)
        return "", False
    if "result" in state:
        raise Invalid("Игра завершена. Сыграйте ещё раз!")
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
            return "Сдаться? Нажмите ещё раз в течение 10 секунд.", True
        state.pop("_confirm", None)
        state["result"] = 4 if game.category == "coop" or game.key in ("keys", "clues") else 1 - seat
        state["_retired"] = seat
        state.pop("_drafts", None)
    else:
        if not action.startswith("text:") and action not in {
            a for row in game.view(state).rows for _, a in row if a not in ("input", "-")
        }:
            raise Invalid("Этой кнопки сейчас нет на поле.")
        state.pop("_confirm", None)
        if state.get("_typing") and not action.startswith("text:"):
            raise Invalid("Закройте набор слова, чтобы выбрать букву.")
        game.play(state, seat, action)
        drafts.clear(state, seat)
        state.pop("_input_error", None)
        state["_step"] = state.get("_step", 0) + 1
        if 0 in m["users"]:
            await asyncio.to_thread(train, game, state)
    await db.persist(conn, m, "result" in state and not state.get("_practice"))
    if state.get("pending", [None, None])[seat] is not None:
        return "Выбор принят. Ждём второго игрока.", False
    return "", False


async def invite(conn, inline_id, data, user, room=None):
    if not inline_id:
        raise Invalid("Приглашение нужно отправить другу через подсказки Telegram.")
    _, code, key = data.split(":")
    if key not in GAMES:
        raise Invalid("Игра недоступна.")
    offer = await conn.fetchrow(
        """SELECT * FROM offers WHERE code=$1 AND $2=ANY(games)
                   AND created>now()-interval '72 hours'""",
        code,
        key,
    )
    if not offer:
        raise Invalid("Срок приглашения истёк. Создайте новое.")
    owner = offer["owner"]
    training = "@trainer" in offer["games"]
    practice = "@practice" in offer["games"]
    if training and (user.id != owner or key not in TRAIN):
        raise Invalid("Это личная тренировка автора.")
    if room is None and user.id != owner:
        raise Invalid("Неверное приглашение.")
    mid = slot(inline_id)
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,inline_id)
        VALUES($1,$2,$3,$4,$6,$5) ON CONFLICT DO NOTHING""",
        mid,
        key,
        [owner],
        [offer["name"]],
        inline_id,
        {"offer": code, "training": training, "_practice": practice},
    )
    m = await db.game_by_id(conn, mid, True)
    if not m or m["inline_id"] != inline_id or m["game"] != key or owner not in m["users"]:
        raise Invalid("Это приглашение недействительно.")
    if len(m["users"]) == 1 and m["state"].get("offer") != code:
        raise Invalid("Код приглашения изменился.")
    if room is None:
        if len(m["users"]) == 1:
            await db.notify(conn, m)
        return "", False
    if len(m["users"]) != 1:
        raise Invalid("У этого стола уже есть два игрока.")
    if user.id == owner and not training:
        return "Друг должен нажать «В игру» со своего аккаунта.", True
    m["users"].append(0 if training else user.id)
    m["names"].append("Бот" if training else player_name(user))
    m["room"] = room
    m["state"] = new_round(GAMES[key], owner, practice)
    await db.persist(conn, m)
    return "Вы играете за ①" if training else "Вы играете за ②", False


async def callback(conn, c):
    u = c.from_user
    data = c.data or ""
    if data == "-":
        return "", False
    if data.startswith("r:") and data[2:] in GAMES:
        return GAMES[data[2:]].rules, True
    if data.startswith("j:") and re.fullmatch(rf"j:{HANDLE}:[a-z0-9]{{1,12}}", data):
        return await invite(conn, c.inline_message_id, data, u, c.chat_instance)
    private = c.message and c.message.chat.type == "private" and c.message.chat.id == u.id
    if private and data.startswith("p:"):
        page = data[2:]
        if not re.fullmatch(
            r"(?:home|random|stats(?:\.[a-z0-9.]{1,40})?|help|fav|(?:fav|train)\.[a-z0-9]+|cat\.[a-z]+\.[0-9]{1,3}|game\.[a-z0-9]+(?:/(?:fav|cat\.[a-z]+\.[0-9]{1,3}))?)",
            page,
        ):
            raise Invalid("Откройте каталог через /games.")
        await navigate(conn, u, page, c.message.message_id)
        return "", False
    match = re.fullmatch(rf"g:({HANDLE}):(\d{{1,8}}):(.{{1,25}})", data)
    if not match or match[3].startswith("text:"):
        raise Invalid("Кнопка устарела.")
    m = await db.game_by_id(conn, match[1], True)
    if not m:
        raise Invalid("Партия истекла. Начните новую.")
    if m["inline_id"]:
        if m["inline_id"] != c.inline_message_id or m["room"] != c.chat_instance:
            raise Invalid("Используйте исходную карточку.")
    elif not private or not await conn.fetchval(
        """SELECT true FROM profiles
        WHERE uid=$1 AND screen=$2 AND page=$3""",
        u.id,
        c.message.message_id,
        "play." + m["id"],
    ):
        raise Invalid("Тренировка уже закрыта.")
    return await move(conn, m, u, int(match[2]), match[3])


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
        raise Invalid("Откройте свою партию.")
    seat = m["users"].index(u.id)
    if rev != m["version"] and not simultaneous_ok(m, seat, rev):
        raise Invalid("Нажмите кнопку ввода на обновлённом поле.")
    g = GAMES[m["game"]]
    if "result" in m["state"] or not drafts.enabled(g.view(m["state"])):
        raise Invalid("Сейчас ввод недоступен.")
    word = (match[3] or "").strip().lower()
    if not re.fullmatch("[а-яё]{1,22}", word):
        raise Invalid("Допишите одно слово после пробела.")
    if commit:
        await move(conn, m, u, rev, "text:" + word)
        return
    g.play(deepcopy(m["state"]), seat, "text:" + word)
    return InlineQueryResultArticle(
        id=f"t:{mid}:{rev}",
        title=f"Выбрать «{word.upper()}»",
        description="Отправить ход и обновить общее поле",
        input_message_content=InputTextMessageContent(
            message_text=f"{g.icon} {g.title} · ход {'①②'[seat]}"
        ),
    )


async def chosen(conn, c):
    if c.result_id.startswith("j:") and c.inline_message_id:
        await invite(conn, c.inline_message_id, c.result_id, c.from_user)
    elif c.result_id.startswith("t:"):
        m = ANSWER.fullmatch(c.query.strip())
        if m and c.result_id == f"t:{m[1]}:{int(m[2])}":
            await text_result(conn, c.from_user, m, True)


async def inline(pool, q, thumbs):
    phrase = q.query.strip()
    u = q.from_user
    if phrase.lower().startswith("ход "):
        match = ANSWER.fullmatch(phrase)
        if not match:
            return [note("Введите слово после кода партии")]
        try:
            async with pool.acquire() as conn:
                return [await text_result(conn, u, match)]
        except Invalid as e:
            return [note(str(e), "Вернитесь к полю или исправьте слово")]
    phrase = re.sub(r"[\u200b-\u200f\ufeff`]", "", phrase).strip().lower()
    if phrase in ("игры", "все игры", "все", "каталог", "games", "all"):
        phrase = ""
    practice = phrase.split(maxsplit=1)[:1] == ["проба"]
    if practice:
        phrase = phrase[5:].strip()
    training = not practice and phrase.split(maxsplit=1)[:1] in (["бот"], ["bot"])
    if training:
        phrase = phrase[3:].strip()
    games = [g for g in search(phrase) if not training or g.key in TRAIN][:50]
    if not games:
        return [note("Нет такой игры", "Введите название или оставьте только пробел")]
    code = db.code()
    name = player_name(u)
    await pool.execute(
        "INSERT INTO offers(code,owner,name,games) VALUES ($1,$2,$3,$4)",
        code,
        u.id,
        name,
        [g.key for g in games] + (["@trainer"] if training else ["@practice"] if practice else []),
    )
    return ui.offers(games, name, code, thumbs, training, practice)
