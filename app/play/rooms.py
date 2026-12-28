"""Private mirrored boards, opt-in matchmaking and shared inline competition lobbies."""

import asyncio
import random
import re
from datetime import timedelta
from urllib.parse import urlencode

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db
from app import locales as loc
from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import t, tr
from app.management import audience
from app.model import Invalid
from app.play import players, ui

CODE = r"[a-zA-Z0-9_-]{12}"
PICKS = ("ttt", "rps", "four", "cipher", "mines", "fleet")
TOKEN = r"[0-9a-f]{16}"
WAIT = timedelta(minutes=5)


def closed():
    return Invalid(
        tr(
            "Комната закрыта или ты не в списке игроков.",
            "This room is closed or reserved.",
            "房间已关闭或仅限受邀玩家。",
        )
    )


def club():
    return ui.menu_link("club", tr("‹ Игровой клуб", "‹ Game club", "‹ 游戏俱乐部"))


def name(kind):
    if kind == "series":
        return tr("Серия до трёх побед", "First to three", "先赢三局")
    if kind == "party":
        return tr("Турнир", "Tournament", "锦标赛")
    return loc.title(GAMES[kind])


def blurb(kind):
    if kind == "series":
        return tr(
            "Выиграй три дуэли. В каждом раунде новая игра, первый ход меняется. Ничья без очков.",
            "Win three duels. Each round changes the game and who goes first. Draws score nothing.",
            "先赢三局获胜。每轮更换游戏和先手，平局不计分。",
        )
    if kind == "party":
        return tr(
            "От 2 до 8 игроков. Проигравший выбывает, победитель идёт дальше. При ничьей пара играет ещё раз.",
            "2 to 8 players. Winners advance, losers drop out. A draw means a rematch.",
            "2 至 8 人参加淘汰赛。胜者晋级，败者出局，平局重赛。",
        )
    return loc.summary(GAMES[kind])


def start_screen(kind):
    title = name(kind)
    body = f"🏆 <b>{title}</b>\n\n{blurb(kind)}\n\n" + tr(
        "💬 В чате выбери приглашение в подсказках Telegram. Все играют на одной карточке.",
        "💬 Choose the invitation from Telegram’s suggestions to play on one shared board.",
        "💬 在聊天中从 Telegram 列表选择邀请，大家共用同一张卡片。",
    )
    body += "\n\n" + tr(
        "🔗 В комнате поделись ссылкой. Каждый играет у себя в боте.",
        "🔗 Share a room link to play in your own bot chats.",
        "🔗 分享房间链接，每个人都可在自己的机器人私聊中操作。",
    )
    rows = [
        [ui.choose(kind, tr("💬 Играть в чате", "💬 Play in chat", "💬 在聊天中玩"))],
        [ui.btn(tr("🔗 Создать комнату", "🔗 Create room", "🔗 创建房间"), "c:make." + kind)],
        [club()],
    ]
    return ui.Screen(
        picture.cover(
            title,
            tr("Игровой клуб", "Game club", "游戏俱乐部"),
            "🏆",
            "coop" if kind == "party" else "duel",
        ),
        body,
        ui.markup(rows),
    )


def inline_offer(kind, host, code, thumbnail=None):
    title = name(kind)
    text = f"🏆 <b>{title}</b>\n\n👋 {user_html(host)}\n\n{blurb(kind)}\n\n" + tr(
        "Нажми «В игру», чтобы присоединиться.", "Tap Join to take a seat.", "点「加入」参赛。"
    )
    key = f"j:{code}:{kind}"
    return InlineQueryResultArticle(
        id=key,
        title=title,
        description=blurb(kind),
        thumbnail_url=thumbnail,
        thumbnail_width=256 if thumbnail else None,
        thumbnail_height=256 if thumbnail else None,
        input_message_content=InputTextMessageContent(message_text=text, parse_mode="HTML"),
        reply_markup=ui.markup([[ui.btn(t("В игру"), key, "success")]]),
    )


def lobby(kind, owner, host, target=None, offer=None):
    return {
        "_lobby": {
            "kind": kind,
            "target": target,
            "offer": offer,
            "roster": [{"uid": owner, "name": host}],
        }
    }


