"""Private club, featured games, personal discovery and repeat invitations."""

import asyncio
import re
from collections import Counter
from datetime import UTC, date, datetime
from html import escape
from math import log2

from app import locales as loc
from app.catalog import GAMES, POPULAR, TRAIN
from app.club import stats
from app.delivery.emoji_delivery import user_html
from app.graphics import discovery_art as art
from app.locales import msg
from app.model import Game
from app.play import ui

# A shared UTC rotation alternates themes. No Russian keyboard or vocabulary required.
_DAILY = (
    "fleet",
    "four",
    "twenty",
    "radio",
    "misere",
    "pairs",
    "ferry",
    "chess",
    "slide",
    "rps",
    "capture",
    "tttfour",
    "cipher",
    "giveaway",
    "fake",
    "stars",
    "boxes",
    "snake",
    "gomoku",
    "bluff",
    "sudoku",
    "courier",
    "tug",
    "dig",
    "pool",
    "tttfive",
    "auction",
    "reversi",
    "balloon",
    "pipes",
    "echo",
    "unique",
    "mines",
    "elements",
    "draughts",
    "nim",
    "trail",
    "ttt",
    "bullets",
    "merge",
)
_RUSSIAN = {"wave", "clues", "keys", "letters", "fifth"}
_PER_PAGE = 4


def daily(day: date) -> Game:
    """One pick worldwide per UTC day, stable across deploys and worker restarts."""
    return GAMES[_DAILY[day.toordinal() % len(_DAILY)]]


def _back():
    return [ui.menu_link("club", msg("club.club")), ui.menu_link("home", ui.HOME)]


def _club(day):
    game = daily(day)
    heading = msg("club.game_club")
    intro = msg("club.challenge_a_friend_to_a")
    spotlight = msg("club.game_of_the_day")
    body = (
        f"🎮 <b>{heading}</b>\n\n{intro}\n\n"
        f"📅 <b>{spotlight}</b>  ·  {escape(loc.title(game))}\n{escape(loc.summary(game))}"
    )
    links = [
        [
            ui.menu_link("daily", msg("club.todays_game"), "primary"),
            ui.menu_link("suggestions", msg("club.for_you")),
        ],
        [
            ui.menu_link("series", msg("club.first_to_3")),
            ui.menu_link("party", msg("club.tournament")),
        ],
        [
            ui.menu_link("quick", msg("club.quick_match")),
            ui.menu_link("rivals", msg("club.rivals")),
        ],
        [
            ui.menu_link("awards", msg("club.badges")),
            ui.menu_link("collection", msg("club.collection")),
        ],
        [
            ui.menu_link("week", msg("club.my_week")),
            ui.menu_link("alerts", msg("club.alerts")),
        ],
        [ui.menu_link("home", ui.HOME)],
    ]
    return ui.Screen(art.club(game), body, ui.markup(links))


def _daily(day):
    game = daily(day)
    tag = msg("club.game_of_the_day")
    hint = msg("club.example_move")
    note = msg("club.a_new_game_every_day")
    body = (
        f"{game.icon} <b>{escape(loc.title(game))}</b>  ·  {tag}\n\n{escape(loc.summary(game))}\n\n"
        f"💡 <b>{hint}</b>\n{escape(loc.example(game.key))}\n\n<i>{note}</i>"
    )
    controls = [ui.menu_link("game." + game.key + "/daily", msg("ui.rules"))]
    if game.key in TRAIN:
        controls.append(ui.menu_link("train." + game.key, msg("ui.practice")))
    rows = [[ui.choose(game.key, msg("ui.invite_a_friend"))], controls, _back()]
    return ui.Screen(art.daily(game, day), body, ui.markup(rows))


