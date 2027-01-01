"""Durable idempotent actions and coalescing PostgreSQL outbox."""

import json
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe

import asyncpg

# Zero is reserved for the original BOT_TOKEN, including pre-mirror games.
# Set for one Telegram update only, never on a pooled connection.
source_bot = ContextVar("source_bot", default=0)


def code():
    return token_urlsafe(9)


async def connect(db):
    await db.set_type_codec(
        "jsonb", schema="pg_catalog", encoder=json.dumps, decoder=json.loads, format="text"
    )


async def pool(dsn):
    return await asyncpg.create_pool(dsn, min_size=8, max_size=16, init=connect, command_timeout=10)


async def setup(conn):
    async with conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(7789526301)")
        await conn.execute(Path(__file__).with_name("schema.sql").read_text())


_SHARED_CONFLICT = """
    ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,auto_card=false,tries=0,
    frame=CASE WHEN delivery.frame='full' THEN 'full' ELSE excluded.frame END,
    due=least(delivery.due,now())"""
_CARD_CONFLICT = """
    ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,tries=0,
    auto_card=delivery.auto_card AND excluded.auto_card,
    due=CASE WHEN delivery.auto_card AND excluded.auto_card AND delivery.tries=0
             THEN delivery.due ELSE least(delivery.due,now()) END"""


async def enqueue(conn, target):
    await conn.execute(
        "INSERT INTO delivery(target) VALUES($1)" + _SHARED_CONFLICT,
        target,
    )


# Invalidated turns, failed deliveries and uncertain edits follow the regular
# retry path. Both readers use the very same row lock and lease.
_LIVE = "frame='turn' AND tries=0 AND repair_at IS NULL AND target LIKE 'm:%'"


async def claim_turns(conn, limit):
    return await conn.fetch(
        f"""WITH batch AS (
                SELECT target,seq FROM delivery WHERE {_LIVE}
                  AND due<=now() AND leased_until<now()
                ORDER BY due,target LIMIT $1 FOR UPDATE SKIP LOCKED
            ), jobs AS (
                UPDATE delivery d SET leased_until=now()+interval '65 seconds'
                FROM batch b WHERE d.target=b.target AND d.seq=b.seq
                RETURNING d.target,d.seq,d.tries,d.frame,d.leased_until,
                    EXTRACT(epoch FROM (now()-d.due))::float AS queued_s
            )
            SELECT j.*,m.* FROM jobs j
            LEFT JOIN matches m ON m.id=substr(j.target,3) AND m.updated>=now()-interval '72 hours'
            ORDER BY j.queued_s DESC""",
        limit,
    )


_BOARD = "frame='photo' AND target LIKE 'm:%'"
_HAND = "auto_card AND target LIKE 'p:%'"
_FRESH = "tries=0 AND repair_at IS NULL"


async def claim_media(conn, limit, *, cards):
    # Fetch the same snapshot as the lease, avoiding two pool checkouts
    # per recipient. Only open, protected hands are eligible for prefetch.
    kind = _HAND if cards else _BOARD
    snapshots = (
        """SELECT j.*,EXTRACT(epoch FROM (now()-m.updated))::float AS move_age_s,
               to_jsonb(p) AS profile,u.preference,u.blocked,
               coalesce(u.preference,u.telegram_lang,'ru') AS lang,to_jsonb(m) AS position
           FROM jobs j
           LEFT JOIN profiles p ON p.uid=substr(j.target,3)::bigint
             AND p.page LIKE 'hand.%' AND p.screen_protected AND p.card_notice IS NULL
           LEFT JOIN bot_users u ON u.uid=p.uid
           LEFT JOIN matches m ON m.id=substr(p.page,6) AND p.uid=ANY(m.users)
             AND m.updated>=now()-interval '72 hours'"""
        if cards
        else """SELECT j.*,to_jsonb(m) AS position FROM jobs j
           LEFT JOIN matches m ON m.id=substr(j.target,3)
             AND m.updated>=now()-interval '72 hours'"""
    )
    return await conn.fetch(
        f"""WITH batch AS (
            SELECT target,seq FROM delivery WHERE {kind} AND {_FRESH}
                AND due<=now() AND leased_until<now()
            ORDER BY due,target LIMIT $1 FOR UPDATE SKIP LOCKED
        ), jobs AS (
            UPDATE delivery d SET leased_until=now()+interval '65 seconds'
            FROM batch b WHERE d.target=b.target AND d.seq=b.seq
            RETURNING d.target,d.seq,d.tries,d.leased_until,d.auto_card,d.frame,
                EXTRACT(epoch FROM (now()-d.due))::float AS queued_s
        ) {snapshots} ORDER BY j.queued_s DESC""",
        limit,
    )