async def open_panel(conn, uid, page):
    await conn.execute(
        "UPDATE profiles SET page=$2,card_notice=NULL,updated=now() WHERE uid=$1", uid, page
    )
    await db.enqueue(conn, f"p:{uid}")


async def create(conn, user, kind, target=None):
    from app.play.service import player_name

    mid = db.code()
    host = player_name(user)
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,locale,direct,members,room)
         VALUES($1,'ttt',ARRAY[$2::bigint],ARRAY[$3::text],$4,$5,true,ARRAY[$2::bigint],'invite')""",
        mid,
        user.id,
        host,
        lobby(kind, user.id, host, target),
        loc.language(),
    )
    await open_panel(conn, user.id, "room." + mid)
    if target:
        # A private challenge is delivered only to subscribed previous opponents.
        await conn.execute(
            """INSERT INTO club_notices(uid,kind,subject)
            SELECT p.uid,'invite',$1 FROM profiles p JOIN bot_users u USING(uid)
            WHERE p.uid=$2 AND p.challenges AND p.can_message AND NOT u.blocked
            AND NOT EXISTS (SELECT FROM club_notices WHERE uid=p.uid AND kind='invite'
            AND created>now()-interval '1 hour') ON CONFLICT DO NOTHING""",
            mid,
            target,
        )
    return mid


async def inline(conn, offer, kind, inline_id, user, chat):
    from app.play.service import slot

    mid = slot(inline_id)
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,inline_id,locale)
        VALUES($1,'ttt',ARRAY[$2::bigint],ARRAY[$3::text],$4,$5,$6) ON CONFLICT DO NOTHING""",
        mid,
        offer["owner"],
        offer["name"],
        lobby(kind, offer["owner"], offer["name"], offer["opponent"], offer["code"]),
        inline_id,
        offer["locale"],
    )
    m = await db.game_by_id(conn, mid, True)
    if not m or m["inline_id"] != inline_id or m["state"].get("_lobby", {}).get("offer") != offer["code"]:
        raise closed()
    if chat is None:
        await db.notify(conn, m)
        return "", False
    if m["room"] not in (None, chat):
        raise closed()
    m["room"] = chat
    return await join(conn, m, user)


def allowed(m, uid):
    if not m or not m.get("direct"):
        return False
    wait = m["state"].get("_lobby")
    return bool(
        wait
        and wait["target"] in (uid, None)
        and len(wait["roster"]) < (8 if wait["kind"] == "party" else 2)
    )


async def start(conn, m):
    from app.club import contests
    from app.play import service

    waiting = m["state"]["_lobby"]
    party = waiting["roster"]
    if len(party) < 2:
        raise Invalid(tr("Подожди второго игрока.", "Wait for a second player.", "请等待另一位玩家。"))
    ids = [p["uid"] for p in party]
    if await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM bot_users WHERE uid=ANY($1::bigint[]) AND blocked)", ids
    ):
        raise closed()
    keys = await players.assign(conn, ids[:2])
    if len(party) > 2:
        prefs = dict(
            await conn.fetch("SELECT uid,animal FROM profiles WHERE uid=ANY($1::bigint[])", ids[2:])
        )
        for uid in ids[2:]:
            key = prefs.get(uid)
            keys.append(
                key
                if key in players.ALL_ANIMALS and key not in keys
                else random.choice([a for a in players.ANIMALS if a not in keys])
            )
    for p, k in zip(party, keys, strict=True):
        p["animal"] = k
    if waiting["kind"] in ("series", "party"):
        contests.start(m, waiting["kind"], party)
    else:
        m["users"] = ids
        m["names"] = [p["name"] for p in party]
        m["game"] = waiting["kind"]
        m["state"] = service.new_round(GAMES[m["game"]], ids[0]) | {"_animals": keys}
    if m.get("direct"):
        m["members"] = ids
    await db.persist(conn, m, announce=True)


async def join(conn, m, user):
    from app.play.service import player_name

    wait = m["state"].get("_lobby")
    if not wait or wait["target"] not in (None, user.id):
        raise closed()
    party = wait["roster"]
    if user.id in [p["uid"] for p in party]:
        raise Invalid(
            tr(
                "Ты уже в игре. Ждём остальных.",
                "You already joined. Waiting for others.",
                "你已加入，正在等待其他玩家。",
            )
        )
    if len(party) >= 8:
        raise Invalid(tr("Все места заняты.", "All seats are taken.", "房间已满。"))
    party.append({"uid": user.id, "name": player_name(user)})
    if m["direct"]:
        m["members"].append(user.id)
        await open_panel(conn, user.id, "room." + m["id"])
    if wait["kind"] != "party":
        await start(conn, m)
    else:
        await db.persist(conn, m)
    return tr("Ты в игре!", "You’re in!", "已加入！"), False


