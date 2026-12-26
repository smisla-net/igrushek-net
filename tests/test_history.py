"""Permanent summaries over temporary match boards, tested in private PostgreSQL schemas."""

import asyncio
from datetime import UTC, datetime
from secrets import token_hex

import pytest

from app import db

START = datetime(2026, 1, 1, tzinfo=UTC)


async def board(pool, mid="table", users=(10, 20), game="ttt", inline=True, names=("Аня", "Борис")):
    await pool.execute(
        """INSERT INTO matches(id,game,users,names,inline_id,state,version)
           VALUES($1,$2,$3,$4,$5,$6,6)""",
        mid,
        game,
        users,
        names,
        "inline-" + mid if inline else None,
        {"_step": 4, "_host": users[0], "_started": int(START.timestamp()), "turn": 0},
    )
    return await db.game_by_id(pool, mid)


async def save(pool, match, score=True):
    async with pool.acquire() as conn, conn.transaction():
        await db.persist(conn, match, score)


async def migrate(pool):
    async with pool.acquire() as conn:
        await db.setup(conn)


async def test_concurrent_finish_retries_then_rematch_and_board_expiry(sql):
    row = await board(sql)
    row["state"].update(result=1, _retired=0, _drafts=["скрытый", "текст"], ships=[[1], [9]])
    await asyncio.gather(save(sql, row), save(sql, row))
    finished = await db.game_by_id(sql, row["id"])
    await save(sql, finished)  # Re-submitting a fresh but already finished board.
    assert await db.game_by_id(sql, row["id"]) == finished
    (entry,) = await sql.fetch("SELECT * FROM match_history")
    assert dict(entry) == {
        "match_id": "table",
        "version": 7,
        "game": "ttt",
        "player_a": 10,
        "player_b": 20,
        "result": 1,
        "played_at": finished["updated"],
        "started_at": START,
        "steps": 4,
        "retired_uid": 10,
        "host_uid": 10,
    }
    assert await sql.fetch("SELECT uid,outcome,surrendered FROM player_history ORDER BY uid") == [
        (10, "loss", True),
        (20, "win", False),
    ]
    assert await sql.fetchval("SELECT sum(played) FROM scores") == 2

    finished["replay"] = 0
    await save(sql, finished, score=False)
    await migrate(sql)
    assert await sql.fetch("SELECT * FROM match_history") == [entry]
    again = await db.game_by_id(sql, row["id"])
    again.update(users=[20, 10], names=["Борис", "Аня"], replay=None, state={"_host": 10})
    await save(sql, again, score=False)
    replay = await db.game_by_id(sql, row["id"])
    replay["state"].update(result=2, _step=9)
    await save(sql, replay)
    await sql.execute("UPDATE matches SET updated=now()-interval '73 hours'")
    await db.cleanup(sql)
    await migrate(sql)
    assert await sql.fetchval("SELECT count(*) FROM matches") == 0
    assert await sql.fetch(
        """SELECT version,uid,opponent_uid,host_uid,outcome FROM player_history
           WHERE uid=10 ORDER BY played_at DESC,match_id DESC,version DESC"""
    ) == [(10, 10, 20, 10, "draw"), (7, 10, 20, 10, "loss")]
    assert await sql.fetch("SELECT uid,played,wins,draws FROM scores ORDER BY uid") == [
        (10, 2, 0, 1),
        (20, 2, 1, 1),
    ]


async def test_pair_summary_distinguishes_peers_seats_draws_and_cooperation(sql):
    for n, (users, names, game, result) in enumerate(
        [
            ((10, 20), ("Анна", "Борис"), "ttt", 0),
            ((20, 10), ("Борис", "Анна"), "chess", 0),
            ((10, 20), ("Анна", "Борис"), "ttt", 2),
            ((10, 20), ("Анна", "Борис"), "radio", 3),
            ((20, 10), ("Борис <Б>", "Анна"), "keys", 4),
            ((10, 30), ("Анна", "Борис <Б>"), "keys", 3),
        ]
    ):
        match = await board(sql, str(n), users, game, names=names)
        match["state"]["result"] = result
        await save(sql, match)
    assert await sql.fetchval("SELECT count(*) FROM profiles") == 0
    assert await sql.fetchval("SELECT count(*) FROM player_names") == 3
    assert await sql.fetch(
        """SELECT opponent_uid,opponent_name,played,wins,draws,losses,coop_played,coop_wins
           FROM pair_stats WHERE uid=10 ORDER BY opponent_uid"""
    ) == [
        (20, "Борис <Б>", 5, 2, 1, 2, 2, 1),
        (30, "Борис <Б>", 1, 1, 0, 0, 1, 1),
    ]
    assert await sql.fetchrow(
        "SELECT played,wins,losses FROM pair_stats WHERE uid=20 AND opponent_uid=10"
    ) == (5, 2, 2)
    assert await sql.fetchrow(
        """SELECT game,outcome,coop FROM player_history WHERE uid=10 AND opponent_uid=20
           ORDER BY played_at DESC,match_id DESC,version DESC LIMIT 1"""
    ) == ("keys", "loss", True)
    assert await sql.fetchrow("SELECT sum(played),sum(wins),sum(draws) FROM scores WHERE uid=10") == (
        6,
        3,
        1,
    )


