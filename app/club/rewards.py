"""History-based goals, wearable prizes and private weekly reports."""

import asyncio
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from html import escape

from app import locales as loc
from app.catalog import ALL, GAMES
from app.club.stats import Record
from app.graphics import reward_art
from app.locales import msg
from app.locales.resources import read, source
from app.play import players, ui


@dataclass(frozen=True)
class Goal:
    pet: str
    metric: str
    target: int
    name: str
    task: str

    def unlocked(self, counts):
        return counts[self.metric] >= self.target


GOALS = (
    Goal(
        "owl",
        "wins",
        1,
        "club.wins_title",
        "club.wins_task",
    ),
    Goal(
        "wolf",
        "comebacks",
        1,
        "club.comebacks_title",
        "club.comebacks_task",
    ),
    Goal(
        "dolphin",
        "together",
        3,
        "club.together_title",
        "club.together_task",
    ),
    Goal(
        "dino",
        "streak",
        5,
        "club.streak_title",
        "club.streak_task",
    ),
    Goal(
        "octopus",
        "kinds",
        10,
        "club.kinds_title",
        "club.kinds_task",
    ),
    Goal(
        "unicorn",
        "played",
        25,
        "club.played_title",
        "club.played_task",
    ),
)
_BY_PET = {goal.pet: goal for goal in GOALS}
_TEAM_GAMES = [game.key for game in ALL if game.cooperative]


# One read-only snapshot for both the unlock event and the preceding move.
# Scores from before per-round history can count toward lifetime totals, but
# never invent a streak, a comeback or a finish date for an archived result.
_PROGRESS = """
WITH events AS (
  SELECT match_id,version,game,outcome,coop,
         row_number() OVER timeline AS seq,
         lag(outcome) OVER (PARTITION BY opponent_uid,coop ORDER BY played_at,match_id,version) AS prior
  FROM player_history WHERE uid=$1
  WINDOW timeline AS (ORDER BY played_at,match_id,version)
), legacy AS (
  SELECT s.game,
         greatest(s.played - coalesce(h.played, 0), 0) AS played,
         greatest(s.wins - coalesce(h.wins, 0), 0) AS wins
  FROM scores s LEFT JOIN (
    SELECT game,count(*) AS played, count(*) FILTER (WHERE outcome='win') AS wins
    FROM events GROUP BY game
  ) h USING(game) WHERE s.uid=$1
), steps AS (
  SELECT seq,game,1 AS played,(outcome='win')::int AS wins,coop,
         seq - coalesce(max(seq) FILTER (WHERE outcome<>'win') OVER (ORDER BY seq),0) AS streak,
         (NOT coop AND outcome='win' AND prior='loss') AS comeback
  FROM events
  UNION ALL
  SELECT 0,game,played,wins,game=ANY($4::text[]),0,false FROM legacy WHERE played>0
), target AS (
  SELECT coalesce(max(seq),0) AS endpoint
  FROM events WHERE $2::text IS NULL OR (match_id=$2 AND version=$3)
), cutoffs AS (
  SELECT endpoint AS cutoff,true AS included FROM target
  UNION ALL
  SELECT greatest(0,endpoint-1),false FROM target WHERE $2 IS NOT NULL
)
SELECT included, coalesce(sum(played),0)::bigint AS played, coalesce(sum(wins),0)::bigint AS wins,
       coalesce(sum(wins) FILTER (WHERE coop),0)::bigint AS together,
       count(DISTINCT game) AS kinds, coalesce(max(streak),0) AS streak,
       count(*) FILTER (WHERE comeback) AS comebacks
FROM cutoffs LEFT JOIN steps ON seq<=cutoff GROUP BY included ORDER BY included DESC
"""


async def _counts(conn, uid):
    return await conn.fetchrow(_PROGRESS, uid, None, None, _TEAM_GAMES)


async def can_equip(conn, uid, key):
    """Called after authenticating the callback. No progress comes from the client."""
    if key == "random" or key in players.ANIMALS:
        return True
    goal = _BY_PET.get(key)
    return bool(goal and goal.unlocked(await _counts(conn, uid)))


async def new_unlocks(conn, uid, mid, version):
    """Return just the goals crossed by this immutable result, including on a later refresh."""
    if mid is None:
        return ""
    after, before = await conn.fetch(_PROGRESS, uid, mid, version, _TEAM_GAMES)
    earned = [g for g in GOALS if g.unlocked(after) and not g.unlocked(before)]
    if not earned:
        return ""
    icons = " ".join(players.RARE_ANIMALS[g.pet][0] for g in earned)
    label = msg(earned[0].name) if len(earned) == 1 else msg("club.new_achievements")
    return f"🥇 {label}  ·  {icons}"


def _back():
    return [
        ui.menu_link("club", msg("club.club")),
        ui.menu_link("home", ui.HOME),
    ]


def _animal(profile):
    page = ui.menu(profile, "")
    page.keyboard.inline_keyboard.insert(
        -1,
        [ui.menu_link("collection", msg("club.rare_animals"), "primary")],
    )
    return page


