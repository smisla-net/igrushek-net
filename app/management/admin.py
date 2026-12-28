"""Owner-only Telegram dashboard. Never route operator text through game search."""

import re

from app import db
from app.delivery import latency
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import LANGUAGES
from app.management import audience, broadcast
from app.model import Invalid
from app.play import ui

SEGMENTS = {"all": "Все подписчики", **LANGUAGES}


def button(title, action, style=None):
    return ui.btn(title, "a:" + action, style)


async def show(conn, uid, page):
    await conn.execute(
        "UPDATE profiles SET page=$2,card_notice=NULL,updated=now() WHERE uid=$1", uid, "admin." + page
    )
    await db.enqueue(conn, f"p:{uid}")


async def input_text(conn, uid, current, text):
    if not audience.admin(uid):
        raise Invalid("Доступ закрыт.")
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
        raise Invalid("Доступ закрыт.")
    current = await conn.fetchval(
        "SELECT page FROM profiles WHERE uid=$1 AND screen=$2 FOR UPDATE", uid, cb.message.message_id
    )
    if not current or (action != "home" and not current.startswith("admin.")):
        raise Invalid("Открой /admin ещё раз.")
    if (
        action in {"home", "new", "find", "reports", "latency", "hour"}
        or action.startswith("write.")
        and action[6:] in SEGMENTS
    ):
        page = action
    elif match := re.fullmatch(r"send\.([\w-]{12})\.(0|60|1440)", action):
        if current != "admin.preview." + match[1]:
            raise Invalid("Проверь новый текст перед отправкой.")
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
            raise Invalid("Повтори поиск по ID.")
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
        raise Invalid("Открой /admin ещё раз.")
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
        f"{i}. {ui.GAMES[r['game']].title if r['game'] in ui.GAMES else 'Архив'}  ·  {r['n']}"
        for i, r in enumerate(recent, 1)
    ]
    return (
        f"📊 <b>Игрушек.нет</b>\n\nИгроков  <b>{counts['total']}</b>\n"
        f"Активны за сутки  {counts['day']}  ·  за неделю  {counts['week']}\n"
        f"Доступны в личке  {counts['reachable']}  ·  подписаны  {counts['subscribed']}\n"
        f"Заблокированы  {counts['blocked']}\n"
        f"🌐 RU {counts['ru']}  ·  EN {counts['en']}  ·  中文 {counts['zh']}\n\n🎮 Открыто партий  {active}\n"
        f"Завершено на счёт за 7 дней  <b>{recent[0]['total'] if recent else 0}</b>\n\n"
        + (
            "🏆 <b>Чаще всего играли</b>\n" + "\n".join(lines)
            if lines
            else "Пока нет результатов за неделю."
        )
    )


