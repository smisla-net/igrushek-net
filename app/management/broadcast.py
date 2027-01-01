"""Opt-in announcements. Snapshot recipients at preview, verify consent again at send time."""

import asyncio
import logging

from aiogram.exceptions import (
    TelegramAPIError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.types import LinkPreviewOptions

from app import db
from app.delivery.mirrors import recipient
from app.locales import msg, using
from app.management import audience
from app.model import Invalid
from app.play import ui

log = logging.getLogger("news")
# Only a complete preview with its own random ID can be confirmed. Editing replaces the draft.
ELIGIBLE = """p.news AND p.can_message AND NOT u.blocked AND
           ($1='all' OR coalesce(u.preference,u.telegram_lang)=$1)"""


async def preview(conn, uid, lang, body):
    if not audience.admin(uid) or not body.strip() or len(body) > 650:
        raise Invalid(msg("admin.text_required"))
    code = db.code()
    await conn.execute("DELETE FROM campaigns WHERE author=$1 AND status='draft'", uid)
    await conn.execute(
        "INSERT INTO campaigns(id,author,audience,body) VALUES($1,$2,$3,$4)", code, uid, lang, body
    )
    await conn.execute(
        f"""INSERT INTO campaign_queue(campaign,uid)
        SELECT $2,u.uid FROM bot_users u JOIN profiles p USING(uid) WHERE {ELIGIBLE}""",
        lang,
        code,
    )
    return code


async def confirm(conn, uid, code, delay):
    if not audience.admin(uid) or delay not in (0, 60, 1440):
        raise Invalid(msg("admin.access_denied"))
    updated = await conn.fetchval(
        """UPDATE campaigns c SET status='queued',
        send_at=now()+make_interval(mins=>$3)
        WHERE id=$1 AND author=$2 AND status='draft'
        AND created>now()-interval '1 hour'
        AND EXISTS(SELECT 1 FROM campaign_queue WHERE campaign=c.id) RETURNING id""",
        code,
        uid,
        delay,
    )
    if not updated:
        raise Invalid(msg("admin.cannot_send"))


async def cancel(conn, uid, code):
    if not audience.admin(uid):
        raise Invalid(msg("admin.access_denied"))
    await conn.execute(
        """UPDATE campaigns SET status='cancelled',finished=now()
        WHERE id=$1 AND author=$2 AND status IN ('draft','queued')""",
        code,
        uid,
    )
    await conn.execute(
        """UPDATE campaign_queue q SET status='skipped' FROM campaigns c
        WHERE q.campaign=c.id AND c.author=$2 AND c.id=$1 AND c.status='cancelled' AND q.status='ready'""",
        code,
        uid,
    )


async def settle(conn):
    # Telegram cannot deduplicate sendMessage after a crash. Never auto-resend uncertain deliveries.
    await conn.execute("""UPDATE campaign_queue SET status='unknown' WHERE status='sending'
        AND due<now()-interval '2 minutes'""")
    await conn.execute("""UPDATE campaigns c SET status='done',finished=now() WHERE status='queued'
        AND NOT EXISTS(SELECT FROM campaign_queue WHERE campaign=c.id AND status IN ('ready','sending'))""")


async def deliver(pool, bot):
    row = await pool.fetchrow("""WITH job AS (
        SELECT q.campaign,q.uid,c.author,c.audience,c.body
        FROM campaigns c JOIN campaign_queue q ON q.campaign=c.id
        WHERE c.status='queued' AND c.send_at<=now() AND q.due<=now() AND q.status='ready'
        ORDER BY q.due,q.campaign LIMIT 1 FOR UPDATE OF q SKIP LOCKED)
        UPDATE campaign_queue q SET status='sending',due=now(),attempts=attempts+1
        FROM job WHERE (q.campaign,q.uid)=(job.campaign,job.uid)
        RETURNING job.*,q.attempts""")
    if not row:
        return None
    uid = row["uid"]
    code = row["campaign"]
    address = await pool.fetchrow(
        f"""SELECT bot_id, coalesce(u.preference,u.telegram_lang) AS lang
        FROM bot_users u JOIN profiles p USING(uid)
        WHERE {ELIGIBLE} AND u.uid=$2 AND EXISTS(
        SELECT 1 FROM campaigns WHERE id=$3 AND status='queued')""",
        row["audience"],
        uid,
        code,
    )
    status = "skipped"
    delay = 0
    bot = recipient(bot, address["bot_id"]) if address else None
    lang = address["lang"] if bot else None
    if lang and audience.admin(row["author"]):
        with using(lang):
            keyboard = ui.markup([[ui.btn(msg("admin.unsubscribe"), "news:stop")]])
        try:
            await bot.send_message(
                uid,
                row["body"],
                reply_markup=keyboard,
                parse_mode=None,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                request_timeout=10,
            )
            status = "sent"
        except TelegramRetryAfter as exc:
            delay = exc.retry_after + 1
            status = "ready" if row["attempts"] < 5 else "failed"
        except TelegramForbiddenError:
            await pool.execute(
                "UPDATE profiles SET can_message=false,news=false,turn_alerts=false,weekly=false,challenges=false,card_notice=NULL WHERE uid=$1 AND bot_id=$2",
                uid,
                address["bot_id"],
            )
            status = "failed"
        except TelegramNetworkError, TimeoutError:
            status = "unknown"
        except TelegramAPIError:
            status = "failed"
    await pool.execute(
        """UPDATE campaign_queue SET status=$3,due=now()+make_interval(secs=>$4)
        WHERE campaign=$1 AND uid=$2 AND status='sending'""",
        code,
        uid,
        status,
        delay,
    )
    return delay


async def worker(pool, bot):
    while True:
        try:
            delay = await deliver(pool, bot)
            if delay is None:
                await settle(pool)
                await asyncio.sleep(4)
            else:
                await asyncio.sleep(max(0.5, delay))
        except Exception as exc:  # noqa: BLE001 - isolate the optional notification worker
            log.warning("announcement worker %s", type(exc).__name__)
            await asyncio.sleep(5)
