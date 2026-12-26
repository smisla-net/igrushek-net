CREATE TABLE IF NOT EXISTS profiles (
    uid bigint PRIMARY KEY, name text NOT NULL, page text NOT NULL DEFAULT 'home',
    screen bigint, fav text[] NOT NULL DEFAULT '{}', updated timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS offers (
    code text PRIMARY KEY, owner bigint NOT NULL, name text NOT NULL,
    games text[] NOT NULL, created timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS matches (
    id text PRIMARY KEY, game text NOT NULL, users bigint[] NOT NULL, names text[] NOT NULL,
    inline_id text UNIQUE, room text, state jsonb NOT NULL, version int NOT NULL DEFAULT 0,
    replay int, updated timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT seats CHECK (cardinality(users)=cardinality(names) AND cardinality(users) IN (1,2))
);
CREATE INDEX IF NOT EXISTS offers_age ON offers(created);
CREATE INDEX IF NOT EXISTS matches_age ON matches(updated);
CREATE TABLE IF NOT EXISTS scores (
    uid bigint NOT NULL, game text NOT NULL, played integer NOT NULL, wins integer NOT NULL,
    draws integer NOT NULL, PRIMARY KEY(uid,game)
);
CREATE TABLE IF NOT EXISTS receipts (id bigint PRIMARY KEY, ts timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS receipt_age ON receipts(ts);
CREATE TABLE IF NOT EXISTS delivery (
    target text PRIMARY KEY, seq bigint NOT NULL DEFAULT 1, due timestamptz NOT NULL DEFAULT now(),
    tries int NOT NULL DEFAULT 0, leased_until timestamptz NOT NULL DEFAULT '-infinity'
);
CREATE INDEX IF NOT EXISTS delivery_due ON delivery(due);

-- One immutable result per finished round on a Telegram card. No FK to
-- matches: deleting expired boards must never delete anyone's results.
CREATE TABLE IF NOT EXISTS match_history (
    match_id text NOT NULL,
    version integer NOT NULL,
    game text NOT NULL,
    player_a bigint NOT NULL CHECK (player_a > 0),
    player_b bigint NOT NULL CHECK (player_b > 0 AND player_b <> player_a),
    result smallint NOT NULL CHECK (result BETWEEN 0 AND 4),
    played_at timestamptz NOT NULL,
    started_at timestamptz,
    steps integer CHECK (steps >= 0),
    retired_uid bigint CHECK (retired_uid IN (player_a,player_b)),
    host_uid bigint CHECK (host_uid IN (player_a,player_b)),
    PRIMARY KEY (match_id,version)
);
CREATE INDEX IF NOT EXISTS history_by_a ON match_history(player_a,played_at DESC);
CREATE INDEX IF NOT EXISTS history_by_b ON match_history(player_b,played_at DESC);

-- A player can use the inline bot without ever having a private profile.
-- Keep one current display name, never copies of it in every history entry.
CREATE TABLE IF NOT EXISTS player_names (
    uid bigint PRIMARY KEY,
    name text NOT NULL,
    updated timestamptz NOT NULL
);

-- One explicit whitelist for new finishes and migration of older boards.
-- A pending replay request increments the card version once after the finish.
CREATE OR REPLACE VIEW completed_matches AS
SELECT id AS match_id, version - (replay IS NOT NULL)::int AS version, game,
       users[1] AS player_a, users[2] AS player_b,
       (state->>'result')::smallint AS result, updated AS played_at,
       CASE WHEN state->>'_started' ~ '^[0-9]{1,10}$'
            THEN to_timestamp((state->>'_started')::double precision) END AS started_at,
       CASE WHEN state->>'_step' ~ '^[0-9]{1,9}$'
            THEN (state->>'_step')::integer END AS steps,
       CASE state->>'_retired' WHEN '0' THEN users[1] WHEN '1' THEN users[2] END AS retired_uid,
       CASE WHEN state->>'_host' IN (users[1]::text, users[2]::text)
            THEN (state->>'_host')::bigint END AS host_uid
FROM matches
WHERE inline_id IS NOT NULL AND cardinality(users)=2
      AND users[1]>0 AND users[2]>0 AND users[1]<>users[2]
      AND state->>'result' IN ('0','1','2','3','4')
      AND COALESCE(state->>'_practice','false')='false';

-- Scores already include old games. Recover only still-available results.
-- Conflict handling also preserves the original finish time on restart.
WITH recovered AS (
    INSERT INTO match_history
    SELECT * FROM completed_matches
    ON CONFLICT (match_id,version) DO NOTHING
    RETURNING match_id, played_at
)
INSERT INTO player_names(uid,name,updated)
SELECT DISTINCT ON (u.uid) u.uid,u.name,r.played_at
FROM recovered r JOIN matches m ON m.id=r.match_id
CROSS JOIN LATERAL unnest(m.users,m.names) AS u(uid,name)
ORDER BY u.uid,r.played_at DESC,r.match_id
ON CONFLICT (uid) DO UPDATE SET name=excluded.name, updated=excluded.updated
WHERE player_names.updated<=excluded.updated;

-- UNION ALL lets PostgreSQL use either seat's date index for a single profile.
CREATE OR REPLACE VIEW player_history AS
SELECT h.uid,h.game,h.opponent_uid,n.name AS opponent_name,
       CASE WHEN h.result=2 THEN 'draw'
            WHEN h.result IN (h.seat,3) THEN 'win' ELSE 'loss' END AS outcome,
       h.result IN (3,4) AS coop,h.played_at,h.match_id,h.version,
       COALESCE(h.retired_uid=h.uid,false) AS surrendered,
       h.retired_uid,h.steps,h.started_at,h.host_uid
FROM (
    SELECT player_a AS uid,player_b AS opponent_uid,0 AS seat,* FROM match_history
    UNION ALL
    SELECT player_b AS uid,player_a AS opponent_uid,1 AS seat,* FROM match_history
) h
LEFT JOIN player_names n ON n.uid=h.opponent_uid;

CREATE OR REPLACE VIEW pair_stats AS
SELECT uid,opponent_uid,opponent_name,count(*) AS played,
       count(*) FILTER (WHERE outcome='win') AS wins,
       count(*) FILTER (WHERE outcome='draw') AS draws,
       count(*) FILTER (WHERE outcome='loss') AS losses,
       count(*) FILTER (WHERE coop) AS coop_played,
       count(*) FILTER (WHERE coop AND outcome='win') AS coop_wins,
       max(played_at) AS last_played
FROM player_history
GROUP BY uid,opponent_uid,opponent_name;