async def claim(conn, *, inline_only=False, background=False, urgent_only=False, separate_media=False):
    return await conn.fetchrow(
        f"""UPDATE delivery SET leased_until=now()+interval '65 seconds'
        WHERE target=(SELECT target FROM delivery WHERE due<=now() AND leased_until<now()
            AND (NOT $1::boolean OR target LIKE 'm:%')
            AND (NOT $2::boolean OR NOT ({_LIVE}))
            AND (NOT $3::boolean OR (NOT auto_card AND frame <> 'photo'))
            AND (NOT $4::boolean OR NOT ((({_HAND}) OR ({_BOARD})) AND {_FRESH}))
            ORDER BY due - CASE WHEN frame='photo' THEN interval '2 seconds'
                WHEN target LIKE 'm:%' THEN interval '12 seconds'
                WHEN NOT auto_card THEN interval '10 seconds' ELSE interval '0 seconds' END
            LIMIT 1 FOR UPDATE SKIP LOCKED)
        RETURNING target,seq,tries,leased_until,auto_card,frame,repair_at,repair_at>now() AS pending_repair,
            EXTRACT(epoch FROM (now() - due))::float AS queued_s""",
        inline_only,
        background,
        urgent_only,
        separate_media,
    )


async def defer_photo(conn, item, seconds):
    # Never demote a newer move which arrived while the caption was in flight.
    # Immediate handoffs keep the original due time for queue age and timing.
    return await conn.fetchval(
        """UPDATE delivery SET leased_until='-infinity',
           frame=CASE WHEN seq=$2 THEN 'photo' ELSE frame END,
           due=CASE WHEN seq=$2 AND $3::interval > interval '0' THEN now()+$3 ELSE due END
           WHERE target=$1 AND leased_until=$4 RETURNING seq=$2""",
        item["target"],
        item["seq"],
        timedelta(seconds=seconds),
        item["leased_until"],
    )


async def defer_photos(conn, items, seconds):
    """Settle completed keyboard edits with one round trip, guarded by lease and revision."""
    # Take board locks in the same order as flush_turns. Completion order
    # across independent HTTP calls can otherwise invert those locks.
    rows = await conn.fetch(
        """WITH locked AS MATERIALIZED (
               SELECT b.* FROM delivery d
               JOIN unnest($1::text[], $2::bigint[], $3::timestamptz[]) b(target,seq,lease)
                 ON d.target=b.target AND d.leased_until=b.lease
               ORDER BY d.target FOR UPDATE OF d
           )
           UPDATE delivery d SET leased_until='-infinity',
           frame=CASE WHEN d.seq=b.seq THEN 'photo' ELSE d.frame END,
           due=CASE WHEN d.seq=b.seq AND $4::interval > interval '0' THEN now()+$4 ELSE d.due END
           FROM locked b
           WHERE d.target=b.target AND d.leased_until=b.lease RETURNING d.target,d.seq=b.seq AS ok""",
        [i["target"] for i in items],
        [i["seq"] for i in items],
        [i["leased_until"] for i in items],
        timedelta(seconds=seconds),
    )
    return {row["target"] for row in rows if row["ok"]}