def _awards(counts):
    title = msg("club.achievements")
    items = []
    tasks = []
    for goal in GOALS:
        icon = players.RARE_ANIMALS[goal.pet][0]
        current = min(counts[goal.metric], goal.target)
        items.append((icon, msg(goal.name), current, goal.target))
        mark = "✓" if goal.unlocked(counts) else f"{current}/{goal.target}"
        tasks.append(f"{icon}  {msg(goal.task)}  <b>{mark}</b>")
    body = (
        f"🥇 <b>{title}</b>\n\n"
        + msg("club.each_goal_unlocks_an_animal")
        + "\n\n"
        + "\n".join(tasks)
        + "\n\n<i>"
        + msg("club.only_completed_ranked_games_count")
        + "</i>"
    )
    rows = [
        [ui.menu_link("collection", msg("club.my_collection"), "primary")],
        [
            ui.menu_link("week", msg("club.my_week_2")),
            ui.menu_link("stats", msg("ui.results")),
        ],
        _back(),
    ]
    return ui.Screen(reward_art.achievements(title, items), body, ui.markup(rows))


def _collection(profile, counts):
    key = profile.get("animal")
    title = msg("club.rare_animals_2")
    items = []
    buttons = []
    for goal in GOALS:
        label = players.animal_label(goal.pet)
        unlocked = goal.unlocked(counts)
        selected = goal.pet == key
        icon, name = label.split(" ", 1)
        items.append((icon, name, unlocked, selected))
        if unlocked:
            buttons.append(
                ui.menu_link(
                    "animal." + goal.pet,
                    ("✓ " if selected else "") + label,
                    "success" if selected else None,
                )
            )
    prompt = msg("club.pick_an_animal_for_new") if buttons else msg("club.win_your_first_ranked_game")
    body = (
        f"🐾 <b>{title}</b>  ·  {len(buttons)}/{len(items)}\n\n"
        + msg("club.selected")
        + "  "
        + players.animal_label(key)
        + "\n\n"
        + prompt
    )
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.extend(
        [
            [
                ui.menu_link(
                    "awards",
                    msg("club.goals_and_progress"),
                    "primary" if not buttons else None,
                )
            ],
            [ui.menu_link("animal", msg("club.common_animals"))],
            _back(),
        ]
    )
    return ui.Screen(reward_art.collection(title, items), body, ui.markup(rows))


def week_start(today=None):
    today = today or datetime.now(UTC).date()
    return today - timedelta(days=today.weekday())


async def week_screen(pool, uid, start: date):
    """Render an explicit Monday-to-Sunday period, independent of worker timezone."""
    if start.weekday() != 0:
        raise ValueError("Expected a Monday")
    begin = datetime.combine(start, time.min, UTC)
    entries = await pool.fetch(
        """SELECT game, (played_at AT TIME ZONE 'UTC')::date - $2::date AS day,
                  count(*) AS played, count(*) FILTER(WHERE outcome='win') AS wins,
                  count(*) FILTER(WHERE outcome='draw') AS draws
           FROM player_history
           WHERE uid=$1 AND played_at >= $3 AND played_at < $4
           GROUP BY game, day ORDER BY game, day""",
        uid,
        start,
        begin,
        begin + timedelta(days=7),
    )
    return await asyncio.to_thread(_week, start, entries)


def _week(start, entries):
    current = start == week_start()
    title = msg("club.my_week_3") if current else msg("club.weekly_recap_2")
    end = start + timedelta(days=6)
    months = read("shared", "calendar")["english_months"]
    date_span = msg(
        "club.week_range",
        start=start,
        end=end,
        start_month=months[start.month - 1],
        end_month=months[end.month - 1],
    )
    days = [0] * 7
    games = Counter()
    wins = draws = 0
    for row in entries:
        days[row["day"]] += row["played"]
        games[row["game"]] += row["played"]
        wins += row["wins"]
        draws += row["draws"]
    stats = Record(sum(days), wins, draws)
    body = f"📅 <b>{title}</b>\n{date_span}  ·  UTC\n\n"
    rows = []
    if stats.played:
        body += (
            msg("club.games_2")
            + f"  <b>{stats.played}</b>\n"
            + msg("ui.wins_losses_draws", stats.wins, stats.losses, stats.draws)
            + "\n\n"
            + msg("club.active_days")
            + f"  <b>{sum(1 for n in days if n)}</b> / 7\n"
            + msg("club.different_games")
            + f"  <b>{len(games)}</b>"
        )
        key, count = games.most_common(1)[0]
        if game := GAMES.get(key):
            body += "\n\n" + msg("club.most_played")
            body += f"  ·  {game.icon} <b>{escape(loc.title(game))}</b>  × {count}"
            rows.append([ui.menu_link("game." + key, f"{game.icon} {loc.title(game)}", "primary")])
    else:
        body += msg("club.no_ranked_games_finished_during")
        rows.append([ui.choose(caption=source("ui.invite_a_friend"))])
    rows.extend(
        [
            [
                ui.menu_link("week.prev", msg("club.last_week"))
                if current
                else ui.menu_link("week", msg("club.this_week")),
                ui.menu_link("alerts", msg("club.alerts")),
            ],
            [
                ui.menu_link("awards", msg("club.achievements_2")),
                ui.menu_link("stats", msg("ui.results")),
            ],
            _back(),
        ]
    )
    return ui.Screen(reward_art.week(title, date_span, stats, days), body, ui.markup(rows))


async def screen(pool, profile):
    page = profile["page"]
    if page == "animal":
        return await asyncio.to_thread(_animal, profile)
    uid = profile["uid"]
    if page in ("week", "week.prev"):
        return await week_screen(pool, uid, week_start() - timedelta(weeks=int(page == "week.prev")))
    counts = await _counts(pool, uid)
    if page == "collection":
        return await asyncio.to_thread(_collection, profile, counts)
    if page == "awards":
        return await asyncio.to_thread(_awards, counts)
    raise ValueError("Unknown reward page")
