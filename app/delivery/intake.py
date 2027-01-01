"""Coalesce independent inline moves, while the HTTP requests wait for commit."""

import asyncio
import logging

from app import db
from app.locales import using
from app.management import audience
from app.model import Invalid
from app.play import service

log = logging.getLogger("bot")
MAX_BATCH = 32


class Separate(Exception):
    """The normal per-event transaction must handle this group."""


class MoveIntake:
    def __init__(self, pool):
        self.pool = pool
        self.collecting = []
        self.committed = 0

    async def submit(self, update):
        """Called under Runtime's per-user lock. None requests individual processing."""
        match = service.GAME_BUTTON.fullmatch(update.callback_query.data or "")
        if not match or match[3].startswith(("!", "?", "~", "text:")):
            return None
        group = self.collecting
        leader = not group
        future = asyncio.get_running_loop().create_future()
        group.append((update, match, future))
        if len(group) == MAX_BATCH:
            self.collecting = []
        if leader:
            results = {}
            try:
                # Allow concurrent requests to share one checkout and SQL pipeline.
                await asyncio.sleep(0.012)
                if self.collecting is group:
                    self.collecting = []
                if len(group) > 1:
                    results = await self._apply(group)
                    self.committed += len(group)
            except Separate, Invalid:
                pass
            except Exception as exc:  # noqa: BLE001 - isolate failed operations in individual transactions
                # Roll back all changes. Isolate bad inputs on the normal path.
                # A lost COMMIT response is safe because receipts are idempotent.
                log.warning("intake fallback %s", type(exc).__name__)
            finally:
                if self.collecting is group:
                    self.collecting = []
                for event, _, reply in group:
                    if not reply.done():
                        reply.set_result(results.get(event.update_id))
        return await future

    async def _apply(self, group):
        mids = [m[1] for _, m, _ in group]
        ids = [u.update_id for u, _, _ in group]
        users = [u.callback_query.from_user for u, _, _ in group]
        if len(set(mids)) != len(group) or len(set(ids)) != len(group):
            raise Separate
        async with self.pool.acquire() as conn, conn.transaction():
            visitors = await audience.visit_many(conn, users, [service.player_name(u) for u in users])
            rows = await conn.fetch(
                """WITH accepted AS (
                    INSERT INTO receipts(id,bot_id) SELECT unnest($1::bigint[]), $3::bigint ORDER BY 1
                    ON CONFLICT DO NOTHING RETURNING id
                )
                SELECT m.* FROM matches m
                JOIN unnest($1::bigint[], $2::text[]) AS req(event,mid) ON req.mid=m.id
                JOIN accepted a ON a.id=req.event
                WHERE m.updated>=now()-interval '72 hours' AND m.inline_id IS NOT NULL AND m.bot_id=$3
                ORDER BY m.id FOR UPDATE OF m""",
                ids,
                mids,
                db.source_bot.get(),
            )
            # Never put two parties sharing a player in the same transaction.
            # Fall back with all receipts rolled back.
            if len(rows) != len(group):
                raise Separate
            matches = {row["id"]: dict(row) for row in rows}
            players = {uid for row in rows for uid in row["users"]}
            if len(players) != 2 * len(rows) or 0 in players:
                raise Separate
            pending, answers = [], {}
            for u, match, _ in group:
                cb = u.callback_query
                lang, blocked = visitors[cb.from_user.id]
                board = matches[match[1]]
                if blocked or "_contest" in board["state"] or "result" in board["state"]:
                    raise Separate
                with using(lang):
                    outcome = await service.game_button(conn, cb, match, board, pending=pending)
                answers[u.update_id] = lang, False, outcome
            await db.flush_turns(conn, pending)
        return answers
