"""Owner-only Telegram dashboard. Never route operator text through game search."""

import re

from app import db
from app.delivery import latency
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import LANGUAGES, msg, title
from app.management import audience, broadcast
from app.model import Invalid
from app.play import ui

SEGMENTS = ("all", *LANGUAGES)


def button(title, action, style=None):
    return ui.btn(title, "a:" + action, style)


async def show(conn, uid, page):
    await conn.execute(
        "UPDATE profiles SET page=$2,card_notice=NULL,updated=now() WHERE uid=$1", uid, "admin." + page
    )
    await db.enqueue(conn, f"p:{uid}")


async def input_text(conn, uid, current, text):
    if not audience.admin(uid):
        raise Invalid(msg("admin.access_denied"))
    if current.startswith("admin.write."):
        lang = current.split(".")[2]
        if not text or len(text) > 650:
            await show(conn, uid, "write." + lang + ".length")
        else:
            code = await broadcast.preview(conn, uid, lang, text)
            await show(conn, uid, "preview." + code)
    elif current.startswith("admin.find"):
        if re.fullmatch(r"[1-9][0-9]{0,17}", text) and await conn.fetchval(
            "SELECT 1 FROM bot_users WHERE uid=$1", int(text)
        ):
            await show(conn, uid, "person." + text)
        else:
            await show(conn, uid, "find.missing")
    else:
        await db.enqueue(conn, f"p:{uid}")


async def handle(conn, cb, action):
    uid = cb.from_user.id
    if (
        not audience.admin(uid)
        or not cb.message
        or cb.message.chat.type != "private"
        or cb.message.chat.id != uid
    ):
        raise Invalid(msg("admin.access_denied"))
    current = await conn.fetchval(
        "SELECT page FROM profiles WHERE uid=$1 AND screen=$2 FOR UPDATE", uid, cb.message.message_id
    )
    if not current or (action != "home" and not current.startswith("admin.")):
        raise Invalid(msg("admin.reopen"))
    if (
        action in {"home", "new", "find", "reports", "latency", "hour"}
        or action.startswith("write.")
        and action[6:] in SEGMENTS
    ):
        page = action
    elif match := re.fullmatch(r"send\.([\w-]{12})\.(0|60|1440)", action):
        if current != "admin.preview." + match[1]:
            raise Invalid(msg("admin.review_first"))
        await broadcast.confirm(conn, uid, match[1], int(match[2]))
        page = "reports"
    elif match := re.fullmatch(r"stop\.([\w-]{12})", action):
        await broadcast.cancel(conn, uid, match[1])
        page = "reports"
    elif match := re.fullmatch(r"(check|apply)\.([01])\.([1-9][0-9]{0,17})", action):
        subject = int(match[3])
        check = f"check.{match[2]}.{subject}"
        if audience.admin(subject) or current != "admin." + (
            "person." + str(subject) if match[1] == "check" else check
        ):
            raise Invalid(msg("admin.repeat_lookup"))
        page = check
        if match[1] == "apply":
            block = bool(int(match[2]))
            if await conn.fetchval(
                "UPDATE bot_users SET blocked=$2 WHERE uid=$1 AND blocked<>$2 RETURNING uid",
                subject,
                block,
            ):
                await conn.execute(
                    "INSERT INTO moderation(actor,subject,blocked) VALUES($1,$2,$3)", uid, subject, block
                )
                if block:
                    await conn.execute(
                        "UPDATE profiles SET news=false,turn_alerts=false,weekly=false,challenges=false WHERE uid=$1",
                        subject,
                    )
            page = "person." + str(subject)
    else:
        raise Invalid(msg("admin.reopen"))
    await show(conn, uid, page)
    return "", False


