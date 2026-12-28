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
from app.locales import t, tr
from app.play import players, ui


@dataclass(frozen=True)
class Goal:
    pet: str
    metric: str
    target: int
    name: tuple[str, str, str]
    task: tuple[str, str, str]

    def unlocked(self, counts):
        return counts[self.metric] >= self.target


GOALS = (
    Goal(
        "owl",
        "wins",
        1,
        ("Первая победа", "First win", "初尝胜利"),
        ("Выиграй первую партию", "Win a game", "赢得第一局"),
    ),
    Goal(
        "wolf",
        "comebacks",
        1,
        ("Камбэк", "Comeback", "扳回一局"),
        (
            "После поражения выиграй следующую дуэль с тем же соперником",
            "Lose a duel, then win your next duel against that player",
            "输掉对战后，下次对战同一玩家时获胜",
        ),
    ),
    Goal(
        "dolphin",
        "together",
        3,
        ("Напарники", "Teammates", "好搭档"),
        ("Победи в команде 3 раза", "Win 3 co-op games", "合作获胜 3 次"),
    ),
    Goal(
        "dino",
        "streak",
        5,
        ("На взлёте", "On a roll", "势不可挡"),
        ("Выиграй 5 партий подряд", "Win 5 games in a row", "连续获胜 5 局"),
    ),
    Goal(
        "octopus",
        "kinds",
        10,
        ("Исследователь", "Explorer", "探索者"),
        ("Попробуй 10 разных игр", "Play 10 different games", "体验 10 款不同的游戏"),
    ),
    Goal(
        "unicorn",
        "played",
        25,
        ("Завсегдатай", "Regular", "常客"),
        ("Заверши 25 партий", "Finish 25 games", "完成 25 局"),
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
    label = (
        tr(*earned[0].name) if len(earned) == 1 else tr("Новые достижения", "New achievements", "新成就")
    )
    return f"🥇 {label}  ·  {icons}"


def _back():
    return [
        ui.menu_link("club", tr("‹ Клуб", "‹ Club", "‹ 俱乐部")),
        ui.menu_link("home", ui.HOME),
    ]


def _animal(profile):
    page = ui.menu(profile, "")
    page.keyboard.inline_keyboard.insert(
        -1,
        [
            ui.menu_link(
                "collection", tr("🐾 Редкие зверьки", "🐾 Rare animals", "🐾 稀有动物"), "primary"
            )
        ],
    )
    return page


def _awards(counts):
    title = tr("Достижения", "Achievements", "成就")
    items = []
    tasks = []
    for goal in GOALS:
        icon = players.RARE_ANIMALS[goal.pet][0]
        current = min(counts[goal.metric], goal.target)
        items.append((icon, tr(*goal.name), current, goal.target))
        mark = "✓" if goal.unlocked(counts) else f"{current}/{goal.target}"
        tasks.append(f"{icon}  {tr(*goal.task)}  <b>{mark}</b>")
    body = (
        f"🥇 <b>{title}</b>\n\n"
        + tr(
            "За каждую цель получишь зверька для новых партий.",
            "Each goal unlocks an animal for future games.",
            "完成每个目标即可解锁一只动物，用于新对局。",
        )
        + "\n\n"
        + "\n".join(tasks)
        + "\n\n<i>"
        + tr(
            "Учитываются только завершённые партии на счёт.",
            "Only completed ranked games count.",
            "仅统计已完成的计分对局。",
        )
        + "</i>"
    )
    rows = [
        [
            ui.menu_link(
                "collection", tr("🐾 Моя коллекция", "🐾 My collection", "🐾 我的收藏"), "primary"
            )
        ],
        [
            ui.menu_link("week", tr("📅 Моя неделя", "📅 My week", "📅 本周战绩")),
            ui.menu_link("stats", t("🏆 Результаты")),
        ],
        _back(),
    ]
    return ui.Screen(reward_art.achievements(title, items), body, ui.markup(rows))


def _collection(profile, counts):
    key = profile.get("animal")
    title = tr("Редкие зверьки", "Rare animals", "稀有动物")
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
    prompt = (
        tr(
            "Выбери зверька для новых партий. В начатых играх значок сохранится.",
            "Pick an animal for new games. Current games keep their icons.",
            "为新对局选择动物。进行中的对局保留原图标。",
        )
        if buttons
        else tr(
            "Выиграй первую партию на счёт, чтобы открыть сову.",
            "Win your first ranked game to unlock the owl.",
            "赢得第一局计分游戏即可解锁猫头鹰。",
        )
    )
    body = (
        f"🐾 <b>{title}</b>  ·  {len(buttons)}/{len(items)}\n\n"
        + tr("Сейчас", "Selected", "当前")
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
                    tr("🥇 Условия и прогресс", "🥇 Goals and progress", "🥇 目标与进度"),
                    "primary" if not buttons else None,
                )
            ],
            [ui.menu_link("animal", tr("🐾 Обычные зверьки", "🐾 Common animals", "🐾 普通动物"))],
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
    title = (
        tr("Моя неделя", "My week", "本周战绩")
        if current
        else tr("Итоги недели", "Weekly recap", "每周回顾")
    )
    end = start + timedelta(days=6)
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    date_span = tr(
        f"{start:%d.%m} → {end:%d.%m.%Y}",
        f"{start.day} {months[start.month - 1]} → {end.day} {months[end.month - 1]} {end.year}",
        f"{start.year}年{start.month}月{start.day}日 → {end.month}月{end.day}日",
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
            tr("Всего партий", "Games", "总场次")
            + f"  <b>{stats.played}</b>\n"
            + t(
                "Победы <b>{}</b>  ·  Поражения <b>{}</b>  ·  Ничьи <b>{}</b>",
                stats.wins,
                stats.losses,
                stats.draws,
            )
            + "\n\n"
            + tr("Дней с играми", "Active days", "活跃天数")
            + f"  <b>{sum(1 for n in days if n)}</b> / 7\n"
            + tr("Разных игр", "Different games", "游戏种类")
            + f"  <b>{len(games)}</b>"
        )
        key, count = games.most_common(1)[0]
        if game := GAMES.get(key):
            body += "\n\n" + tr("Чаще всего", "Most played", "最常玩")
            body += f"  ·  {game.icon} <b>{escape(loc.title(game))}</b>  × {count}"
            rows.append([ui.menu_link("game." + key, f"{game.icon} {loc.title(game)}", "primary")])
    else:
        body += tr(
            "За эти дни нет завершённых партий на счёт.",
            "No ranked games finished during this period.",
            "这段时间没有已完成的计分对局。",
        )
        rows.append([ui.choose(caption="🤝 Позвать друга")])
    rows.extend(
        [
            [
                ui.menu_link("week.prev", tr("‹ Прошлая неделя", "‹ Last week", "‹ 上周"))
                if current
                else ui.menu_link("week", tr("Эта неделя ›", "This week ›", "本周 ›")),
                ui.menu_link("alerts", tr("🔔 Уведомления", "🔔 Alerts", "🔔 提醒")),
            ],
            [
                ui.menu_link("awards", tr("🥇 Достижения", "🥇 Achievements", "🥇 成就")),
                ui.menu_link("stats", t("🏆 Результаты")),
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
