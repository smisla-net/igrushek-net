"""Durable idempotent actions and coalescing PostgreSQL outbox."""

import json
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe

import asyncpg


def code():
    return token_urlsafe(9)


async def connect(db):
    await db.set_type_codec(
        "jsonb", schema="pg_catalog", encoder=json.dumps, decoder=json.loads, format="text"
    )


async def pool(dsn):
    return await asyncpg.create_pool(dsn, min_size=3, max_size=16, init=connect, command_timeout=10)


async def setup(conn):
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(7789526301)")
        await conn.execute(Path(__file__).with_name("schema.sql").read_text())


async def enqueue(conn, target):
    await conn.execute(
        """INSERT INTO delivery(target) VALUES($1)
        ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,tries=0,
        due=least(delivery.due,now())""",
        target,
    )


async def claim(conn):
    return await conn.fetchrow("""UPDATE delivery SET leased_until=now()+interval '65 seconds'
        WHERE target=(SELECT target FROM delivery WHERE due<=now() AND leased_until<now()
            ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING target,seq,tries,leased_until""")


async def finish(conn, item, retry=None):
    target, seq = item["target"], item["seq"]
    if retry is None:
        await conn.execute(
            "DELETE FROM delivery WHERE target=$1 AND seq=$2 AND leased_until=$3",
            target,
            seq,
            item["leased_until"],
        )
        await conn.execute(
            "UPDATE delivery SET leased_until='-infinity' WHERE target=$1 AND seq<>$2 AND leased_until=$3",
            target,
            seq,
            item["leased_until"],
        )
    else:
        await conn.execute(
            """UPDATE delivery SET leased_until='-infinity',
           tries=CASE WHEN seq=$2 THEN tries+1 ELSE 0 END,
           due=now()+$3::interval WHERE target=$1 AND leased_until=$4""",
            target,
            seq,
            timedelta(seconds=retry),
            item["leased_until"],
        )


async def cleanup(conn):
    await conn.execute("DELETE FROM receipts WHERE ts<now()-interval '48 hours'")
    await conn.execute("DELETE FROM offers WHERE created<now()-interval '72 hours'")
    await conn.execute("DELETE FROM matches WHERE updated<now()-interval '72 hours'")


async def game_by_id(conn, mid, lock=False):
    row = await conn.fetchrow(
        "SELECT * FROM matches WHERE id=$1 AND updated>=now()-interval '72 hours'"
        + (" FOR UPDATE" if lock else ""),
        mid,
    )
    return dict(row) if row else None


async def notify(conn, match):
    if match["inline_id"]:
        await enqueue(conn, "m:" + match["id"])
    else:
        await enqueue(conn, "p:" + str(match["users"][0]))


async def _record_finish(conn, mid, version):
    """Only a newly inserted result can credit scores. Always lock both players in uid order."""
    await conn.execute(
        """
        WITH recorded AS (
            INSERT INTO match_history
            SELECT * FROM completed_matches WHERE match_id=$1 AND version=$2
            ON CONFLICT (match_id,version) DO NOTHING
            RETURNING match_id,game,result,played_at
        ), participants AS (
            SELECT p.uid,p.name,r.game,r.played_at,r.result IN (p.seat-1,3) AS won,
                   r.result=2 AS drawn
            FROM recorded r JOIN matches m ON m.id=r.match_id
            CROSS JOIN LATERAL unnest(m.users,m.names) WITH ORDINALITY AS p(uid,name,seat)
        ), renamed AS (
            INSERT INTO player_names(uid,name,updated)
            SELECT uid,name,played_at FROM participants ORDER BY uid
            ON CONFLICT(uid) DO UPDATE SET name=excluded.name,updated=excluded.updated
            WHERE player_names.updated<=excluded.updated
        )
        INSERT INTO scores(uid,game,played,wins,draws)
        SELECT uid,game,1,won::int,drawn::int FROM participants ORDER BY uid
        ON CONFLICT(uid,game) DO UPDATE SET played=scores.played+1,
            wins=scores.wins+excluded.wins,draws=scores.draws+excluded.draws
        """,
        mid,
        version,
    )


async def persist(conn, match, score=False):
    """Called inside the event transaction. Retries cannot overwrite a newer revision."""
    version = await conn.fetchval(
        """UPDATE matches SET state=$2,version=version+1,users=$3,names=$4,
                  replay=$5,updated=now(),room=$6,game=$7
           WHERE id=$1 AND version=$8 AND (NOT $9::boolean OR NOT (state ? 'result'))
           RETURNING version""",
        match["id"],
        match["state"],
        match["users"],
        match["names"],
        match.get("replay"),
        match.get("room"),
        match["game"],
        match["version"],
        score,
    )
    if version is None:
        return
    if score and match["inline_id"] and 0 not in match["users"] and not match["state"].get("_practice"):
        await _record_finish(conn, match["id"], version)
    await notify(conn, match)