async def overview(pool):
    counts = await pool.fetchrow("""SELECT count(*) AS total,
        count(*) FILTER(WHERE last_seen>now()-interval '24 hours') AS day,
        count(*) FILTER(WHERE last_seen>now()-interval '7 days') AS week,
        count(*) FILTER(WHERE p.can_message AND p.news AND NOT blocked) AS subscribed,
        count(*) FILTER(WHERE p.can_message AND NOT blocked) AS reachable,
        count(*) FILTER(WHERE coalesce(preference,telegram_lang)='ru') AS ru,
        count(*) FILTER(WHERE coalesce(preference,telegram_lang)='en') AS en,
        count(*) FILTER(WHERE coalesce(preference,telegram_lang)='zh') AS zh,
        count(*) FILTER(WHERE blocked) AS blocked
        FROM bot_users u LEFT JOIN profiles p USING(uid)""")
    active = await pool.fetchval("""SELECT count(*) FROM matches WHERE (inline_id IS NOT NULL OR direct)
        AND cardinality(users)=2 AND NOT 0=ANY(users) AND NOT state?'result' AND COALESCE(state->>'_practice','false')='false'
        AND updated>now()-interval '72 hours'""")
    recent = await pool.fetch("""SELECT game,count(*) AS n,sum(count(*)) OVER() AS total FROM match_history
        WHERE played_at>now()-interval '7 days' GROUP BY game ORDER BY n DESC,game LIMIT 5""")
    lines = [
        msg(
            "admin.popular_row",
            rank=i,
            title=title(ui.GAMES[r["game"]]) if r["game"] in ui.GAMES else msg("admin.archive"),
            count=r["n"],
        )
        for i, r in enumerate(recent, 1)
    ]
    summary = msg(
        "admin.overview",
        brand=msg("admin.brand"),
        active=active,
        finished=recent[0]["total"] if recent else 0,
        **counts,
    )
    ranking = "\n".join([msg("admin.popular"), *lines]) if lines else msg("admin.no_results")
    return summary + "\n\n" + ranking