async def test_practice_switch_and_training_never_count_even_after_restart(sql):
    for mid, users, inline in [
        ("bot", (10, 0), True),
        ("private", (10, 0), False),
        ("pair", (10, 20), True),
    ]:
        match = await board(sql, mid, users, inline=inline)
        if mid == "pair":
            match.update(game="chess", state={"_practice": True})
            await save(sql, match, score=False)
            match = await db.game_by_id(sql, mid)
            assert match["game"] == "chess"
        match["state"]["result"] = 0
        await save(sql, match)
    await migrate(sql)
    for table in ("scores", "player_names", "match_history", "pair_stats"):
        assert await sql.fetchval(f"SELECT count(*) FROM {table}") == 0


async def test_failure_of_event_rolls_back_result_and_delivery(sql):
    match = await board(sql)
    match["state"]["result"] = 0
    async with sql.acquire() as conn:
        with pytest.raises(RuntimeError, match="after write"):
            async with conn.transaction():
                await db.persist(conn, match, score=True)
                raise RuntimeError("after write")
    for table in ("scores", "player_names", "match_history", "delivery"):
        assert await sql.fetchval(f"SELECT count(*) FROM {table}") == 0
    assert "result" not in (await db.game_by_id(sql, match["id"]))["state"]
    await save(sql, match)
    assert await sql.fetchval("SELECT count(*) FROM match_history") == 1


async def test_upgrade_legacy_database_with_existing_scores_and_pending_replay(sql):
    # Construct the pre-history layout in a second, rollback-only test schema.
    async with sql.acquire() as conn:
        transaction = conn.transaction()
        await transaction.start()
        try:
            namespace = "legacy_" + token_hex(10)
            await conn.execute(f'CREATE SCHEMA "{namespace}"')
            await conn.execute(f'SET LOCAL search_path TO "{namespace}"')
            assert await conn.fetchval("SELECT current_schema()") == namespace
            await conn.execute("""
                CREATE TABLE matches(
                    id text PRIMARY KEY,game text,users bigint[],names text[],inline_id text UNIQUE,
                    room text,state jsonb,version int,replay int,updated timestamptz
                );
                CREATE TABLE scores(uid bigint,game text,played int,wins int,draws int,PRIMARY KEY(uid,game));
                INSERT INTO scores VALUES (10,'ttt',120,60,4),(20,'ttt',7,2,1);
                INSERT INTO matches (id,game,users,names,inline_id,state,version,replay,updated)
                VALUES
                ('one','ttt','{10,20}','{А,Б}','a','{"result":0,"_step":5}',6,NULL,now()-interval '2 hours'),
                ('two','ttt','{20,10}','{Борис,Аня}','b','{"result":2}',11,0,now()),
                ('three','ttt','{10,20}','{Л,К}','c','{"turn":0}',4,NULL,now()),
                ('four','ttt','{10,0}','{Л,К}','d','{"result":1}',3,NULL,now()),
                ('five','ttt','{10,20}','{Л,К}','e','{"result":1,"_practice":true}',5,NULL,now());
            """)
            scores = await conn.fetch("SELECT * FROM scores ORDER BY uid")
            await db.setup(conn)
            await conn.execute(
                "UPDATE matches SET replay=1,version=version+1,updated=now() WHERE id='one'"
            )
            await db.setup(conn)
            assert await conn.fetch(
                "SELECT match_id,version,steps,started_at,host_uid FROM match_history ORDER BY match_id"
            ) == [("one", 6, 5, None, None), ("two", 10, None, None, None)]
            assert await conn.fetch("SELECT uid,name FROM player_names ORDER BY uid") == [
                (10, "Аня"),
                (20, "Борис"),
            ]
            assert await conn.fetch("SELECT * FROM scores ORDER BY uid") == scores
        finally:
            await transaction.rollback()