async def screen(pool, p):
    uid = p["uid"]
    if not audience.admin(uid):
        raise Invalid("Доступ закрыт.")
    _, part, *args = p["page"].split(".")
    back = [button("‹ Управление", "home"), ui.menu_link("home", "⌂ Меню")]
    name = "Управление"
    sub = "Игрушек.нет"
    if part in ("latency", "hour"):
        name = "Задержки"
        minutes = 15 if part == "latency" else 60
        sub = f"Последние {minutes} мин"
        text = await latency.report(pool, minutes)
        rows = [
            [button("15 мин", "latency"), button("1 час", "hour"), button("↻ Обновить", part)],
            back,
        ]
    elif part == "new":
        name = "Рассылка"
        text = "📣 <b>Кому отправить?</b>\n\nТолько подписчикам. Язык определяется по настройкам игрока."
        rows = [[button(label, "write." + key)] for key, label in SEGMENTS.items()] + [back]
    elif part == "write":
        name = "Новый текст"
        sub = SEGMENTS[args[0]]
        text = f"✍️ <b>{sub}</b>\n\nПришли текст одним сообщением, до 650 символов. Затем проверь предпросмотр.\n\nБез разметки и предпросмотра ссылок."
        if len(args) > 1:
            text += "\n\n⚠️ Слишком длинно. Сократи и отправь ещё раз."
        rows = [[button("Изменить аудиторию", "new")], back]
    elif part == "preview":
        name = "Предпросмотр"
        draft = await pool.fetchrow(
            """SELECT *, (SELECT count(*) FROM campaign_queue WHERE campaign=c.id) AS recipients
             FROM campaigns c WHERE author=$1 AND id=$2 AND status='draft'""",
            uid,
            args[0],
        )
        rows = []
        text = "Черновик устарел. Создай новый."
        if draft:
            count = draft["recipients"]
            sub = SEGMENTS[draft["audience"]]
            text = (
                f"📣 <b>{sub} · {count}</b>\n\n{user_html(draft['body'])}\n\n"
                "<i>Под сообщением появится кнопка отписки. Черновик действует час.</i>"
            )
            if count:
                action = f"send.{args[0]}."
                rows.extend(
                    [
                        [button(f"Отправить сейчас · {count}", action + "0", "success")],
                        [button("Через час", action + "60"), button("Через сутки", action + "1440")],
                    ]
                )
            else:
                text += "\n\nНет подписчиков. Отправка отключена."
            rows.append(
                [
                    button("Переписать", "write." + draft["audience"]),
                    button("Отменить", "stop." + args[0]),
                ]
            )
        rows.append(back)
    elif part == "reports":
        name = "Рассылки"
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
        text = "📬 <b>Рассылки · UTC</b>"
        for i, r in enumerate(reports, 1):
            status = {"done": "Завершена", "queued": "В очереди", "cancelled": "Остановлена"}[r["status"]]
            text += f"\n\n<b>{i}. {status} · {r['send_at']:%d.%m %H:%M}</b>\n{user_html(r['excerpt'])}\n✅ {r['sent']}/{r['total']}  ·  Ошибок {r['failed']}  ·  Пропусков {r['skipped']}  ·  ? {r['uncertain']}"
            if r["status"] == "queued":
                rows.append([button(f"Остановить №{i}", "stop." + r["id"], "danger")])
        text += "\n\n<i>? Статус доставки неизвестен.</i>" if reports else "\n\nОтправок пока нет."
        rows.extend([[button("↻ Обновить", "reports"), button("Новая", "new")], back])
    elif part == "find":
        name = "Игрок"
        text = "🔎 <b>Найти игрока</b>\n\nОтправь Telegram ID цифрами. Он указан в настройках игрока."
        if args:
            text += "\n\nИгрок не найден. Проверь ID."
        rows = [back]
    elif part in ("person", "check"):
        name = "Игрок"
        subject = int(args[-1])
        info = await pool.fetchrow(
            """SELECT u.*,coalesce(preference,telegram_lang) AS lang,p.news,
            (SELECT coalesce(sum(played),0) FROM scores WHERE uid=u.uid) AS played
            FROM bot_users u LEFT JOIN profiles p USING(uid) WHERE u.uid=$1""",
            subject,
        )
        text = (
            f"👤 <b>{user_html(info['name'])}</b> · <code>{subject}</code>\n\n"
            f"{LANGUAGES[info['lang']]}  ·  Партий {info['played']}\n"
            f"Активность  {info['last_seen']:%d.%m.%Y %H:%M} UTC\nНовости  {'вкл' if info['news'] else 'выкл'}"
            f"\nДоступ  {'закрыт' if info['blocked'] else 'открыт'}"
        )
        rows = []
        if not audience.admin(subject):
            block = not info["blocked"]
            label = "Заблокировать" if block else "Снять блокировку"
            op = "check" if part == "person" else "apply"
            if part == "check":
                text += "\n\nПодтверди действие для этого ID."
                label = "Подтвердить · " + label
            rows.append([button(label, f"{op}.{int(block)}.{subject}", "danger" if block else "success")])
        rows.extend([[button("Другой игрок", "find")], back])
    else:
        text = await overview(pool)
        rows = [
            [button("⏱ Задержки", "latency")],
            [button("📣 Рассылка", "new", "primary"), button("📬 Отчёты", "reports")],
            [button("🔎 Игрок по ID", "find"), button("↻ Обновить", "home")],
            [ui.menu_link("home", "⌂ Меню")],
        ]
    return ui.Screen(picture.cover(name, sub), text, ui.markup(rows))