# A title can share multiple mechanics. E.g. radio combines hidden information
# with navigation, so both fleet and courier can lead to it.
_FAMILIES = (
    {"ttt", "tttfour", "tttfive", "echo", "misere", "four", "gomoku"},
    {"chess", "draughts", "pool", "giveaway", "reversi"},
    {"reversi", "boxes", "capture", "snake"},
    {"fleet", "mines", "trail", "dig", "pairs", "radio"},
    {"cipher", "sudoku", "merge", "nim", "unique", "slide"},
    {"rps", "elements", "bullets", "tug", "unique", "auction", "ferry"},
    {"auction", "bluff", "trail", "fake"},
    {"twenty", "bluff", "balloon", "ferry"},
    {"courier", "snake", "radio", "pipes", "dig"},
    {"slide", "pipes", "stars", "sudoku"},
    {"keys", "letters", "clues", "fifth", "wave"},
)
_FAMILY = {key: {i for i, family in enumerate(_FAMILIES) if key in family} for key in GAMES}


def _recommend(favorites, scores, recent, day):
    """Rank new games by explicit favorites, recent play and long-term interest.

    Saturating the history weight avoids locking a frequent player into one
    game. Limit variants of the same mechanic when there are other options.
    """
    favorites = [k for k in favorites if k in GAMES]
    recent = Counter(k for k in recent if k in GAMES)
    seen = {key for key, n in scores.items() if key in GAMES and n > 0}
    interests = {
        key: (10 if key in favorites else 0)
        + min(5, log2(1 + scores.get(key, 0)))
        + min(6, recent[key] * 2)
        for key in GAMES
        if key in seen or key in favorites or key in recent
    }
    # Ties favor familiar games for newcomers and rotate additional picks daily.
    start = day.toordinal() % len(_DAILY)
    offset = day.toordinal() % len(POPULAR)
    order = dict.fromkeys(
        [*POPULAR[offset:], *POPULAR[:offset], *_DAILY[start:], *_DAILY[:start], *GAMES]
    )
    candidates = [key for key in order if loc.language() == "ru" or key not in _RUSSIAN]
    # The daily game already has its own spotlight. Show three more options.
    candidates.remove(daily(day).key)
    picks = []
    used = set()
    neighbors = {
        key: max(
            (k for k in interests if k != key and _FAMILY[k] & _FAMILY[key]),
            key=interests.get,
            default=None,
        )
        for key in candidates
    }

    def rank(key):
        value = interests.get(neighbors[key], 0)
        if used & _FAMILY[key]:
            value -= 12
        return key not in interests, value

    for _ in range(3):
        key = max(candidates, key=rank)
        source = neighbors[key]
        used.update(_FAMILY[key])
        candidates.remove(key)
        if source:
            title = loc.title(GAMES[source])
            if source in favorites:
                reason = msg("club.like_your_favorite", title=title)
            elif source in recent:
                reason = msg("club.like_which_you_played_recently", title=title)
            else:
                reason = msg("club.similar_to", title=title)
        elif key in favorites:
            reason = msg("club.one_of_your_favorites")
        elif key in seen:
            reason = msg("club.play_it_again")
        elif GAMES[key].cooperative:
            reason = msg("club.try_a_co_op_game")
        else:
            reason = msg("club.a_good_place_to_start")
        picks.append((GAMES[key], reason))
    return picks


def _suggestions(picks):
    label = msg("club.for_you_2")
    guide = msg("club.tap_a_game_to_see")
    blocks = [f"🎯 <b>{label}</b>\n\n{guide}"]
    rows = []
    for i, (game, reason) in enumerate(picks, 1):
        title = loc.title(game)
        blocks.append(
            f"<b>{i}. {escape(title)}</b>\n{escape(loc.summary(game))}\n<i>{escape(reason)}</i>"
        )
        rows.append([ui.menu_link("game." + game.key + "/suggestions", f"{game.icon}  {title}")])
    rows.append(_back())
    return ui.Screen(art.picks([g for g, _ in picks]), "\n\n".join(blocks), ui.markup(rows))


async def opponent(conn, uid: int, token: str) -> int | None:
    """A pair label is only useful for the original viewer. Always check membership."""
    if not re.fullmatch("[a-f0-9]{16}", token):
        return None
    return await conn.fetchval(
        f"""
        SELECT opponent_uid FROM pair_stats
        WHERE uid=$1 AND {stats._PAIR_TOKEN}=$2
        AND NOT EXISTS (SELECT FROM bot_users b WHERE b.uid IN (pair_stats.uid,opponent_uid) AND b.blocked)
    """,
        uid,
        token,
    )


