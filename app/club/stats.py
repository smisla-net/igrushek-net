"""Private result cards. Lifetime totals survive partial or expired match history."""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC

from app import locales as loc
from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import msg
from app.model import Record
from app.play import ui

_LIST_SIZE = 6
_RECENT_SIZE = 4
# A stable, viewer-specific link does not need to carry the other player's Telegram ID.
# Authentication comes from the uid predicate on every query, never from this label.
_PAIR_TOKEN = "left(md5(uid::text || '/' || opponent_uid::text), 16)"
_PAIR_ORDER = "played DESC, last_played DESC, opponent_uid"
_CHRONOLOGY = "played_at DESC, match_id DESC, version DESC"
_WHERE = "uid=$1 AND ($2::text IS NULL OR game=$2) AND ($3::bigint IS NULL OR opponent_uid=$3)"


def _total(rows):
    return Record(*(sum(row[k] for row in rows) for k in ("played", "wins", "draws")))


def _name(raw):
    cleaned = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", raw or "")
    return cleaned.strip()[:19] or msg("ui.player")


def _game(key):
    game = GAMES.get(key)
    return f"{game.icon} {loc.title(game)}" if game else msg("ui.archived_game")


def _team(key):
    game = GAMES.get(key)
    return bool(game and game.cooperative)


@dataclass
class _Page:
    title: str
    subtitle: str
    body: str
    rows: list
    icon: str = "🏆"
    theme: str = "duel"
    record: Record | None = None

    def render(self):
        image = (
            picture.chart(self.title, self.record)
            if self.record and self.record.played
            else picture.cover(self.title, self.subtitle, self.icon, self.theme)
        )
        # A page may change after every match, and can never reuse another player's upload.
        return ui.Screen(image, self.body, ui.markup(self.rows))


def _home():
    return ui.menu_link("home", ui.HOME)


def _nav(rows, prefix, page, pages):
    if pages > 1:
        rows.append(
            [
                ui.menu_link(f"{prefix}.{(page - 1) % pages}", "‹"),
                ui.btn(f"{page + 1} / {pages}", "-"),
                ui.menu_link(f"{prefix}.{(page + 1) % pages}", "›"),
            ]
        )
    rows.append([ui.menu_link("stats", msg("ui.results_2")), _home()])


