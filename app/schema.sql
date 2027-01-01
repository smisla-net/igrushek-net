CREATE TABLE IF NOT EXISTS profiles (
    uid bigint PRIMARY KEY, name text NOT NULL, page text NOT NULL DEFAULT 'home',
    screen bigint, fav text[] NOT NULL DEFAULT '{}', updated timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS animal text;
-- Only a private conversation creates a profile. New inline users never get
-- an unsolicited delivery. A notice is a pending screen rotation, never a secret.
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS auto_cards boolean NOT NULL DEFAULT true;
-- The inviter chooses a shared view for new duels. Existing matches keep their snapshot.
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS classic_boards boolean NOT NULL DEFAULT false;
-- NULL preserves the old explicit Classic opt-in. All other legacy accounts
-- and accounts without a private profile start with per-game recommendations.
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS layout_mode text;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS layout_games jsonb NOT NULL DEFAULT '{}';
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS layout_preview jsonb;
CREATE TABLE IF NOT EXISTS game_layout_defaults (
    game text PRIMARY KEY, mode text NOT NULL, updated timestamptz NOT NULL DEFAULT now()
);
-- Keep an open settings screen stable when another Telegram client reports a different locale.
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS settings_locale text CHECK (settings_locale IN ('ru','en','zh'));
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS card_notice text;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS screen_protected boolean NOT NULL DEFAULT false;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS can_message boolean NOT NULL DEFAULT true;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS screen_rich boolean NOT NULL DEFAULT false;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS trail text[] NOT NULL DEFAULT '{}';
-- Private inline choices carry only a one-use handle, never a name, a Telegram ID or a query.
CREATE TABLE IF NOT EXISTS panel_picks (
    code text PRIMARY KEY, owner bigint NOT NULL REFERENCES profiles(uid) ON DELETE CASCADE,
    screen bigint NOT NULL, revision timestamptz NOT NULL, targets text[] NOT NULL,
    created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS panel_picks_age ON panel_picks(created);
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
CREATE INDEX IF NOT EXISTS matches_users ON matches USING gin(users);
CREATE INDEX IF NOT EXISTS matches_age ON matches(updated);
CREATE TABLE IF NOT EXISTS scores (
    uid bigint NOT NULL, game text NOT NULL, played integer NOT NULL, wins integer NOT NULL,
    draws integer NOT NULL, PRIMARY KEY(uid,game)
);
-- A Telegram update id and a private message id are local to one bot.
ALTER TABLE matches ADD COLUMN IF NOT EXISTS bot_id bigint NOT NULL DEFAULT 0;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS bot_id bigint NOT NULL DEFAULT 0;
ALTER TABLE offers ADD COLUMN IF NOT EXISTS bot_id bigint NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS receipts (
    id bigint NOT NULL, ts timestamptz NOT NULL DEFAULT now(),
    bot_id bigint NOT NULL DEFAULT 0, PRIMARY KEY (bot_id,id)
);
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='receipts'::regclass
               AND contype='p' AND cardinality(conkey)=1) THEN
        ALTER TABLE receipts ADD COLUMN IF NOT EXISTS bot_id bigint NOT NULL DEFAULT 0;
        ALTER TABLE receipts DROP CONSTRAINT receipts_pkey, ADD PRIMARY KEY (bot_id,id);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS receipt_age ON receipts(ts);
CREATE TABLE IF NOT EXISTS delivery (
    target text PRIMARY KEY, seq bigint NOT NULL DEFAULT 1, due timestamptz NOT NULL DEFAULT now(),
    tries int NOT NULL DEFAULT 0, leased_until timestamptz NOT NULL DEFAULT '-infinity'
);
-- Only passive updates may be coalesced. Manual requests always win.
ALTER TABLE delivery ADD COLUMN IF NOT EXISTS auto_card boolean NOT NULL DEFAULT false;
-- A move may send controls first. The same lease later publishes its newest
-- artwork. Full edits include joins, manual refreshes, results and repairs.
ALTER TABLE delivery ADD COLUMN IF NOT EXISTS frame text NOT NULL DEFAULT 'full'
    CHECK (frame IN ('full','turn','photo'));
CREATE INDEX IF NOT EXISTS delivery_due ON delivery(due);
-- An ambiguous Telegram edit may land after its retry. Keep a single, delayed
-- resend on the same leased row, so it cannot race a new move on this board.
ALTER TABLE delivery ADD COLUMN IF NOT EXISTS repair_at timestamptz;
CREATE INDEX IF NOT EXISTS delivery_turns ON delivery(due,target)
    WHERE frame='turn' AND tries=0 AND repair_at IS NULL AND target LIKE 'm:%';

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

-- A direct match has one private dashboard per participant and no public media URL.
ALTER TABLE matches ADD COLUMN IF NOT EXISTS direct boolean NOT NULL DEFAULT false;
ALTER TABLE matches ADD COLUMN IF NOT EXISTS members bigint[] NOT NULL DEFAULT '{}';
ALTER TABLE offers ADD COLUMN IF NOT EXISTS opponent bigint;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS turn_alerts boolean NOT NULL DEFAULT false;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS weekly boolean NOT NULL DEFAULT false;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS challenges boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS club_members ON matches USING gin(members);
CREATE TABLE IF NOT EXISTS matchmaking (
    uid bigint PRIMARY KEY REFERENCES profiles(uid) ON DELETE CASCADE,
    game text NOT NULL, staff boolean NOT NULL, joined timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS matchmaking_order ON matchmaking(staff,joined);
CREATE TABLE IF NOT EXISTS club_notices (
    uid bigint NOT NULL REFERENCES profiles(uid) ON DELETE CASCADE,
    kind text NOT NULL CHECK(kind IN ('turn','weekly','invite')),
    subject text NOT NULL,
    revision int NOT NULL DEFAULT 0, created timestamptz NOT NULL DEFAULT now(),
    due timestamptz NOT NULL DEFAULT now(), attempts int NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'ready' CHECK(status IN ('ready','sent','skipped','unknown','failed')),
    PRIMARY KEY (uid,kind,subject,revision)
);
CREATE INDEX IF NOT EXISTS club_due ON club_notices(due) WHERE status='ready';
CREATE INDEX IF NOT EXISTS club_recent ON club_notices(uid,kind,created DESC);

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
WHERE (inline_id IS NOT NULL OR direct) AND cardinality(users)=2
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

-- Guests can play inline without granting the bot permission to send DMs.
CREATE TABLE IF NOT EXISTS bot_users (
    uid bigint PRIMARY KEY CHECK(uid>0),
    name text NOT NULL,
    telegram_lang text NOT NULL CHECK(telegram_lang IN ('ru','en','zh')),
    preference text CHECK(preference IN ('ru','en','zh')),
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen timestamptz NOT NULL DEFAULT now(),
    blocked boolean NOT NULL DEFAULT false
);
ALTER TABLE bot_users ADD COLUMN IF NOT EXISTS username text;
CREATE INDEX IF NOT EXISTS bot_users_recent ON bot_users(last_seen DESC);
-- Old records provide a last activity time, not a registration date.
INSERT INTO bot_users(uid,name,telegram_lang,first_seen,last_seen)
SELECT DISTINCT ON(uid) uid,name,'ru',updated,updated FROM (
    SELECT uid,name,updated FROM profiles UNION ALL SELECT uid,name,updated FROM player_names
) previous WHERE uid>0 ORDER BY uid,updated DESC ON CONFLICT DO NOTHING;
ALTER TABLE profiles ADD COLUMN IF NOT EXISTS news boolean NOT NULL DEFAULT false;
ALTER TABLE offers ADD COLUMN IF NOT EXISTS locale text NOT NULL DEFAULT 'ru';
ALTER TABLE matches ADD COLUMN IF NOT EXISTS locale text NOT NULL DEFAULT 'ru';
CREATE INDEX IF NOT EXISTS finished_at ON match_history(played_at DESC);

CREATE TABLE IF NOT EXISTS campaigns (
    id text PRIMARY KEY, author bigint NOT NULL, audience text NOT NULL CHECK(audience IN ('all','ru','en','zh')),
    body text NOT NULL DEFAULT '', created timestamptz NOT NULL DEFAULT now(),
    send_at timestamptz, status text NOT NULL DEFAULT 'draft'
       CHECK(status IN ('draft','queued','cancelled','done')),
    finished timestamptz
);
CREATE TABLE IF NOT EXISTS campaign_queue (
    campaign text REFERENCES campaigns(id) ON DELETE CASCADE, uid bigint NOT NULL,
    status text NOT NULL DEFAULT 'ready' CHECK(status IN ('ready','sending','sent','failed','skipped','unknown')),
    due timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL DEFAULT 0,
    PRIMARY KEY(campaign,uid)
);
CREATE INDEX IF NOT EXISTS campaign_ready ON campaign_queue(due,campaign) WHERE status='ready';
CREATE INDEX IF NOT EXISTS campaign_active ON campaign_queue(campaign) WHERE status IN ('ready','sending');
CREATE TABLE IF NOT EXISTS moderation (
    actor bigint NOT NULL, subject bigint NOT NULL, blocked boolean NOT NULL,
    ts timestamptz NOT NULL DEFAULT now()
);

-- Time-bounded aggregate histograms only. No per-request or player references.
CREATE TABLE IF NOT EXISTS latency_samples (
    sampled timestamptz NOT NULL, source text NOT NULL, summary jsonb NOT NULL,
    PRIMARY KEY (sampled,source)
);