async def screen(pool, p):
    uid = p["uid"]
    if not audience.admin(uid):
        raise Invalid(msg("admin.access_denied"))
    _, part, *args = p["page"].split(".")
    segments = {"all": msg("admin.all_subscribers"), **LANGUAGES}
    back = [button(msg("admin.back"), "home"), ui.menu_link("home", msg("admin.menu"))]
    name = msg("admin.dashboard")
    sub = msg("admin.brand")
    if part in ("latency", "hour"):
        name = msg("admin.latency")
        minutes = 15 if part == "latency" else 60
        sub = msg("admin.recent_minutes", minutes=minutes)
        text = await latency.report(pool, minutes)
        rows = [
            [
                button(msg("admin.quarter_hour"), "latency"),
                button(msg("admin.hour"), "hour"),
                button(msg("admin.refresh"), part),
            ],
            back,
        ]
    elif part == "new":
        name = msg("admin.broadcast")
        text = msg("admin.choose_audience")
        rows = [[button(label, "write." + key)] for key, label in segments.items()] + [back]
    elif part == "write":
        name = msg("admin.new_text")
        sub = segments[args[0]]
        text = msg("admin.compose", audience=sub)
        if len(args) > 1:
            text += "\n\n" + msg("admin.too_long")
        rows = [[button(msg("admin.change_audience"), "new")], back]
    elif part == "preview":
        name = msg("admin.preview")
        draft = await pool.fetchrow(
            """SELECT *, (SELECT count(*) FROM campaign_queue WHERE campaign=c.id) AS recipients
             FROM campaigns c WHERE author=$1 AND id=$2 AND status='draft'""",
            uid,
            args[0],
        )
        rows = []
        text = msg("admin.expired")
        if draft:
            count = draft["recipients"]
            sub = segments[draft["audience"]]
            text = msg("admin.preview_body", audience=sub, count=count, body=user_html(draft["body"]))
            if count:
                action = f"send.{args[0]}."
                rows.extend(
                    [
                        [button(msg("admin.send_now", count=count), action + "0", "success")],
                        [
                            button(msg("admin.in_hour"), action + "60"),
                            button(msg("admin.in_day"), action + "1440"),
                        ],
                    ]
                )
            else:
                text += "\n\n" + msg("admin.empty_audience")
            rows.append(
                [
                    button(msg("admin.rewrite"), "write." + draft["audience"]),
                    button(msg("admin.cancel"), "stop." + args[0]),
                ]
            )
        rows.append(back)
    elif part == "reports":
        name = msg("admin.broadcasts")
        reports = await pool.fetch(
            """SELECT c.id,c.audience,c.status,c.send_at,left(c.body,38) AS excerpt,
           count(*) AS total,count(*) FILTER(WHERE q.status='sent') AS sent,
           count(*) FILTER(WHERE q.status='failed') AS failed,
           count(*) FILTER(WHERE q.status='skipped') AS skipped,count(*) FILTER(WHERE q.status='unknown') AS uncertain
           FROM campaigns c LEFT JOIN campaign_queue q ON c.id=q.campaign WHERE author=$1 AND c.send_at IS NOT NULL
           GROUP BY c.id ORDER BY (c.status='queued') DESC,c.created DESC LIMIT 5""",
            uid,
        )
        rows = []
        text = msg("admin.reports")
        for i, r in enumerate(reports, 1):
            status = msg("admin.status_" + r["status"])
            text += "\n\n" + msg(
                "admin.report_row",
                index=i,
                status=status,
                scheduled=r["send_at"],
                excerpt=user_html(r["excerpt"]),
                sent=r["sent"],
                total=r["total"],
                failed=r["failed"],
                skipped=r["skipped"],
                uncertain=r["uncertain"],
            )
            if r["status"] == "queued":
                rows.append([button(msg("admin.stop", index=i), "stop." + r["id"], "danger")])
        text += "\n\n" + (msg("admin.unknown_status") if reports else msg("admin.no_broadcasts"))
        rows.extend([[button(msg("admin.refresh"), "reports"), button(msg("admin.new"), "new")], back])
    elif part == "find":
        name = msg("admin.player")
        text = msg("admin.find_player")
        if args:
            text += "\n\n" + msg("admin.not_found")
        rows = [back]
    elif part in ("person", "check"):
        name = msg("admin.player")
        subject = int(args[-1])
        info = await pool.fetchrow(
            """SELECT u.*,coalesce(preference,telegram_lang) AS lang,p.news,
            (SELECT coalesce(sum(played),0) FROM scores WHERE uid=u.uid) AS played
            FROM bot_users u LEFT JOIN profiles p USING(uid) WHERE u.uid=$1""",
            subject,
        )
        text = msg(
            "admin.player_details",
            player=user_html(info["name"]),
            uid=subject,
            lang=LANGUAGES[info["lang"]],
            played=info["played"],
            last_seen=info["last_seen"],
            news=msg("admin.on") if info["news"] else msg("admin.off"),
            access=msg("admin.blocked") if info["blocked"] else msg("admin.allowed"),
        )
        rows = []
        if not audience.admin(subject):
            block = not info["blocked"]
            label = msg("admin.block") if block else msg("admin.unblock")
            op = "check" if part == "person" else "apply"
            if part == "check":
                text += "\n\n" + msg("admin.confirm_action")
                label = msg("admin.confirm", action=label)
            rows.append([button(label, f"{op}.{int(block)}.{subject}", "danger" if block else "success")])
        rows.extend([[button(msg("admin.other_player"), "find")], back])
    else:
        text = await overview(pool)
        rows = [
            [button(msg("admin.show_latency"), "latency")],
            [
                button(msg("admin.start_broadcast"), "new", "primary"),
                button(msg("admin.show_reports"), "reports"),
            ],
            [button(msg("admin.find_by_id"), "find"), button(msg("admin.refresh"), "home")],
            [ui.menu_link("home", msg("admin.menu"))],
        ]
    return ui.Screen(picture.cover(name, sub), text, ui.markup(rows))