async def frame_match(conn, item):
    # Fetch the state and check the lease in one snapshot. A newer revision
    # needs its own controls, even if an older photo was already claimed.
    row = await conn.fetchrow(
        """SELECT m.* FROM matches m JOIN delivery d ON d.target='m:'||m.id
           WHERE m.id=$1 AND d.seq=$2 AND d.leased_until=$3
           AND m.updated>=now()-interval '72 hours'""",
        item["target"][2:],
        item["seq"],
        item["leased_until"],
    )
    return dict(row) if row else None


async def current_hands(conn, checks):
    """Recheck each recipient after drawing, in one snapshot per small batch."""
    rows = await conn.fetch(
        """SELECT c.idx FROM unnest($1::bigint[], $2::text[], $3::int[])
                WITH ORDINALITY AS c(uid,mid,version,idx)
           JOIN profiles p ON p.uid=c.uid AND p.page='hand.'||c.mid
           JOIN matches m ON m.id=c.mid AND m.version=c.version
           WHERE p.can_message AND p.card_notice IS NULL AND p.uid=ANY(m.users)
             AND m.updated>=now()-interval '72 hours'""",
        *zip(*checks, strict=True),
    )
    return {row["idx"] - 1 for row in rows}


async def finish_media(conn, items):
    """Acknowledge successful edits only, never drop a newer job or lease."""
    # Don't wait for an incoming move while holding unrelated rows. A
    # skipped target goes through the normal single-row finish path.
    removed = await conn.fetch(
        """WITH locked AS MATERIALIZED (
               SELECT b.* FROM delivery d
               JOIN unnest($1::text[], $2::bigint[], $3::timestamptz[]) b(target,seq,lease)
                 ON d.target=b.target AND d.seq=b.seq AND d.leased_until=b.lease
               WHERE d.repair_at IS NULL FOR UPDATE OF d SKIP LOCKED
           )
           DELETE FROM delivery d USING locked b
           WHERE d.target=b.target AND d.seq=b.seq AND d.leased_until=b.lease
           AND d.repair_at IS NULL RETURNING d.target""",
        [i["target"] for i in items],
        [i["seq"] for i in items],
        [i["leased_until"] for i in items],
    )
    return {r["target"] for r in removed}


async def finish(conn, item, retry=None, *, uncertain=False):
    target, seq = item["target"], item["seq"]
    if retry is None and item.get("pending_repair"):
        # A successful immediate retry may still be overwritten by the original
        # request. Preserve the delayed repair, without delaying newer moves.
        await conn.execute(
            """UPDATE delivery SET leased_until='-infinity',tries=0,
                due=CASE WHEN seq=$2 THEN repair_at ELSE due END
                WHERE target=$1 AND leased_until=$3""",
            target,
            seq,
            item["leased_until"],
        )
    elif retry is None:
        removed = await conn.fetchval(
            "DELETE FROM delivery WHERE target=$1 AND seq=$2 AND leased_until=$3 RETURNING true",
            target,
            seq,
            item["leased_until"],
        )
        if removed:
            return
        # Use a fresh snapshot if the deletion waited for a concurrent enqueue.
        return await conn.fetchval(
            """UPDATE delivery SET leased_until='-infinity'
               WHERE target=$1 AND seq<>$2 AND leased_until=$3 RETURNING true""",
            target,
            seq,
            item["leased_until"],
        )
    else:
        await conn.execute(
            """UPDATE delivery SET leased_until='-infinity',
           tries=CASE WHEN seq=$2 THEN tries+1 ELSE 0 END,
           due=now()+$3::interval,
           repair_at=CASE WHEN $5 THEN now()+interval '35 seconds' ELSE repair_at END
           WHERE target=$1 AND leased_until=$4""",
            target,
            seq,
            timedelta(seconds=retry),
            item["leased_until"],
            uncertain,
        )