async def _page(pool, uid, index):
    records = await pool.fetch(
        f"""
        SELECT opponent_name,played,wins,losses,draws,coop_played,coop_wins,last_played,
               {stats._PAIR_TOKEN} AS token,count(*) OVER () AS total
        FROM pair_stats WHERE uid=$1
        AND NOT EXISTS (SELECT FROM bot_users b WHERE b.uid IN (pair_stats.uid,opponent_uid) AND b.blocked)
        ORDER BY {stats._PAIR_ORDER} LIMIT $2 OFFSET $3
    """,
        uid,
        _PER_PAGE,
        _PER_PAGE * index,
    )
    if not records and index:
        return await _page(pool, uid, 0)
    return _rivals(records, index)


def _rivals(records, index):
    count = records[0]["total"] if records else 0
    title = msg("club.rivals_2")
    rows = []
    blocks = [f"👥 <b>{title}</b>"]
    if records:
        blocks.append(msg("club.tap_a_name_to_challenge"))
    else:
        blocks.append(msg("club.finish_a_ranked_game_with"))
        rows.append([ui.choose(caption=msg("ui.invite_a_friend"))])
    for number, r in enumerate(records, index * _PER_PAGE + 1):
        name = stats._name(r["opponent_name"])
        details = []
        if r["played"] > r["coop_played"]:
            won = r["wins"] - r["coop_wins"]
            lost = r["losses"] - (r["coop_played"] - r["coop_wins"])
            details.append(msg("club.you_won_lost", won=won, lost=lost))
            if r["draws"]:
                details.append(msg("club.draws") + f" {r['draws']}")
        if r["coop_played"]:
            details.append(msg("club.co_op_wins") + f" {r['coop_wins']}/{r['coop_played']}")
        played = msg("club.games")
        stamp = r["last_played"].astimezone(UTC).strftime("%d.%m.%y")
        blocks.append(
            f"<b>{number}. {user_html(name)}</b>  ·  {played} {r['played']}  ·  {stamp}\n"
            + "  ·  ".join(details)
        )
        token = r["token"]
        rows.append(
            [
                ui.menu_link("challenge." + token, f"⚔️ {number}. {name}"),
                ui.btn(msg("club.in_chat"), switch_inline_query=f"vs {token} "),
            ]
        )
    pages = (count + _PER_PAGE - 1) // _PER_PAGE
    if pages > 1:
        rows.append(
            [
                ui.menu_link(f"rivals.{(index - 1) % pages}", "‹"),
                ui.btn(f"{index + 1} / {pages}", "-"),
                ui.menu_link(f"rivals.{(index + 1) % pages}", "›"),
            ]
        )
    rows.append(_back())
    return count, "\n\n".join(blocks), ui.markup(rows)


async def screen(pool, profile, username) -> ui.Screen:
    """Private routes are validated by the controller. Keep PIL work off the event loop."""
    page = profile["page"]
    day = datetime.now(UTC).date()
    if page == "club":
        return await asyncio.to_thread(_club, day)
    if page == "daily":
        return await asyncio.to_thread(_daily, day)
    uid = profile["uid"]
    if page == "suggestions":
        scores = dict(await pool.fetch("SELECT game,played FROM scores WHERE uid=$1", uid))
        recent = await pool.fetch(
            "SELECT game FROM player_history WHERE uid=$1 ORDER BY played_at DESC,match_id DESC,version DESC LIMIT 12",
            uid,
        )
        picks = _recommend(profile["fav"], scores, [row["game"] for row in recent], day)
        return await asyncio.to_thread(_suggestions, picks)
    index = int(page.split(".")[1]) if page.startswith("rivals.") else 0
    count, text, buttons = await _page(pool, uid, index)
    return ui.Screen(await asyncio.to_thread(art.rivals, count), text, buttons)
