"""Minimal activity and preferences. Inline play never subscribes a user to DMs."""

import os

from app.graphics import picture
from app.locales import LANGUAGES, detect, msg
from app.play import ui


def admin(uid):
    return uid > 0 and str(uid) in {s.strip() for s in os.getenv("BOT_ADMIN_IDS", "").split(",")}


_VISIT = """
        ON CONFLICT(uid) DO UPDATE SET last_seen=now(), name=excluded.name,telegram_lang=excluded.telegram_lang
        WHERE bot_users.last_seen<now()-interval '1 minute'
           OR bot_users.name<>excluded.name OR bot_users.telegram_lang<>excluded.telegram_lang
        """


async def visit_many(conn, users, names):
    """Refresh each distinct visitor once, then read preferences under the same locks."""
    ids = [u.id for u in users]
    await conn.execute(
        """INSERT INTO bot_users(uid,name,telegram_lang)
           SELECT * FROM unnest($1::bigint[],$2::text[],$3::text[]) ORDER BY 1"""
        + _VISIT,
        ids,
        names,
        [detect(u.language_code) for u in users],
    )
    rows = await conn.fetch(
        """SELECT uid, coalesce(preference,telegram_lang) AS lang, blocked
           FROM bot_users WHERE uid=ANY($1::bigint[])""",
        ids,
    )
    return {r["uid"]: (r["lang"], r["blocked"] and not admin(r["uid"])) for r in rows}


async def visit(conn, user, name):
    # Keep one row per Telegram ID. Never store queries or callback data in analytics.
    lang = detect(getattr(user, "language_code", None))
    row = await conn.fetchrow(
        "INSERT INTO bot_users(uid,name,telegram_lang) VALUES ($1,$2,$3)"
        + _VISIT
        + " RETURNING coalesce(preference,telegram_lang) AS lang, blocked",
        user.id,
        name,
        lang,
    )
    if not row:
        row = await conn.fetchrow(
            "SELECT coalesce(preference,telegram_lang) AS lang, blocked FROM bot_users WHERE uid=$1",
            user.id,
        )
    return row["lang"], row["blocked"] and not admin(user.id)


def settings(p):
    selected = p.get("preference")
    name = msg("admin.settings")
    head = msg("admin.language")
    news = msg("admin.updates")
    on = p["news"]
    text = msg(
        "admin.settings_text",
        heading=name,
        language=head,
        current=LANGUAGES[p["lang"]],
        news=news,
        state=msg("admin.on") if on else msg("admin.off"),
        uid=p["uid"],
    )

    def choice(k, label):
        chosen = (selected or "auto") == k
        return ui.menu_link("lang." + k, ("✓ " if chosen else "") + label, "success" if chosen else None)

    rows = [
        [choice(k, v) for k, v in LANGUAGES.items()],
        [choice("auto", msg("admin.auto"))],
        [ui.menu_link("alerts", msg("admin.notifications"))],
        [
            ui.menu_link(
                "news.off" if on else "news.on",
                msg("admin.news_off") if on else msg("admin.news_on"),
            )
        ],
        [
            ui.menu_link("cards", msg("admin.my_games")),
            ui.menu_link("home", msg("admin.menu")),
        ],
    ]
    return ui.Screen(picture.cover(name, head + "  /  " + news), text, ui.markup(rows))