async def cleanup(conn):
    await conn.execute("DELETE FROM club_notices WHERE created<now()-interval '14 days'")
    await conn.execute("""DELETE FROM campaigns WHERE status='draft' AND created<now()-interval '1 hour'
        OR finished<now()-interval '30 days'""")
    await conn.execute("DELETE FROM moderation WHERE ts<now()-interval '180 days'")
    await conn.execute("DELETE FROM receipts WHERE ts<now()-interval '48 hours'")
    await conn.execute("DELETE FROM panel_picks WHERE created<now()-interval '10 minutes'")
    await conn.execute("DELETE FROM offers WHERE created<now()-interval '72 hours'")
    await conn.execute("""WITH expired AS (
          DELETE FROM matches WHERE updated<now()-interval '72 hours' RETURNING users,members,id
        ), open_panels AS (
          SELECT unnest(users) AS uid,'hand.'||id AS page FROM expired UNION SELECT unnest(members),'room.'||id FROM expired
        )
        INSERT INTO delivery(target)
        SELECT 'p:'||p.uid FROM profiles p JOIN open_panels USING(uid,page)
        WHERE p.can_message ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,auto_card=false,due=now()""")


async def game_by_id(conn, mid, lock=False):
    row = await conn.fetchrow(
        "SELECT * FROM matches WHERE id=$1 AND updated>=now()-interval '72 hours'"
        + (" FOR UPDATE" if lock else ""),
        mid,
    )
    return dict(row) if row else None


async def notify(conn, match, *, announce=False):
    if match.get("direct"):
        # Never pull a player out of a different match. Only open dashboards follow updates.
        await conn.execute(
            """INSERT INTO delivery(target)
            SELECT 'p:'||uid FROM profiles WHERE uid=ANY($1::bigint[]) AND can_message AND page=$2
            ORDER BY uid ON CONFLICT(target) DO UPDATE SET seq=delivery.seq+1,auto_card=false,tries=0,due=least(delivery.due,now())""",
            match["members"],
            "room." + match["id"],
        )
        return
    if not match["inline_id"]:
        await enqueue(conn, "p:" + str(match["users"][0]))
        return
    await enqueue(conn, "m:" + match["id"])
    users = match["users"]
    if len(users) != 2:
        return

    # Joining creates a single push. Thereafter only an open personal screen
    # follows this board. Opening a menu or another match stops the edits.
    users = [uid for uid in users if uid > 0]
    page = "hand." + match["id"]
    if announce:
        await conn.execute(
            """UPDATE profiles SET page=$2,trail='{}',card_notice=$3,layout_preview=NULL
               WHERE uid IN (SELECT uid FROM profiles WHERE uid=ANY($1::bigint[])
                 AND auto_cards AND can_message AND page NOT LIKE 'admin.%' ORDER BY uid FOR UPDATE)""",
            users,
            page,
            code(),
        )
    passive = not announce and "result" not in match["state"]
    await conn.execute(
        """INSERT INTO delivery(target,auto_card)
           SELECT 'p:'||uid, $3 AND card_notice IS NULL AND screen_protected
           FROM profiles WHERE uid=ANY($1::bigint[]) AND can_message AND page=$2
           ORDER BY uid"""
        + _CARD_CONFLICT,
        users,
        page,
        passive,
    )


async def defer_card(conn, item, seconds):
    # Never postpone a simultaneous menu request, new invitation or final.
    await conn.execute(
        """UPDATE delivery SET leased_until='-infinity',
           due=CASE WHEN auto_card THEN now()+$3::interval ELSE due END
           WHERE target=$1 AND leased_until=$2""",
        item["target"],
        item["leased_until"],
        timedelta(seconds=seconds),
    )