def _page(index, count, size):
    pages = max(1, (count + size - 1) // size)
    return min(index, pages - 1), pages


def _breakdown(total, team):
    items = [
        msg("ui.wins_losses_draws", total.wins, total.losses, total.draws),
        msg("ui.win_rate_games", total.rate, total.played),
    ]
    if team.played:
        if team.played < total.played:
            items.append(msg("ui.duels_won_of", total.wins - team.wins, total.played - team.played))
        items.append(msg("ui.co_op_won_of", team.wins, team.played))
    return "\n".join(items)


async def _streak(conn, uid, played, game=None, peer=None):
    # A non-win ends a run. Group zero contains only the latest consecutive wins.
    run = await conn.fetchrow(
        f"""
        WITH runs AS (
          SELECT outcome, count(*) FILTER (WHERE outcome <> 'win')
            OVER (ORDER BY {_CHRONOLOGY} ROWS UNBOUNDED PRECEDING) AS segment
          FROM player_history WHERE {_WHERE}
        ), counts AS (
          SELECT segment, count(*) AS games, count(*) FILTER (WHERE outcome='win') AS victories
          FROM runs GROUP BY segment
        )
        SELECT sum(games) AS recorded, max(victories) AS best,
               max(victories) FILTER (WHERE segment=0) AS current_wins
        FROM counts
        """,
        uid,
        game,
        peer,
    )
    recorded = int(run["recorded"] or 0)
    if not recorded:
        return msg("ui.play_a_recorded_game_to")
    result = msg("ui.win_streak_current_best", run["current_wins"] or 0, run["best"])
    if recorded < played:
        result += msg("ui.history_covers_of_games_streaks", recorded, played)
    return result


async def _recent(conn, uid, limit, offset=0, *, game=None, peer=None):
    return await conn.fetch(
        f"""
        SELECT game, opponent_name, played_at, outcome, coop, surrendered, retired_uid
        FROM player_history WHERE {_WHERE}
        ORDER BY {_CHRONOLOGY} LIMIT $4 OFFSET $5
        """,
        uid,
        game,
        peer,
        limit,
        offset,
    )


def _events(records, *, with_name=True, with_game=True):
    if not records:
        return ""
    labels = {"win": msg("ui.win"), "loss": msg("ui.loss"), "draw": msg("ui.draw_2")}
    lines = []
    for event in records:
        outcome = labels[event["outcome"]]
        if event["coop"]:
            outcome = msg("ui.team_win") if event["outcome"] == "win" else msg("ui.team_loss")
        if event["retired_uid"] is not None:
            other = msg("ui.teammate_2") if event["coop"] else msg("ui.opponent_2")
            outcome += msg("ui.you_resigned") if event["surrendered"] else msg("ui.resigned_2", other)
        title = [_game(event["game"])] if with_game else []
        if with_name:
            title.append(user_html(_name(event["opponent_name"])))
        moment = event["played_at"].astimezone(UTC).strftime("%d.%m.%y %H:%M")
        lines.append(f"<b>{'  ·  '.join(title)}</b>\n{outcome}  ·  {moment}")
    return "\n\n".join(lines)


async def _overview(conn, uid, scores):
    total = _total(scores)
    if not total.played:
        return _Page(
            msg("ui.my_results"),
            msg("ui.your_first_game_awaits"),
            msg("ui.my_results_finish_a_game"),
            [
                [ui.choose(caption=msg("ui.invite_a_friend"))],
                [
                    ui.menu_link("animal", msg("ui.my_animal_2")),
                    ui.menu_link("cards", msg("ui.my_games")),
                ],
                [ui.menu_link("cat.all.0", msg("ui.all_games")), _home()],
            ],
        )
    team = _total([row for row in scores if _team(row["game"])])
    top = await conn.fetchrow(
        f"""
        SELECT opponent_name, played FROM pair_stats WHERE uid=$1
        ORDER BY {_PAIR_ORDER} LIMIT 1
        """,
        uid,
    )
    favorite = f"{_game(scores[0]['game'])}  ·  {scores[0]['played']}"
    frequent = msg("ui.most_played", favorite)
    if top:
        frequent += msg("ui.with_games", user_html(_name(top["opponent_name"])), top["played"])
    lines = [
        msg("ui.my_results_2"),
        _breakdown(total, team),
        await _streak(conn, uid, total.played),
        frequent,
        msg("ui.practice_with_the_bot_does"),
    ]
    rows = [
        [ui.menu_link("animal", msg("ui.my_animal_2")), ui.menu_link("cards", msg("ui.my_games"))],
        [ui.menu_link("stats.recent.0", msg("ui.recent_games"), "primary")],
        [
            ui.menu_link("stats.games.0", msg("ui.by_game")),
            ui.menu_link("stats.people.0", msg("ui.players")),
        ],
        [ui.menu_link("cat.all.0", msg("ui.all_games")), _home()],
    ]
    return _Page(msg("ui.my_results"), "", "\n\n".join(lines), rows, record=total)


async def _history(conn, uid, index):
    count = await conn.fetchval("SELECT count(*) FROM player_history WHERE uid=$1", uid)
    page, pages = _page(index, count, _RECENT_SIZE)
    events = await _recent(conn, uid, _RECENT_SIZE, page * _RECENT_SIZE)
    body = msg("ui.recent_games_2")
    body += _events(events) + msg("ui.times_in_utc") if events else msg("ui.no_games_recorded_yet")
    rows = []
    _nav(rows, "stats.recent", page, pages)
    return _Page(msg("ui.recent_games_3"), msg("ui.page_of", page + 1, pages), body, rows, "🕘", "word")


async def _listing(conn, uid, index, scores, people):
    if people:
        count = await conn.fetchval("SELECT count(*) FROM pair_stats WHERE uid=$1", uid)
        page, pages = _page(index, count, _LIST_SIZE)
        items = await conn.fetch(
            f"""
            SELECT opponent_name, played, wins, {_PAIR_TOKEN} AS token
            FROM pair_stats WHERE uid=$1 ORDER BY {_PAIR_ORDER} LIMIT $2 OFFSET $3
            """,
            uid,
            _LIST_SIZE,
            page * _LIST_SIZE,
        )
        section, title, icon = "people", msg("ui.players_2"), "🤝"
        explanation = msg("ui.pick_a_player_to_see")
    else:
        page, pages = _page(index, len(scores), _LIST_SIZE)
        items = scores[page * _LIST_SIZE : (page + 1) * _LIST_SIZE]
        section, title, icon = "games", msg("ui.by_game_2"), "🎮"
        explanation = msg("ui.pick_a_game_for_results")
    rows = []
    for row in items:
        if people:
            label = _name(row["opponent_name"])
            target = f"stats.pair.{row['token']}.{page}"
        else:
            label = _game(row["game"])
            target = f"stats.game.{row['game']}.{page}"
        rows.append([ui.menu_link(target, f"{label}  ·  {row['wins']} / {row['played']}")])
    body = f"{icon} <b>{title}</b>\n\n"
    hint = msg("ui.buttons_show_wins_games_sorted", explanation)
    body += hint if items else msg("ui.no_games_recorded_yet")
    _nav(rows, f"stats.{section}", page, pages)
    return _Page(
        title, msg("ui.page_of", page + 1, pages), body, rows, icon, "coop" if people else "board"
    )


async def _details(conn, uid, token, index, scores, people):
    rows = []
    if people:
        pair = await conn.fetchrow(
            f"""
            SELECT * FROM pair_stats WHERE uid=$1 AND {_PAIR_TOKEN}=$2
            """,
            uid,
            token,
        )
        if not pair:
            return await _listing(conn, uid, index, scores, True)
        title, theme = msg("ui.head_to_head"), "coop"
        heading = "🤝 " + user_html(_name(pair["opponent_name"]))
        total = Record(pair["played"], pair["wins"], pair["draws"])
        team = Record(pair["coop_played"], pair["coop_wins"])
        peer, game = pair["opponent_uid"], None
        section, back = "people", msg("ui.players_3")
    else:
        score = next((r for r in scores if r["game"] == token), None)
        if not score:
            return await _listing(conn, uid, index, scores, False)
        g = GAMES.get(token)
        title, theme = (loc.title(g), g.category) if g else (msg("ui.archive"), "board")
        heading = _game(token)
        total = _total([score])
        team = total if _team(token) else Record(0, 0)
        peer, game = None, token
        section, back = "games", msg("ui.by_game_3")
        if g:
            rows.append(
                [
                    ui.choose(g.key, msg("ui.invite_a_friend")),
                    ui.menu_link(f"game.{g.key}", msg("ui.rules")),
                ]
            )
    info = [
        f"<b>{heading}</b>",
        _breakdown(total, team),
        await _streak(conn, uid, total.played, game, peer),
    ]
    recent = await _recent(conn, uid, 3, game=game, peer=peer)
    if recent:
        info.append(msg("ui.recent_games_utc") + _events(recent, with_name=not people, with_game=people))
    rows.append(
        [
            ui.menu_link(f"stats.{section}.{index}", back),
            ui.menu_link("stats", msg("ui.results_3")),
            _home(),
        ]
    )
    return _Page(title, "", "\n\n".join(info), rows, theme=theme, record=total)


async def _load(conn, uid, page):
    if match := re.fullmatch(r"stats\.recent\.([0-9]{1,7})", page):
        return await _history(conn, uid, int(match[1]))
    people = page.startswith(("stats.people.", "stats.pair."))
    scores = (
        []
        if people
        else await conn.fetch(
            """
        SELECT game,played,wins,draws FROM scores WHERE uid=$1 AND played>0
        ORDER BY played DESC,wins DESC,game
        """,
            uid,
        )
    )
    if match := re.fullmatch(r"stats\.(games|people)\.([0-9]{1,7})", page):
        return await _listing(conn, uid, int(match[2]), scores, people)
    if match := re.fullmatch(r"stats\.(game|pair)\.([a-z0-9]{1,16})\.([0-9]{1,7})", page):
        return await _details(conn, uid, match[2], int(match[3]), scores, people)
    if people:
        return await _listing(conn, uid, 0, scores, True)
    return await _overview(conn, uid, scores)


async def profile(pool, uid: int, page: str = "stats") -> ui.Screen:
    """Read a consistent snapshot, then render without holding a DB connection or the event loop."""
    async with pool.acquire() as conn, conn.transaction(isolation="repeatable_read", readonly=True):
        data = await _load(conn, uid, page)
    return await asyncio.to_thread(data.render)
