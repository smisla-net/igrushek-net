"""Minimal activity and preferences. Inline play never subscribes a user to DMs."""

import os
import re

from app import locales as loc
from app.catalog import GAMES
from app.graphics import picture
from app.locales import LANGUAGES, detect, msg
from app.play import layouts, ui


def admin(uid):
    return uid > 0 and str(uid) in {s.strip() for s in os.getenv("BOT_ADMIN_IDS", "").split(",")}


def _username(user):
    value = getattr(user, "username", None)
    return value if value and re.fullmatch(r"[a-zA-Z0-9_]{1,32}", value) else None


_VISIT = """
        ON CONFLICT(uid) DO UPDATE SET last_seen=now(), name=excluded.name,
            telegram_lang=excluded.telegram_lang,username=excluded.username
        WHERE bot_users.last_seen<now()-interval '1 minute'
           OR bot_users.username IS DISTINCT FROM excluded.username
           OR bot_users.name<>excluded.name OR bot_users.telegram_lang<>excluded.telegram_lang
        """


async def visit_many(conn, users, names):
    """Refresh each distinct visitor once, then read preferences under the same locks."""
    ids = [u.id for u in users]
    await conn.execute(
        """INSERT INTO bot_users(uid,name,telegram_lang,username)
           SELECT * FROM unnest($1::bigint[],$2::text[],$3::text[],$4::text[]) ORDER BY 1"""
        + _VISIT,
        ids,
        names,
        [detect(u.language_code) for u in users],
        [_username(u) for u in users],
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
        "INSERT INTO bot_users(uid,name,telegram_lang,username) VALUES ($1,$2,$3,$4)"
        + _VISIT
        + " RETURNING coalesce(preference,telegram_lang) AS lang, blocked",
        user.id,
        name,
        lang,
        _username(user),
    )
    if not row:
        row = await conn.fetchrow(
            "SELECT coalesce(preference,telegram_lang) AS lang, blocked FROM bot_users WHERE uid=$1",
            user.id,
        )
    return row["lang"], row["blocked"] and not admin(user.id)


def settings(p):
    current, name = layout_name(p), msg("admin.settings")
    on = p["news"]
    text = msg(
        "nav.settings_body",
        language=LANGUAGES[p["lang"]],
        layout=current,
        uid=p["uid"],
        news=("✅ " if on else "⚪ ") + msg("admin.on" if on else "admin.off"),
    )
    rows = [
        [ui.menu_link("layout", msg("mini.settings.open", current))],
        [
            ui.menu_link("language", msg("nav.language", p["lang"].capitalize())),
            ui.menu_link("alerts", msg("nav.alerts")),
        ],
        [ui.toggle(msg("nav.news"), on, "p:news.off" if on else "p:news.on")],
    ]
    if admin(p["uid"]):
        rows.append([ui.btn(msg("admin.open"), "a:home")])
    rows.append([ui.back()])
    return ui.Screen(
        picture.cover(name, msg("admin.language") + "  /  " + msg("admin.updates")),
        text,
        ui.markup(rows),
        rich=ui.rich_body(text, spacious=True),
    )


def language_menu(p):
    def choice(k, label):
        chosen = (p.get("preference") or "auto") == k
        return ui.menu_link("lang." + k, ("✓ " if chosen else "") + label, "success" if chosen else None)

    rows = [
        [choice("auto", msg("admin.auto"))],
        [choice(k, v) for k, v in LANGUAGES.items()],
        [ui.back()],
    ]
    current = LANGUAGES[p["lang"]]
    text = msg("nav.language_hint", current=current)
    return ui.Screen(
        picture.cover(msg("admin.language"), current),
        text,
        ui.markup(rows),
        rich=ui.rich_body(text, spacious=True),
    )


def layout_name(p):
    return layouts.label(layouts.base(p))


def _choices(prefix, selected, modes=layouts.CHOICES):
    return [
        ui.menu_link(
            prefix + mode,
            ("✓ " if mode == selected else "") + layouts.label(mode),
            "success" if mode == selected else None,
        )
        for mode in modes
    ]


def layout(p):
    current = layout_name(p)
    text = msg("mini.settings.description", title=msg("mini.settings.title"), selected=current)
    rows = [
        [ui.pick("views", msg("mini.settings.choose", len(GAMES)), style="primary")],
    ]
    if count := len(layouts.overrides(p)):
        rows.append([ui.pick("custom", msg("mini.settings.custom", count))])
    rows.extend([_choices("layout.", layouts.base(p)), [ui.back()]])
    return ui.Screen(
        picture.layout_cover(),
        text,
        ui.markup(rows),
        cache_key="layout",
        rich=ui.rich_body(text, spacious=True),
    )


def game_layout(p, defaults):
    section, key, *rest = p["page"].split(".")
    game = GAMES[key]
    title = loc.title(game)
    auto = layouts.suggested(key, defaults)
    actual = layouts.resolve(p, key, defaults)
    rows = []
    if section == "look":
        body = [
            f"{game.icon} <b>{title}</b>",
            msg("mini.settings.choice", layouts.label(actual))
            + "\n"
            + msg("mini.settings.recommended", layouts.label(auto)),
            msg("mini.settings.how_board" if key == "chess" else "mini.settings.how"),
        ]
        rows.append([ui.menu_link("demo." + key, msg("mini.settings.try"), "primary")])
        rows.append(_choices(f"view.{key}.", layouts.selection(p, key)))
        if key in layouts.overrides(p) and layouts.base(p) != "auto":
            rows.append(
                [ui.menu_link(f"view.{key}.inherit", msg("mini.settings.inherit", layout_name(p)))]
            )
        if admin(p["uid"]):
            rows.append([ui.menu_link("recommend." + key, msg("mini.settings.admin"))])
    else:
        body = [msg("mini.settings.admin_title", title), msg("mini.settings.admin_help")]
        if section == "recommend":
            body.append(msg("mini.settings.choice", layouts.label(auto)))
            rows.append(_choices(f"confirmview.{key}.", auto, layouts.MODES))
        else:
            target = rest[0]
            body.extend(
                [f"<b>{layouts.label(auto)} → {layouts.label(target)}</b>", msg("mini.settings.confirm")]
            )
            rows.append(
                [ui.menu_link(f"publishview.{key}.{target}", msg("mini.settings.publish"), "danger")]
            )
    rows.append([ui.back()])
    text = "\n\n".join(body)
    return ui.Screen(
        picture.cover(title, msg("mini.settings.title"), game.icon, game.category, game_key=key),
        text,
        ui.markup(rows),
        cache_key="look." + key,
        rich=ui.rich_body(text, spacious=True),
    )