async def active_games(conn, uid, offset, limit):
    return await conn.fetch(
        """SELECT id,game,users,names,inline_id,direct,updated,
                  state->'_lobby'->>'kind' AS lobby,state->'_contest' AS contest,coalesce(state->>'_step','0') AS steps,
                  CASE WHEN NOT $1=ANY(users) OR state ? 'result' OR state ? '_lobby' THEN false WHEN state ? 'turn' THEN users[(state->>'turn')::int + 1] = $1
                       ELSE (state->'pending'->>(array_position(users,$1::bigint)-1)) IS NULL
                  END AS your_move
           FROM matches
           WHERE NOT state ? '_closed' AND ((NOT direct AND users @> ARRAY[$1::bigint] AND cardinality(users)=2)
                OR (direct AND members @> ARRAY[$1::bigint]))
             AND (NOT state ? 'result' OR (state ? '_contest' AND state->'_contest'->>'winner' IS NULL))
             AND updated>=now()-interval '72 hours'
           ORDER BY updated DESC,id OFFSET $2 LIMIT $3""",
        uid,
        offset,
        limit,
    )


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


_SAVE = """UPDATE matches SET state=$2,version=version+1,users=$3,names=$4,
                  replay=$5,updated=now(),room=$6,game=$7,members=$10
           WHERE id=$1 AND version=$8 AND (NOT $9::boolean OR NOT (state ? 'result'))
           RETURNING version"""

# A single database round trip for the common path. If the version guard
# rejects the move, saved is empty and neither outbox insert can run.
_SAVE_TURN = f"""WITH saved AS ({_SAVE}), board AS (
    INSERT INTO delivery(target,frame)
    SELECT 'm:'||$1,'turn' FROM saved {_SHARED_CONFLICT}
)
INSERT INTO delivery(target,auto_card)
SELECT 'p:'||uid, card_notice IS NULL AND screen_protected
FROM profiles CROSS JOIN saved
WHERE uid=ANY($3::bigint[]) AND uid>0 AND can_message AND page='hand.'||$1
ORDER BY uid {_CARD_CONFLICT}"""


async def persist(conn, match, score=False, *, announce=False, pending=None):
    """Called inside the event transaction. Retries cannot overwrite a newer revision."""
    if score and "_contest" in match["state"]:
        from app.club import contests

        contests.finish(match)
    state = match["state"]
    turn = (
        match["inline_id"]
        and len(match["users"]) == 2
        and state.get("_step")
        and not match.get("direct")
        and not announce
        and not score
        and "result" not in state
        and match.get("replay") is None
    )
    if turn and pending is not None:
        # Ordinary inline taps can change only the game state. Membership,
        # room changes, results and rematches always use the complete write.
        pending.append((match["id"], match["version"], state))
        return
    params = (
        match["id"],
        match["state"],
        match["users"],
        match["names"],
        match.get("replay"),
        match.get("room"),
        match["game"],
        match["version"],
        score,
        match.get("members", []),
    )
    version = await conn.fetchval(_SAVE_TURN if turn else _SAVE, *params)
    if turn or version is None:
        return
    if (
        score
        and (match["inline_id"] or match.get("direct"))
        and 0 not in match["users"]
        and not match["state"].get("_practice")
    ):
        await _record_finish(conn, match["id"], version)
    await notify(conn, match, announce=announce)


async def flush_turns(conn, pending):
    if not pending:
        return
    count = await conn.fetchval(
        f"""WITH saved AS (
            UPDATE matches m SET state=b.state, version=m.version+1, updated=now()
            FROM unnest($1::text[], $2::int[], $3::jsonb[]) AS b(id,version,state)
            WHERE m.id=b.id AND m.version=b.version
            RETURNING m.id,m.users
        ), boards AS (
            INSERT INTO delivery(target,frame)
            SELECT 'm:'||id,'turn' FROM saved ORDER BY id {_SHARED_CONFLICT}
        ), cards AS (
            INSERT INTO delivery(target,auto_card)
            SELECT 'p:'||p.uid, p.card_notice IS NULL AND p.screen_protected
            FROM saved s CROSS JOIN LATERAL unnest(s.users) u(uid)
            JOIN profiles p ON p.uid=u.uid
            WHERE p.uid>0 AND p.can_message AND p.page='hand.'||s.id
            ORDER BY p.uid {_CARD_CONFLICT}
        ) SELECT count(*) FROM saved""",
        *zip(*pending, strict=True),
    )
    if count != len(pending):
        raise RuntimeError("Turn revision conflict")