def render_lobby(m, username, viewer=None):
    wait = m["state"]["_lobby"]
    kind = wait["kind"]
    title = name(kind)
    people = wait["roster"]
    host = people[0]["uid"]
    n = len(people)
    seats = f"{n} / {8 if kind == 'party' else 2}"
    body = f"🏆 <b>{title}</b>  ·  {seats}\n\n{blurb(kind)}\n\n"
    body += "\n".join(
        ("👑 " if not i else "• ")
        + user_html(p["name"])
        + (tr(" · ты", " · you", " · 你") if p["uid"] == viewer else "")
        for i, p in enumerate(people)
    )
    prefix = f"l:{m['id']}:"
    rows = []
    if not m["direct"]:
        rows.append([ui.btn(t("В игру"), prefix + "join", "success")])
    if kind == "party":
        body += "\n\n" + tr(
            "Ведущий начинает турнир, когда все в сборе. Через 10 минут без хода он может засчитать поражение за задержку.",
            "The host starts when everyone joins. After 10 minutes without a move the host can call a forfeit.",
            "人齐后由房主开始。若 10 分钟未行动，房主可判超时。",
        )
        if n >= 2 and viewer in (None, host):
            rows.append(
                [
                    ui.btn(
                        tr("🏁 Начать турнир", "🏁 Start tournament", "🏁 开始比赛"),
                        prefix + "start",
                        "primary",
                    )
                ]
            )
    if m["direct"]:
        if viewer == host:
            body += (
                "\n\n"
                + tr(
                    "🔗 Пригласи по ссылке или отправь другу код",
                    "🔗 Share the link or send this code",
                    "🔗 分享链接或发送以下口令",
                )
                + f"\n<code>/join {m['id']}</code>"
            )
            if wait["target"]:
                body += "\n" + tr(
                    "Вход только для выбранного соперника.",
                    "Only your chosen rival can join.",
                    "仅限指定对手加入。",
                )
            link = f"https://t.me/{username}?start=join_{m['id']}"
            rows.append(
                [
                    ui.btn(
                        tr("🔗 Поделиться", "🔗 Share", "🔗 分享"),
                        url="https://t.me/share/url?" + urlencode({"url": link, "text": title}),
                        style="primary",
                    )
                ]
            )
        else:
            body += "\n\n" + tr(
                "Ждём старта. Эту карточку обновит бот.",
                "Waiting for the host. This card updates automatically.",
                "等待房主开始，卡片将自动刷新。",
            )
    if viewer != host and kind == "party":
        rows.append([ui.btn(tr("Выйти", "Leave", "退出"), prefix + "leave")])
    if viewer in (None, host):
        rows.append([ui.btn(tr("Закрыть набор", "Cancel lobby", "取消房间"), prefix + "cancel")])
    if m["direct"]:
        rows.append([club()])
    return ui.Screen(
        picture.cover(title, seats + "   /   " + tr("Сбор игроков", "Lobby", "等待加入"), "🏆", "coop"),
        body,
        ui.markup(rows),
    )


def entry(m):
    wait = m["state"]["_lobby"]
    kind = wait["kind"]
    host = user_html(wait["roster"][0]["name"])
    body = f"🏆 <b>{name(kind)}</b>\n\n👋 {host}\n\n{blurb(kind)}"
    return ui.Screen(
        picture.cover(name(kind), tr("Приглашение", "Invitation", "邀请"), "🏆", "coop"),
        body,
        ui.markup([[ui.btn(t("В игру"), "l:" + m["id"] + ":join", "success")], [club()]]),
    )


async def verify(conn, cb, page=None):
    if not cb.message or cb.message.chat.type != "private" or cb.message.chat.id != cb.from_user.id:
        raise closed()
    actual = await conn.fetchval(
        "SELECT page FROM profiles WHERE uid=$1 AND screen=$2 AND can_message",
        cb.from_user.id,
        cb.message.message_id,
    )
    if not actual or page and page != actual:
        raise Invalid(t("Кнопка устарела."))
    return actual


