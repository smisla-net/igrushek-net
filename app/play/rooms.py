"""Private mirrored boards, opt-in matchmaking and shared inline competition lobbies."""

import asyncio
import random
import re
from datetime import timedelta
from html import escape
from urllib.parse import urlencode

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db
from app import locales as loc
from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import msg
from app.management import audience
from app.model import Invalid
from app.play import navigation, players, ui

CODE = r"[a-zA-Z0-9_-]{12}"
PICKS = ("ttt", "rps", "four", "cipher", "mines", "fleet")
TOKEN = r"[0-9a-f]{16}"
WAIT = timedelta(minutes=5)


def closed():
    return Invalid(msg("play.this_room_is_closed_or"))


def club():
    return ui.back()


def name(kind):
    if kind == "series":
        return msg("play.first_to_three")
    if kind == "party":
        return msg("play.tournament")
    return loc.title(GAMES[kind])


def blurb(kind):
    if kind == "series":
        return msg("play.win_three_duels_each_round")
    if kind == "party":
        return msg("play.2_to_8_players_winners")
    return loc.summary(GAMES[kind])


def _pick_list():
    return "\n".join(f"{i}. {GAMES[key].icon} {escape(name(key))}" for i, key in enumerate(PICKS, 1))


def start_screen(kind):
    title = name(kind)
    body = f"🏆 <b>{title}</b>\n\n{blurb(kind)}\n\n" + msg("play.choose_the_invitation_from_telegrams")
    body += "\n\n" + msg("play.share_a_room_link_to")
    rows = [
        [ui.choose(kind, msg("play.play_in_chat"))],
        [ui.btn(msg("play.create_room"), "c:make." + kind)],
        [ui.back()],
    ]
    return ui.Screen(
        picture.cover(
            title,
            msg("play.game_club_3"),
            "🏆",
            "coop" if kind == "party" else "duel",
        ),
        body,
        ui.markup(rows),
    )


def inline_offer(kind, host, code, thumbnail=None):
    title = name(kind)
    text = f"🏆 <b>{title}</b>\n\n👋 {user_html(host)}\n\n{blurb(kind)}\n\n" + msg(
        "play.tap_join_to_take_a"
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
        reply_markup=ui.markup([[ui.btn(msg("ui.join"), key, "success")]]),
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


async def open_panel(conn, uid, page, *, remember=False):
    stack = []
    if remember:
        p = await conn.fetchrow("SELECT page,trail FROM profiles WHERE uid=$1 FOR UPDATE", uid)
        if p:
            stack = navigation.trail(p["page"], p["trail"], page)
    await conn.execute(
        "UPDATE profiles SET page=$2,trail=$3,card_notice=NULL,updated=now() WHERE uid=$1",
        uid,
        page,
        stack,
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
    await open_panel(conn, user.id, "room." + mid, remember=True)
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
        """INSERT INTO matches(id,game,users,names,state,inline_id,locale,bot_id)
        VALUES($1,'ttt',ARRAY[$2::bigint],ARRAY[$3::text],$4,$5,$6,$7) ON CONFLICT DO NOTHING""",
        mid,
        offer["owner"],
        offer["name"],
        lobby(kind, offer["owner"], offer["name"], offer["opponent"], offer["code"]),
        inline_id,
        offer["locale"],
        offer["bot_id"],
    )
    m = await db.game_by_id(conn, mid, True)
    if (
        not m
        or m["bot_id"] != offer["bot_id"]
        or m["inline_id"] != inline_id
        or m["state"].get("_lobby", {}).get("offer") != offer["code"]
    ):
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
        raise Invalid(msg("play.wait_for_a_second_player"))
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
        raise Invalid(msg("play.you_already_joined_waiting_for"))
    if len(party) >= 8:
        raise Invalid(msg("play.all_seats_are_taken"))
    party.append({"uid": user.id, "name": player_name(user)})
    if m["direct"]:
        m["members"].append(user.id)
        await open_panel(conn, user.id, "room." + m["id"])
    if wait["kind"] != "party":
        await start(conn, m)
    else:
        await db.persist(conn, m)
    return msg("play.youre_in"), False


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
        + (msg("play.you") if p["uid"] == viewer else "")
        for i, p in enumerate(people)
    )
    prefix = f"l:{m['id']}:"
    rows = []
    if not m["direct"]:
        rows.append([ui.btn(msg("ui.join"), prefix + "join", "success")])
    if kind == "party":
        body += "\n\n" + msg("play.the_host_starts_when_everyone")
        if n >= 2 and viewer in (None, host):
            rows.append(
                [
                    ui.btn(
                        msg("play.start_tournament"),
                        prefix + "start",
                        "primary",
                    )
                ]
            )
    if m["direct"]:
        if viewer == host:
            body += "\n\n" + msg("play.share_the_link_or_send") + f"\n<code>/join {m['id']}</code>"
            if wait["target"]:
                body += "\n" + msg("play.only_your_chosen_rival_can")
            link = f"https://t.me/{username}?start=join_{m['id']}"
            rows.append(
                [
                    ui.btn(
                        msg("play.share"),
                        url="https://t.me/share/url?" + urlencode({"url": link, "text": title}),
                        style="primary",
                    )
                ]
            )
        else:
            body += "\n\n" + msg("play.waiting_for_the_host_this")
    if viewer != host and kind == "party":
        rows.append([ui.btn(msg("play.leave"), prefix + "leave")])
    if viewer in (None, host):
        rows.append([ui.btn(msg("play.cancel_lobby"), prefix + "cancel")])
    if m["direct"]:
        rows.append([club()])
    return ui.Screen(
        picture.cover(title, seats + "   /   " + msg("play.lobby"), "🏆", "coop"),
        body,
        ui.markup(rows),
    )


