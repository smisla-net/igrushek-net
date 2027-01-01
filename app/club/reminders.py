"""Opt-in player notifications, independent of announcements and of game edits."""

import asyncio
import logging
import re
import time
from datetime import date, datetime, timedelta

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import BufferedInputFile

from app import db
from app.catalog import GAMES
from app.clock import MSK
from app.delivery.emoji_delivery import user_html
from app.delivery.mirrors import recipient
from app.graphics import picture, rendering
from app.locales import msg, title, using
from app.play import rooms, ui

log = logging.getLogger("notices")
FIELDS = {"turn": "turn_alerts", "weekly": "weekly", "invite": "challenges"}


def screen(profile):
    heading = msg("club.notifications")
    text = "⏰ <b>" + heading + "</b>\n\n" + msg("club.your_turn_one_reminder_after")
    labels = {
        "turn": msg("club.your_turn"),
        "weekly": msg("club.weekly_recap"),
        "invite": msg("club.challenges"),
    }
    options = []
    for kind, field in FIELDS.items():
        active = profile[field]
        options.append([ui.toggle(labels[kind], active, f"n:{kind}.{int(not active)}")])
    rows = [*options, [ui.back()]]
    return ui.Screen(
        picture.cover(heading, msg("club.your_choice"), "🔔", "coop"),
        text,
        ui.markup(rows),
        rich=ui.rich_body(text),
    )


async def handle(conn, cb):
    action = cb.data[2:]
    uid = cb.from_user.id
    if change := re.fullmatch(r"(turn|weekly|invite)\.([01])", action):
        await rooms.verify(conn, cb, "alerts")
        kind = change[1]
        active = change[2] == "1"
    elif action.startswith("off.") and action[4:] in FIELDS:
        kind = action[4:]
        active = False
    elif found := re.fullmatch(rf"open\.({rooms.CODE})", action):
        m = await db.game_by_id(conn, found[1])
        if rooms.allowed(m, uid) and m["state"]["_lobby"]["target"] == uid:
            dest = "entry."
        elif m and m["direct"] and uid in m["members"]:
            dest = "room."
        elif m and m["inline_id"] and uid in m["users"] and len(m["users"]) == 2:
            dest = "hand."
        else:
            raise rooms.closed()
        await rooms.open_panel(conn, uid, dest + m["id"])
        return msg("club.opened_in_the_bot_menu"), False
    else:
        raise rooms.closed()
    # Dynamic identifier comes from this module's fixed allowlist.
    page = await conn.fetchval(
        f"UPDATE profiles SET {FIELDS[kind]}=$2 WHERE uid=$1 RETURNING page", uid, active
    )
    if not active:
        await conn.execute(
            "UPDATE club_notices SET status='skipped' WHERE uid=$1 AND kind=$2 AND status='ready'",
            uid,
            kind,
        )
    if page == "alerts":
        await db.enqueue(conn, f"p:{uid}")
    return (msg("club.enabled") if active else msg("club.disabled")), False


async def schedule(pool, now):
    await pool.execute(
        """WITH gone AS (DELETE FROM matchmaking WHERE joined<=$1 RETURNING uid)
        INSERT INTO delivery(target) SELECT 'p:'||uid FROM gone JOIN profiles USING(uid) WHERE page='quick'
        ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,auto_card=false,due=now()""",
        now - rooms.WAIT,
    )
    # Only one waiting board can cause a nudge per player per day. No guesses or secrets in the queue.
    await pool.execute(
        """INSERT INTO club_notices(uid,kind,subject,revision)
      SELECT DISTINCT ON (p.uid) p.uid,'turn',m.id,m.version FROM profiles p
      JOIN bot_users b ON b.uid=p.uid JOIN matches m ON m.users @> ARRAY[p.uid]
      WHERE p.can_message AND p.turn_alerts AND NOT b.blocked AND (m.direct OR m.inline_id IS NOT NULL)
        AND cardinality(m.users)=2 AND NOT 0=ANY(m.users)
        AND NOT m.state?'result' AND NOT m.state?'_lobby' AND coalesce(m.state->>'_practice','false')='false'
        AND m.updated BETWEEN $1::timestamptz - interval '72 hours' AND $1::timestamptz - interval '1 hour'
        AND (CASE WHEN m.state?'turn' THEN m.users[(m.state->>'turn')::int+1]=p.uid
             ELSE m.state->'pending'->>(array_position(m.users,p.uid)-1) IS NULL END)
        AND NOT EXISTS (SELECT FROM club_notices n WHERE n.uid=p.uid AND n.kind='turn'
            AND (n.created > $1::timestamptz-interval '24 hours' OR (n.subject=m.id AND n.revision=m.version)))
      ORDER BY p.uid,m.updated DESC,m.id ON CONFLICT DO NOTHING""",
        now,
    )
    now = now.astimezone(MSK)
    monday = now.date() - timedelta(days=now.weekday())
    # Never send a stale weekly summary after Monday.
    if not now.weekday() and now.hour >= 9:
        start = monday - timedelta(days=7)
        await pool.execute(
            """INSERT INTO club_notices(uid,kind,subject)
          SELECT p.uid,'weekly',$1 FROM profiles p JOIN bot_users u USING(uid)
          WHERE p.can_message AND p.weekly AND NOT u.blocked AND EXISTS(
            SELECT FROM player_history h WHERE h.uid=p.uid AND h.played_at>=$2 AND h.played_at<$3)
          ON CONFLICT DO NOTHING""",
            start.isoformat(),
            datetime.combine(start, datetime.min.time(), tzinfo=MSK),
            datetime.combine(monday, datetime.min.time(), tzinfo=MSK),
        )