async def lobby_action(conn, cb):
    found = re.fullmatch(rf"l:({CODE}):(join|start|leave|cancel)", cb.data)
    if not found:
        raise closed()
    mid, action = found.groups()
    m = await db.game_by_id(conn, mid, True)
    if not m or "_lobby" not in m["state"]:
        raise closed()
    uid = cb.from_user.id
    if m["direct"]:
        await verify(conn, cb, ("entry." if action == "join" else "room.") + mid)
    elif (
        m["inline_id"]
        and m["inline_id"] == cb.inline_message_id
        and m["room"] in (None, cb.chat_instance)
    ):
        m["room"] = cb.chat_instance
    else:
        raise closed()
    party = m["state"]["_lobby"]["roster"]
    host = party[0]["uid"]
    if action == "join":
        return await join(conn, m, cb.from_user)
    if action == "leave":
        if uid == host or uid not in [p["uid"] for p in party]:
            raise closed()
        party[:] = [p for p in party if p["uid"] != uid]
        if m["direct"]:
            m["members"].remove(uid)
            await open_panel(conn, uid, "party")
        await db.persist(conn, m)
    elif uid != host:
        raise Invalid(
            tr("Это может сделать только ведущий.", "Only the host can do that.", "仅限房主操作。")
        )
    elif action == "start":
        await start(conn, m)
    else:
        m["state"] = {"_closed": True}
        await db.persist(conn, m)
    return "", False


def ended():
    title = tr("Комната закрыта", "Room closed", "房间已关闭")
    return ui.Screen(
        picture.cover(title),
        f"🏁 <b>{title}</b>",
        ui.markup(
            [[ui.btn(tr("Другие игры", "More games", "更多游戏"), switch_inline_query_current_chat="")]]
        ),
    )


