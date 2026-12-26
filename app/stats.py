"""Private result cards. Lifetime totals survive partial or expired match history."""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC
from html import escape

from PIL import ImageDraw

from app import picture, ui
from app.catalog import GAMES

_LIST_SIZE = 6
_RECENT_SIZE = 4
# A stable, viewer-specific link does not need to carry the other player's Telegram ID.
# Authentication comes from the uid predicate on every query, never from this label.
_PAIR_TOKEN = "left(md5(uid::text || '/' || opponent_uid::text), 16)"
_PAIR_ORDER = "played DESC, last_played DESC, opponent_uid"
_CHRONOLOGY = "played_at DESC, match_id DESC, version DESC"
_WHERE = "uid=$1 AND ($2::text IS NULL OR game=$2) AND ($3::bigint IS NULL OR opponent_uid=$3)"


@dataclass(frozen=True)
class Record:
    played: int
    wins: int
    draws: int = 0

    @property
    def losses(self):
        return self.played - self.wins - self.draws

    @property
    def rate(self):
        return round(100 * self.wins / self.played) if self.played else 0


def _total(rows):
    return Record(*(sum(row[k] for row in rows) for k in ("played", "wins", "draws")))


def _name(raw):
    cleaned = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", raw or "")
    return cleaned.strip()[:19] or "Игрок"


def _game(key):
    game = GAMES.get(key)
    return f"{game.icon} {game.title}" if game else "🎲 Игра из архива"


def _team(key):
    game = GAMES.get(key)
    return key in ("clues", "keys") or bool(game and game.category == "coop")


def _chart(title: str, theme: str, record: Record) -> bytes:
    """The same cover canvas and type as the game catalogue, with actual outcome proportions."""
    image = picture.background(448, picture.THEMES[theme]).copy()
    draw = ImageDraw.Draw(image)
    picture.label(image, 48, 72, "ИГРУШЕК.НЕТ", width=244)
    picture.text(image, title, 45, 161, 68, width=515)
    picture.text(image, f"Всего партий  ·  {record.played}", 49, 233, 34, picture.PALE, 500, face="Bold")
    metrics = (
        ("Победы", record.wins, picture.MINT),
        ("Поражения", record.losses, picture.CORAL),
        ("Ничьи", record.draws, picture.GOLD),
    )
    start = -90
    for (label, value, color), x in zip(metrics, (49, 218, 438), strict=True):
        picture.text(image, str(value), x, 325, 55, color, 145)
        picture.text(image, label, x, 381, 31, picture.BRIGHT, 190, face="Bold")
        if value:
            end = start + 360 * value / record.played
            draw.arc((593, 61, 919, 387), start, end, fill=color, width=30)
            start = end
    picture.text(image, f"{record.rate}%", 756, 202, 76, picture.BRIGHT, 224, "m")
    picture.text(image, "побед", 756, 269, 33, picture.PALE, 215, "m", face="Bold")
    return picture.jpeg(image)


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
            _chart(self.title, self.theme, self.record)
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
    rows.append([ui.menu_link("stats", "‹ Результаты"), _home()])


