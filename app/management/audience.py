"""Minimal activity and preferences. Inline play never subscribes a user to DMs."""

import os

from app.graphics import picture
from app.locales import LANGUAGES, detect, tr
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
    name = tr("Настройки", "Settings", "设置")
    head = tr("Язык", "Language", "语言")
    auto = tr("Как в Telegram", "Use Telegram language", "跟随 Telegram")
    news = tr("Новости об играх", "Game updates", "游戏资讯")
    yes = tr("вкл", "on", "开")
    no = tr("выкл", "off", "关")
    on = p["news"]
    text = (
        f"⚙️ <b>{name}</b>\n\n🌐 {head}  ·  {LANGUAGES[p['lang']]}\n"
        + tr(
            "Общее поле на языке приглашения. Подсказки и личные карточки на твоём. Поиск обновится в течение 10 минут.",
            "The invitation sets the board language. Private cards and hints use yours. Search updates within 10 minutes.",
            "公共棋盘使用邀请时的语言。个人卡片和提示使用你的语言。搜索结果会在 10 分钟内更新。",
        )
        + f"\n\n🔔 {news}  ·  <b>{yes if on else no}</b>\n"
        + tr(
            "Подписку можно отменить в любой момент. Личные карточки настраиваются отдельно.",
            "Unsubscribe at any time. Private game cards have their own switch.",
            "可随时退订。个人游戏卡片可以单独设置。",
        )
        + "\n\n<i>"
        + tr(
            "Храним Telegram ID, имя, язык, время активности, настройки, партии и результаты.",
            "We store your Telegram ID, display name, language, activity times, preferences, games and results.",
            "我们保存你的 Telegram ID、昵称、语言、活跃时间、设置、对局和成绩。",
        )
        + f"</i>\nID  <code>{p['uid']}</code>"
    )

    def choice(k, label):
        chosen = (selected or "auto") == k
        return ui.menu_link("lang." + k, ("✓ " if chosen else "") + label, "success" if chosen else None)

    rows = [
        [choice(k, v) for k, v in LANGUAGES.items()],
        [choice("auto", auto)],
        [ui.menu_link("alerts", tr("⏰ Уведомления", "⏰ Notifications", "⏰ 通知"))],
        [
            ui.menu_link(
                "news.off" if on else "news.on",
                tr("🔕 Отписаться от новостей", "🔕 Unsubscribe", "🔕 退订资讯")
                if on
                else tr("🔔 Подписаться на новости", "🔔 Subscribe to news", "🔔 订阅资讯"),
            )
        ],
        [
            ui.menu_link("cards", tr("🔒 Мои партии", "🔒 My games", "🔒 我的对局")),
            ui.menu_link("home", tr("⌂ Меню", "⌂ Home", "⌂ 主页")),
        ],
    ]
    return ui.Screen(picture.cover(name, head + "  /  " + news), text, ui.markup(rows))