async def quick(conn, user, key, staff=False):
    """A transaction-scoped rendezvous. Serialize only this short join operation."""
    from app.play.service import new_round, player_name

    uid = user.id
    if key not in (*PICKS, "any") or staff and not audience.admin(uid):
        raise closed()
    await conn.execute("SELECT pg_advisory_xact_lock(432858,$1)", int(staff))
    if not await conn.fetchval(
        "SELECT true FROM profiles WHERE uid=$1 AND page='quick' AND can_message FOR UPDATE", uid
    ):
        raise Invalid(t("Кнопка устарела."))
    if await conn.fetchval(
        "SELECT 1 FROM matchmaking WHERE uid=$1 AND joined>now()-interval '5 minutes'", uid
    ):
        raise Invalid(tr("Поиск уже идёт.", "Search already in progress.", "正在匹配。"))
    other = await conn.fetchrow(
        """SELECT q.uid,q.game,p.name FROM matchmaking q
        JOIN profiles p USING(uid) JOIN bot_users u USING(uid)
        WHERE q.uid<>$1 AND q.staff=$2 AND q.joined>now()-interval '5 minutes'
            AND (q.game=$3 OR q.game='any' OR $3='any') AND NOT u.blocked AND p.can_message AND p.page='quick'
        ORDER BY q.joined LIMIT 1 FOR UPDATE OF q,p SKIP LOCKED""",
        uid,
        staff,
        key,
    )
    await conn.execute("DELETE FROM matchmaking WHERE uid=$1", uid)
    if not other or staff and not audience.admin(other["uid"]):
        await conn.execute("INSERT INTO matchmaking(uid,game,staff) VALUES ($1,$2,$3)", uid, key, staff)
        await db.enqueue(conn, f"p:{uid}")
        return
    selected = other["game"] if key == "any" else key
    game = GAMES[random.choice(PICKS) if selected == "any" else selected]
    users = [other["uid"], uid]
    names = [other["name"], player_name(user)]
    await conn.execute("DELETE FROM matchmaking WHERE uid=$1", users[0])
    state = new_round(game, users[0]) | {"_animals": await players.assign(conn, users)}
    mid = db.code()
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,direct,members,room)
        VALUES($1,$2,$3,$4,$5,true,$3,'quick')""",
        mid,
        game.key,
        users,
        names,
        state,
    )
    for player in users:
        await open_panel(conn, player, "room." + mid)


def quick_screen(waiting, staff):
    title = tr("Быстрая игра", "Quick match", "快速匹配")
    if waiting:
        game = waiting["game"]
        sub = tr("Ищем соперника", "Finding a rival", "正在寻找对手")
        body = f"🔎 <b>{sub}</b>\n\n" + (
            tr("Любая из шести игр", "Any of six games", "六款游戏随机匹配")
            if game == "any"
            else name(game)
        )
        if waiting["staff"]:
            body += "  ·  " + tr("Только администраторы", "Admins only", "仅管理员")
        body += "\n\n" + tr(
            "Поле появится здесь. Поиск остановится через 5 минут или при выходе.",
            "Stay here. Search ends in 5 minutes or when you leave.",
            "请留在此页。5 分钟后或离开页面即停止匹配。",
        )
        rows = [[ui.btn(tr("Остановить поиск", "Stop searching", "停止匹配"), "c:stop")]]
    else:
        sub = tr("Один на один", "One on one", "一对一")
        body = f"⚡ <b>{title}</b>\n\n" + tr(
            "Выбери игру. Когда найдётся пара, у каждого появится своё поле в личке бота.\n\nСоперник увидит твоё имя и результат в истории встреч. Контактами делиться не нужно.",
            "Choose a game. When matched, you both play in your own bot chat.\n\nYour rival sees your display name and result in match history. No contact details required.",
            "选择游戏，匹配后双方在各自的机器人私聊中操作。\n\n对手可在交手记录中看到你的昵称和战绩，无需交换联系方式。",
        )
        options = [ui.btn(GAMES[k].icon + " " + name(k), "c:find." + k) for k in PICKS]
        rows = [
            [ui.btn(tr("🎲 Любая из шести", "🎲 Any of six", "🎲 随机匹配"), "c:find.any", "primary")]
        ] + [options[i : i + 2] for i in range(0, len(options), 2)]
        if staff:
            rows.append(
                [
                    ui.btn(
                        tr("🛠 Тест для админов · ❌", "🛠 Admin test · ❌", "🛠 管理员测试 · ❌"),
                        "c:test.ttt",
                    )
                ]
            )
    rows.append([club()])
    return ui.Screen(picture.cover(title, sub, "⚡", "duel"), body, ui.markup(rows))


async def challenge(pool, uid, token):
    from app.club import discovery

    target = await discovery.opponent(pool, uid, token)
    if target is None:
        return ended()
    label = await pool.fetchval("SELECT name FROM player_names WHERE uid=$1", target)
    title = tr("Вызов", "Challenge", "挑战")
    body = f"🤝 <b>{title}</b>  ·  {user_html(label or t('Игрок'))}\n\n" + tr(
        "Выбери игру и передай ссылку другу. Если соперник включил приглашения, бот сообщит ему о вызове.",
        "Pick a game and share the link. Rivals who enabled invitations also get a notice from the bot.",
        "选择游戏并分享链接。若对方已开启邀请提醒，机器人也会通知对方。",
    )
    opts = [ui.btn(GAMES[k].icon + " " + name(k), f"c:vs.{token}.{k}") for k in PICKS]
    rows = [[ui.btn("🏆 " + name("series"), f"c:vs.{token}.series", "primary")]] + [
        opts[i : i + 2] for i in range(0, len(opts), 2)
    ]
    rows.extend(
        [
            [
                ui.choose(
                    "vs " + token + " ",
                    tr("💬 Все игры в чате", "💬 All games in chat", "💬 聊天中选择更多游戏"),
                )
            ],
            [ui.menu_link("rivals", tr("‹ Соперники", "‹ Rivals", "‹ 对手"))],
        ]
    )
    return ui.Screen(
        picture.cover(title, tr("Только для двоих", "Just for two", "仅限两人"), "🤝", "duel"),
        body,
        ui.markup(rows),
    )


async def controls(conn, cb):
    uid = cb.from_user.id
    page = await verify(conn, cb)
    action = cb.data[2:]
    if page == "quick" and action == "stop":
        await conn.execute("DELETE FROM matchmaking WHERE uid=$1", uid)
        await db.enqueue(conn, f"p:{uid}")
    elif page == "quick" and (match := re.fullmatch(r"(find|test)\.([a-z]+)", action)):
        await quick(conn, cb.from_user, match[2], match[1] == "test")
    elif page in ("series", "party") and action == "make." + page:
        await create(conn, cb.from_user, page)
    elif match := re.fullmatch(rf"vs\.({TOKEN})\.([a-z]+)", action):
        from app.club import discovery

        if page != "challenge." + match[1] or match[2] not in (*PICKS, "series"):
            raise closed()
        target = await discovery.opponent(conn, uid, match[1])
        if not target:
            raise closed()
        await create(conn, cb.from_user, match[2], target)
    else:
        raise closed()
    return "", False


async def compete(conn, m, uid, rev, action):
    from app.club import contests

    if rev != m["version"] or uid not in [v["uid"] for v in m["state"]["_contest"]["roster"]]:
        raise Invalid(t("Кнопка устарела."))
    if action == "!advance":
        contests.advance(m, uid)
        await db.persist(conn, m, announce=True)
    else:
        if warning := contests.timeout(m, uid):
            await conn.execute("UPDATE matches SET state=$2 WHERE id=$1", m["id"], m["state"])
            return warning, True
        await db.persist(conn, m, score=True)
    return "", False


def render(m, username=None, viewer=None, *, controls_only=False, compact=False):
    from app.club import contests

    state = m.get("state", {})
    if "_lobby" in state:
        return render_lobby(m, username, viewer)
    if "_closed" in state:
        return ended()
    # Contest scoreboards are drawn at the original board resolution.
    compact = compact and viewer is None and bool(m.get("inline_id"))
    page = ui.match_screen(
        m,
        None if viewer else username,
        controls_only=controls_only,
        compact=compact and "_contest" not in state,
    )
    if "_contest" in state:
        page = contests.decorate(m, page, viewer=viewer, controls_only=controls_only, compact=compact)
    if viewer is not None:
        if "_contest" not in state:
            pair = players.Players.of(m)
            page.text = (
                tr("Ты", "You", "你")
                + "  "
                + user_html(pair.label(m["users"].index(viewer)))
                + "\n\n"
                + page.text
            )
        page.keyboard.inline_keyboard.append([club(), ui.menu_link("cards", t("🔒 Мои партии"))])
    return page


async def unlocks(pool, m, uid, page):
    from app.club import rewards

    if (
        "result" in m["state"]
        and uid in m["users"]
        and 0 not in m["users"]
        and not m["state"].get("_practice")
    ):
        earned = await rewards.new_unlocks(
            pool, uid, m["id"], m["version"] - int(m["replay"] is not None)
        )
        if earned:
            if len((page.text + earned).encode("utf-16-le")) <= 2010:
                page.text += "\n\n" + earned
            page.keyboard.inline_keyboard.insert(
                -1, [ui.menu_link("awards", tr("🥇 Мои награды", "🥇 My rewards", "🥇 我的奖励"))]
            )
    return page


async def panel(pool, p, username):
    from app.club import discovery, rewards

    page = p["page"]
    uid = p["uid"]
    if page in ("club", "daily", "suggestions", "rivals") or page.startswith("rivals."):
        return await discovery.screen(pool, p, username)
    if page in ("awards", "week", "week.prev", "collection", "animal"):
        return await rewards.screen(pool, p)
    if page in ("series", "party"):
        return await asyncio.to_thread(start_screen, page)
    if page == "quick":
        waiting = await pool.fetchrow(
            "SELECT * FROM matchmaking WHERE uid=$1 AND joined>now()-interval '5 minutes'", uid
        )
        return await asyncio.to_thread(quick_screen, waiting, audience.admin(uid))
    if page.startswith("challenge."):
        return await challenge(pool, uid, page.split(".")[1])
    if page.startswith(("room.", "entry.")):
        m = await db.game_by_id(pool, page.split(".")[1])
        if m and m.get("direct") and uid in m["members"] and "_closed" not in m["state"]:
            return await unlocks(pool, m, uid, await asyncio.to_thread(render, m, username, uid))
        if page.startswith("entry.") and allowed(m, uid):
            return await asyncio.to_thread(entry, m)
        closed_page = await asyncio.to_thread(ended)
        closed_page.keyboard = ui.markup([[club()]])
        return closed_page
    return None