def needed(m, uid, revision):
    if not m or m["version"] != revision or uid not in m["users"] or len(m["users"]) != 2:
        return False
    s = m["state"]
    if "result" in s or s.get("_practice") or 0 in m["users"]:
        return False
    seat = m["users"].index(uid)
    return s.get("turn", seat) == seat and s.get("pending", [None, None])[seat] is None


async def content(pool, item):
    uid, kind, subject = item["uid"], item["kind"], item["subject"]
    off = ui.btn(msg("club.turn_off"), "n:off." + kind)
    if kind == "weekly":
        from app.club import rewards

        start = date.fromisoformat(subject)
        if datetime.now(MSK).date() != start + timedelta(days=7):
            return None
        card = await rewards.week_screen(pool, uid, start)
        return card.text, card.image, ui.markup([[off]])
    m = await db.game_by_id(pool, subject)
    if kind == "turn":
        if not needed(m, uid, item["revision"]):
            return None
        game = GAMES[m["game"]]
        text = f"{game.icon} <b>{title(game)}</b>\n\n" + msg("club.your_turn_ready_to_play")
    else:
        if not rooms.allowed(m, uid) or m["state"]["_lobby"]["target"] != uid:
            return None
        wait = m["state"]["_lobby"]
        text = (
            f"🤝 <b>{rooms.name(wait['kind'])}</b>\n\n"
            + user_html(wait["roster"][0]["name"])
            + msg("club.challenged_you_to_a_rematch")
        )
    if await pool.fetchval(
        "SELECT EXISTS(SELECT FROM bot_users WHERE uid=ANY($1::bigint[]) AND blocked)", m["users"]
    ):
        return None
    return (
        text,
        None,
        ui.markup([[ui.btn(msg("club.open"), "n:open." + subject, "primary"), off]]),
    )


async def deliver(pool, bot, *, renderer=None):
    item = await pool.fetchrow("""WITH job AS (
        SELECT * FROM club_notices WHERE status='ready' AND due<=now() ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
        UPDATE club_notices n SET status='unknown',attempts=n.attempts+1 FROM job j
        WHERE (n.uid,n.kind,n.subject,n.revision)=(j.uid,j.kind,j.subject,j.revision) RETURNING n.*""")
    if not item:
        return None
    uid, kind, subject = item["uid"], item["kind"], item["subject"]
    status = "skipped"
    delay = 0
    address = await pool.fetchrow(
        f"""SELECT bot_id, coalesce(preference,telegram_lang) AS lang FROM profiles JOIN bot_users USING(uid)
        WHERE uid=$1 AND can_message AND NOT blocked AND {FIELDS[kind]}""",
        uid,
    )
    bot = recipient(bot, address["bot_id"]) if address else None
    lang = address["lang"] if bot else None
    if lang:
        with using(lang), rendering.capture(renderer):
            result = await content(pool, item)
        if result:
            text, image, keyboard = result
            image = await rendering.resolve(image, renderer)
            args = {
                "chat_id": uid,
                "protect_content": True,
                "parse_mode": "HTML",
                "reply_markup": keyboard,
                "request_timeout": 10,
            }
            try:
                if image:
                    await bot.send_photo(
                        **args, photo=BufferedInputFile(image, filename="week.jpg"), caption=text
                    )
                else:
                    await bot.send_message(**args, text=text)
                status = "sent"
            except TelegramForbiddenError:
                await pool.execute(
                    """UPDATE profiles SET can_message=false,news=false,turn_alerts=false,
                    challenges=false,weekly=false,card_notice=NULL WHERE uid=$1 AND bot_id=$2""",
                    uid,
                    address["bot_id"],
                )
                status = "failed"
            except TelegramRetryAfter as exc:
                delay = exc.retry_after + 1
                status = "ready" if item["attempts"] < 4 else "failed"
            except TelegramNetworkError, TimeoutError:
                status = "unknown"
            except TelegramAPIError:
                status = "failed"
    await pool.execute(
        """UPDATE club_notices SET status=$5,due=now()+make_interval(secs=>$6)
        WHERE uid=$1 AND kind=$2 AND subject=$3 AND revision=$4""",
        uid,
        kind,
        subject,
        item["revision"],
        status,
        delay,
    )
    return delay


async def worker(pool, bot, *, renderer=None):
    next_check = 0
    while True:
        try:
            if time.monotonic() >= next_check:
                await schedule(pool, datetime.now(MSK))
                next_check = time.monotonic() + 60
            delay = await deliver(pool, bot, renderer=renderer)
            await asyncio.sleep(3 if delay is None else max(delay, 0.5))
        except Exception as exc:  # noqa: BLE001 - isolate optional notifications
            log.warning("player notice error %s", type(exc).__name__)
            await asyncio.sleep(10)