def entry(m):
    wait = m["state"]["_lobby"]
    kind = wait["kind"]
    host = user_html(wait["roster"][0]["name"])
    body = f"🏆 <b>{name(kind)}</b>\n\n👋 {host}\n\n{blurb(kind)}"
    return ui.Screen(
        picture.cover(name(kind), msg("play.invitation"), "🏆", "coop"),
        body,
        ui.markup([[ui.btn(msg("ui.join"), "l:" + m["id"] + ":join", "success")], [club()]]),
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
        raise Invalid(msg("ui.button_expired"))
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
        and m.get("bot_id", 0) == db.source_bot.get()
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
        raise Invalid(msg("play.only_the_host_can_do"))
    elif action == "start":
        await start(conn, m)
    else:
        m["state"] = {"_closed": True}
        await db.persist(conn, m)
    return "", False


def ended():
    title = msg("play.room_closed")
    return ui.Screen(
        picture.cover(title),
        f"🏁 <b>{title}</b>",
        ui.markup([[ui.btn(msg("play.more_games"), switch_inline_query_current_chat="")]]),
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
        raise Invalid(msg("ui.button_expired"))
    if await conn.fetchval(
        "SELECT 1 FROM matchmaking WHERE uid=$1 AND joined>now()-interval '5 minutes'", uid
    ):
        raise Invalid(msg("play.search_already_in_progress"))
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
        await open_panel(conn, player, "room." + mid, remember=True)


def quick_screen(waiting, staff):
    title = msg("play.quick_match")
    if waiting:
        game = waiting["game"]
        sub = msg("play.finding_a_rival")
        body = f"🔎 <b>{sub}</b>\n\n" + (msg("play.any_of_six_games") if game == "any" else name(game))
        if waiting["staff"]:
            body += "  ·  " + msg("play.admins_only")
        body += "\n\n" + msg("play.stay_here_search_ends_in")
        rows = [[ui.btn(msg("play.stop_searching"), "c:stop")]]
    else:
        sub = msg("play.one_on_one")
        body = f"⚡ <b>{title}</b>\n\n" + msg("play.choose_a_game_when_matched")
        choices = [ui.btn(f"{GAMES[k].icon} {name(k)}", "c:find." + k) for k in PICKS]
        rows = [[ui.btn(msg("play.any_of_six"), "c:find.any", "primary")]]
        # Keep long game titles on their own row, also on narrow clients.
        line = []
        for item in choices:
            if len(item.text) > 13:
                if line:
                    rows.append(line)
                    line = []
                rows.append([item])
            else:
                line.append(item)
                if len(line) == 2:
                    rows.append(line)
                    line = []
        if line:
            rows.append(line)
    rows.append([ui.back()])
    return ui.Screen(
        picture.cover(title, sub, "⚡", "duel"), body, ui.markup(rows), rich=ui.rich_body(body)
    )


async def challenge(pool, uid, token):
    from app.club import discovery

    target = await discovery.opponent(pool, uid, token)
    if target is None:
        return ended()
    label = await pool.fetchval("SELECT name FROM player_names WHERE uid=$1", target)
    title = msg("play.challenge")
    body = f"🤝 <b>{title}</b>  ·  {user_html(label or msg('ui.player'))}\n\n" + msg(
        "play.pick_a_game_and_share"
    )
    body += "\n\n" + _pick_list()
    rows = [
        [
            ui.btn(msg("club.first_to_3"), f"c:vs.{token}.series", "primary"),
            ui.choose(f"vs {token} ", msg("club.in_chat")),
        ],
        [ui.btn(str(i), f"c:vs.{token}.{k}") for i, k in enumerate(PICKS, 1)],
        [ui.back()],
    ]
    return ui.Screen(
        picture.cover(title, msg("play.just_for_two"), "🤝", "duel"),
        body,
        ui.markup(rows),
    )


async def controls(conn, cb):
    uid = cb.from_user.id
    page = await verify(conn, cb)
    action = cb.data[2:]
    if page == "quick" and action == "stop":
        staff = await conn.fetchval("DELETE FROM matchmaking WHERE uid=$1 RETURNING staff", uid)
        if staff and audience.admin(uid):
            from app.management import admin

            await admin.show(conn, uid, "staff")
        else:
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
        raise Invalid(msg("ui.button_expired"))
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
                msg("play.you_2")
                + "  "
                + user_html(pair.label(m["users"].index(viewer)))
                + "\n\n"
                + page.text
            )
        page.keyboard.inline_keyboard.append([ui.back()])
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
            page.keyboard.inline_keyboard.insert(-1, [ui.menu_link("awards", msg("play.my_rewards"))])
    return page


async def panel(pool, p, username):
    from app.club import discovery, rewards

    page = p["page"]
    uid = p["uid"]
    if page in ("arena", "account"):
        return await asyncio.to_thread(ui.menu, p, username)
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
