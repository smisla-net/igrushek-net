"""Private result cards. Lifetime totals survive partial or expired match history."""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC

from app import locales as loc
from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.graphics import picture
from app.locales import t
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
    return cleaned.strip()[:19] or t("Игрок")


def _game(key):
    game = GAMES.get(key)
    return f"{game.icon} {loc.title(game)}" if game else t("🎲 Игра из архива")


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
    rows.append([ui.menu_link("stats", t("‹ Результаты")), _home()])


def _page(index, count, size):
    pages = max(1, (count + size - 1) // size)
    return min(index, pages - 1), pages


def _breakdown(total, team):
    items = [
        t(
            "Победы <b>{}</b>  ·  Поражения <b>{}</b>  ·  Ничьи <b>{}</b>",
            total.wins,
            total.losses,
            total.draws,
        ),
        t("Доля побед  <b>{}%</b>  ·  Всего партий  <b>{}</b>", total.rate, total.played),
    ]
    if team.played:
        if team.played < total.played:
            items.append(
                t(
                    "⚔️ Друг против друга  ·  побед {} из {}",
                    total.wins - team.wins,
                    total.played - team.played,
                )
            )
        items.append(t("🤝 Вместе  ·  общих побед {} из {}", team.wins, team.played))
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
        return t("<i>Серии и встречи появятся после первой партии с историей.</i>")
    result = t(
        "🔥 <b>Победы подряд</b>\nСейчас  {}  ·  Рекорд  {}", run["current_wins"] or 0, run["best"]
    )
    if recorded < played:
        result += t(
            "\n<i>В истории {} из {} партий. Серии и встречи считаются по ним.</i>", recorded, played
        )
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
    labels = {"win": t("Победа"), "loss": t("Поражение"), "draw": t("Ничья")}
    lines = []
    for event in records:
        outcome = labels[event["outcome"]]
        if event["coop"]:
            outcome = t("Общая победа") if event["outcome"] == "win" else t("Общее поражение")
        if event["retired_uid"] is not None:
            other = t("напарник") if event["coop"] else t("соперник")
            outcome += t(" · ты сдался") if event["surrendered"] else t(" · {} сдался", other)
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
            t("Мои результаты"),
            t("Первая партия впереди"),
            t(
                "🏆 <b>Мои результаты</b>\n\nЗаверши первую партию с другом. Здесь появятся победы, серии и история встреч.\n\n<i>Тренировки с ботом не учитываются.</i>"
            ),
            [
                [ui.choose(caption=t("🤝 Позвать друга"))],
                [ui.menu_link("animal", t("🐾 Мой зверёк")), ui.menu_link("cards", t("🔒 Мои партии"))],
                [ui.menu_link("cat.all.0", t("Все игры")), _home()],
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
    frequent = t("🎯 <b>Чаще всего</b>\n{}", favorite)
    if top:
        frequent += t(
            "\nС кем  ·  {}  ·  встреч {}", user_html(_name(top["opponent_name"])), top["played"]
        )
    lines = [
        t("🏆 <b>Мои результаты</b>"),
        _breakdown(total, team),
        await _streak(conn, uid, total.played),
        frequent,
        t("<i>Тренировки с ботом не учитываются.</i>"),
    ]
    rows = [
        [ui.menu_link("animal", t("🐾 Мой зверёк")), ui.menu_link("cards", t("🔒 Мои партии"))],
        [ui.menu_link("stats.recent.0", t("🕘 Последние партии"), "primary")],
        [
            ui.menu_link("stats.games.0", t("🎮 По играм")),
            ui.menu_link("stats.people.0", t("🤝 Встречи")),
        ],
        [ui.menu_link("cat.all.0", t("Все игры")), _home()],
    ]
    return _Page(t("Мои результаты"), "", "\n\n".join(lines), rows, record=total)


async def _history(conn, uid, index):
    count = await conn.fetchval("SELECT count(*) FROM player_history WHERE uid=$1", uid)
    page, pages = _page(index, count, _RECENT_SIZE)
    events = await _recent(conn, uid, _RECENT_SIZE, page * _RECENT_SIZE)
    body = t("🕘 <b>Последние партии</b>\n\n")
    body += _events(events) + t("\n\n<i>Время по UTC.</i>") if events else t("Записей пока нет.")
    rows = []
    _nav(rows, "stats.recent", page, pages)
    return _Page(t("Последние партии"), t("Страница {} из {}", page + 1, pages), body, rows, "🕘", "word")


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
        section, title, icon = "people", t("Встречи"), "🤝"
        explanation = t("Выбери игрока, чтобы посмотреть ваши дуэли и общие победы.")
    else:
        page, pages = _page(index, len(scores), _LIST_SIZE)
        items = scores[page * _LIST_SIZE : (page + 1) * _LIST_SIZE]
        section, title, icon = "games", t("По играм"), "🎮"
        explanation = t("Выбери игру, чтобы посмотреть свои результаты и последние партии.")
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
    hint = t("{}\n\n<i>На кнопках указаны победы и число партий. Сверху больше партий.</i>", explanation)
    body += hint if items else t("Записей пока нет.")
    _nav(rows, f"stats.{section}", page, pages)
    return _Page(
        title, t("Страница {} из {}", page + 1, pages), body, rows, icon, "coop" if people else "board"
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
        title, theme = t("Личные встречи"), "coop"
        heading = "🤝 " + user_html(_name(pair["opponent_name"]))
        total = Record(pair["played"], pair["wins"], pair["draws"])
        team = Record(pair["coop_played"], pair["coop_wins"])
        peer, game = pair["opponent_uid"], None
        section, back = "people", t("‹ Встречи")
    else:
        score = next((r for r in scores if r["game"] == token), None)
        if not score:
            return await _listing(conn, uid, index, scores, False)
        g = GAMES.get(token)
        title, theme = (loc.title(g), g.category) if g else (t("Архив"), "board")
        heading = _game(token)
        total = _total([score])
        team = total if _team(token) else Record(0, 0)
        peer, game = None, token
        section, back = "games", t("‹ По играм")
        if g:
            rows.append(
                [ui.choose(g.key, t("🤝 Позвать друга")), ui.menu_link(f"game.{g.key}", t("Правила"))]
            )
    info = [
        f"<b>{heading}</b>",
        _breakdown(total, team),
        await _streak(conn, uid, total.played, game, peer),
    ]
    recent = await _recent(conn, uid, 3, game=game, peer=peer)
    if recent:
        info.append(
            t("<b>Последние партии</b>  ·  UTC\n")
            + _events(recent, with_name=not people, with_game=people)
        )
    rows.append(
        [ui.menu_link(f"stats.{section}.{index}", back), ui.menu_link("stats", t("Результаты")), _home()]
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