def _page(index, count, size):
    pages = max(1, (count + size - 1) // size)
    return min(index, pages - 1), pages


def _breakdown(total, team):
    items = [
        f"Победы <b>{total.wins}</b>  ·  Поражения <b>{total.losses}</b>  ·  Ничьи <b>{total.draws}</b>",
        f"Доля побед  <b>{total.rate}%</b>  ·  Всего партий  <b>{total.played}</b>",
    ]
    if team.played:
        if team.played < total.played:
            items.append(
                f"⚔️ Друг против друга  ·  побед {total.wins - team.wins} из {total.played - team.played}"
            )
        items.append(f"🤝 Вместе  ·  общих побед {team.wins} из {team.played}")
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
        return "<i>Серии и встречи появятся после первой партии с историей.</i>"
    result = f"🔥 <b>Победы подряд</b>\nСейчас  {run['current_wins'] or 0}  ·  Рекорд  {run['best']}"
    if recorded < played:
        result += f"\n<i>В истории {recorded} из {played} партий. Серии и встречи считаются по ним.</i>"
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
    labels = {"win": "Победа", "loss": "Поражение", "draw": "Ничья"}
    lines = []
    for event in records:
        outcome = labels[event["outcome"]]
        if event["coop"]:
            outcome = "Общая победа" if event["outcome"] == "win" else "Общее поражение"
        if event["retired_uid"] is not None:
            other = "напарник" if event["coop"] else "соперник"
            outcome += " · ты сдался" if event["surrendered"] else f" · {other} сдался"
        title = [_game(event["game"])] if with_game else []
        if with_name:
            title.append(escape(_name(event["opponent_name"])))
        moment = event["played_at"].astimezone(UTC).strftime("%d.%m.%y %H:%M")
        lines.append(f"<b>{'  ·  '.join(title)}</b>\n{outcome}  ·  {moment}")
    return "\n\n".join(lines)


async def _overview(conn, uid, scores):
    total = _total(scores)
    if not total.played:
        return _Page(
            "Мои результаты",
            "Первая партия впереди",
            "🏆 <b>Мои результаты</b>\n\nЗаверши первую партию с другом. Здесь появятся победы, "
            "серии и история встреч.\n\n<i>Тренировки с ботом не учитываются.</i>",
            [[ui.choose(caption="🤝 Позвать друга")], [ui.menu_link("cat.all.0", "Все игры"), _home()]],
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
    frequent = f"🎯 <b>Чаще всего</b>\n{favorite}"
    if top:
        frequent += f"\nС кем  ·  {escape(_name(top['opponent_name']))}  ·  встреч {top['played']}"
    lines = [
        "🏆 <b>Мои результаты</b>",
        _breakdown(total, team),
        await _streak(conn, uid, total.played),
        frequent,
        "<i>Тренировки с ботом не учитываются.</i>",
    ]
    rows = [
        [ui.menu_link("stats.recent.0", "🕘 Последние партии", "primary")],
        [ui.menu_link("stats.games.0", "🎮 По играм"), ui.menu_link("stats.people.0", "🤝 Встречи")],
        [ui.menu_link("cat.all.0", "Все игры"), _home()],
    ]
    return _Page("Мои результаты", "", "\n\n".join(lines), rows, record=total)


async def _history(conn, uid, index):
    count = await conn.fetchval("SELECT count(*) FROM player_history WHERE uid=$1", uid)
    page, pages = _page(index, count, _RECENT_SIZE)
    events = await _recent(conn, uid, _RECENT_SIZE, page * _RECENT_SIZE)
    body = "🕘 <b>Последние партии</b>\n\n"
    body += _events(events) + "\n\n<i>Время по UTC.</i>" if events else "Записей пока нет."
    rows = []
    _nav(rows, "stats.recent", page, pages)
    return _Page("Последние партии", f"Страница {page + 1} из {pages}", body, rows, "🕘", "word")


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
        section, title, icon = "people", "Встречи", "🤝"
        explanation = "Выбери игрока, чтобы посмотреть ваши дуэли и общие победы."
    else:
        page, pages = _page(index, len(scores), _LIST_SIZE)
        items = scores[page * _LIST_SIZE : (page + 1) * _LIST_SIZE]
        section, title, icon = "games", "По играм", "🎮"
        explanation = "Выбери игру, чтобы посмотреть свои результаты и последние партии."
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
    hint = f"{explanation}\n\n<i>На кнопках — победы / партии. Больше партий — выше в списке.</i>"
    body += hint if items else "Записей пока нет."
    _nav(rows, f"stats.{section}", page, pages)
    return _Page(
        title, f"Страница {page + 1} из {pages}", body, rows, icon, "coop" if people else "board"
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
        title, theme = "Личные встречи", "coop"
        heading = "🤝 " + escape(_name(pair["opponent_name"]))
        total = Record(pair["played"], pair["wins"], pair["draws"])
        team = Record(pair["coop_played"], pair["coop_wins"])
        peer, game = pair["opponent_uid"], None
        section, back = "people", "‹ Встречи"
    else:
        score = next((r for r in scores if r["game"] == token), None)
        if not score:
            return await _listing(conn, uid, index, scores, False)
        g = GAMES.get(token)
        title, theme = (g.title, g.category) if g else ("Архив", "board")
        heading = _game(token)
        total = _total([score])
        team = total if _team(token) else Record(0, 0)
        peer, game = None, token
        section, back = "games", "‹ По играм"
        if g:
            rows.append([ui.choose(g.key, "🤝 Позвать друга"), ui.menu_link(f"game.{g.key}", "Правила")])
    info = [
        f"<b>{heading}</b>",
        _breakdown(total, team),
        await _streak(conn, uid, total.played, game, peer),
    ]
    recent = await _recent(conn, uid, 3, game=game, peer=peer)
    if recent:
        info.append(
            "<b>Последние партии</b>  ·  UTC\n" + _events(recent, with_name=not people, with_game=people)
        )
    rows.append(
        [ui.menu_link(f"stats.{section}.{index}", back), ui.menu_link("stats", "Результаты"), _home()]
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
