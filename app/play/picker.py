"""Private, owner-bound inline navigation with Telegram's native result scrolling."""

import re
from dataclasses import dataclass

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db
from app import locales as loc
from app.catalog import GAMES, TRAIN, search
from app.clock import MSK
from app.club import stats
from app.locales import LANGUAGES, msg
from app.management import admin, audience, directory
from app.play import layouts, rooms, ui

BATCH = 50
CHOICE = re.compile(r"pick:([A-Za-z0-9_-]{12}):([0-9]{1,2})")
_SECTIONS = (
    "catalog",
    "bot",
    "fav",
    "cards",
    "players",
    "history",
    "rivals",
    "pairs",
    "scores",
    "views",
    "custom",
)
_TAGS = {
    "#" + loc.lookup(language, "nav.query_" + key): key for language in LANGUAGES for key in _SECTIONS
}


@dataclass(frozen=True)
class Item:
    title: str
    detail: str
    target: str
    icon: str | None = None


class Results(list):
    """next_offset is opaque to clients and only affects this uncached answer."""

    next_offset = ""


def section(phrase):
    tag, _, query = phrase.strip().partition(" ")
    return _TAGS.get(tag.casefold()), query.strip()


def _allowed(profile, key):
    if not profile or not profile["can_message"] or not profile["screen"]:
        return False
    page = profile["page"]
    if key in ("views", "custom"):
        return page == "layout"
    if key == "players":
        return audience.admin(profile["uid"]) and (
            page in ("admin.home", "admin.find", "admin.find.missing") or page.startswith("admin.person.")
        )
    return not page.startswith("admin.")


def _games(profile, key, query):
    found = search(query)
    if key == "fav":
        favorites = profile["fav"]
        found = sorted(
            (game for game in found if game.key in favorites), key=lambda g: favorites.index(g.key)
        )
    for game in found:
        if key == "bot" and game.key not in TRAIN:
            continue
        dest = "train." if key == "bot" else "game."
        yield Item(loc.title(game), loc.summary(game), dest + game.key, game.key)


def _card(row, uid):
    game = row["game"]
    if row["direct"] and (row["lobby"] or row["contest"]):
        from app.club import contests

        name = rooms.name(row["lobby"]) if row["lobby"] else contests.event_heading(row["contest"])
        people = " · ".join(row["names"])
        route = "room."
    else:
        name = loc.title(GAMES[game])
        people = (
            row["names"][1 - row["users"].index(uid)] if 0 not in row["users"] else msg("nav.bot_title")
        )
        route = "room." if row["direct"] else "hand." if row["inline_id"] else "resume."
    status = msg("nav.your_move" if row["your_move"] else "nav.turn_wait")
    when = row["updated"].astimezone(MSK).strftime("%d.%m %H:%M")
    detail = f"{status} · {msg('nav.steps', row['steps'])} · {when} {msg('nav.msk')}"
    return Item(f"{name} · {people}", detail, route + row["id"], game)


def _record(row):
    return msg("nav.record", wins=row["wins"], played=row["played"])


async def _records(conn, uid, key):
    if key == "cards":
        start = 0
        while rows := await db.active_games(conn, uid, start, BATCH + 1):
            for row in rows:
                yield _card(row, uid)
            start += len(rows)
            if len(rows) <= BATCH:
                break
    elif key == "scores":
        rows = await conn.fetch(
            "SELECT game,played,wins FROM scores WHERE uid=$1 AND played>0 "
            "ORDER BY played DESC,wins DESC,game",
            uid,
        )
        for row in rows:
            game = row["game"]
            yield Item(stats._game(game), _record(row), f"stats.game.{game}.0", game)
    elif key in ("rivals", "pairs"):
        eligible = (
            (
                "AND NOT EXISTS (SELECT FROM bot_users b WHERE b.uid IN "
                "(pair_stats.uid,opponent_uid) AND b.blocked)"
            )
            if key == "rivals"
            else ""
        )
        async for row in conn.cursor(
            f"""SELECT opponent_name,played,wins,last_played,{stats._PAIR_TOKEN} AS token
                FROM pair_stats WHERE uid=$1 {eligible} ORDER BY {stats._PAIR_ORDER}""",
            uid,
        ):
            target = "challenge." + row["token"] if key == "rivals" else f"stats.pair.{row['token']}.0"
            stamp = row["last_played"].astimezone(MSK).strftime("%d.%m.%Y")
            yield Item(row["opponent_name"] or msg("ui.player"), f"{_record(row)} · {stamp}", target)
    elif key == "history":
        async for row in conn.cursor(
            f"""SELECT game,opponent_name,outcome,played_at,match_id,version FROM player_history
                WHERE uid=$1 ORDER BY {stats._CHRONOLOGY}""",
            uid,
        ):
            game = row["game"]
            other = row["opponent_name"] or msg("ui.player")
            outcome = msg({"win": "ui.win", "loss": "ui.loss", "draw": "ui.draw_2"}[row["outcome"]])
            stamp = row["played_at"].astimezone(MSK).strftime("%d.%m.%Y %H:%M")
            yield Item(
                f"{stats._game(game)} · {other}",
                f"{outcome} · {stamp} {msg('nav.msk')}",
                f"stats.event.{row['match_id']}.{row['version']}",
                game,
            )


async def _items(conn, p, key, query, offset):
    if key in ("views", "custom"):
        defaults = await conn.fetchval("SELECT " + layouts.RECOMMENDATIONS)
        return [
            Item(
                loc.title(game),
                layouts.description(p, game.key, defaults) + " · " + loc.summary(game),
                "look." + game.key,
                game.key,
            )
            for game in search(query)
            if key == "views" or game.key in layouts.overrides(p)
        ][offset : offset + BATCH + 1]
    if key in ("catalog", "bot", "fav"):
        return list(_games(p, key, query))[offset : offset + BATCH + 1]
    items = []
    if key == "players":
        async for row in directory.find(conn, p["uid"], query, offset, BATCH + 1):
            status = msg("admin.blocked" if row["blocked"] else "admin.allowed")
            info = msg(
                "admin.player_preview",
                lang=LANGUAGES[row["lang"]],
                status=status,
                seen=row["last_seen"].astimezone(MSK).strftime("%d.%m.%Y %H:%M"),
            )
            if row["username"]:
                info = f"@{row['username']} · {info}"
            items.append(Item(f"{row['name']} · {row['uid']}", info, f"admin.person.{row['uid']}"))
        return items
    words = query.casefold().split()
    async for item in _records(conn, p["uid"], key):
        haystack = f"{item.title} {item.detail} {item.icon or ''}".casefold()
        if not all(word in haystack for word in words):
            continue
        if offset:
            offset -= 1
            continue
        items.append(item)
        if len(items) > BATCH:
            break
    return items


async def results(pool, q, thumbs, key, query):
    # Telegram calls the private chat *with this very bot* "sender".
    # "private" is a conversation with somebody else. Never mix the two.
    if (
        getattr(q, "chat_type", None) != "sender"
        or key == "players"
        and not audience.admin(q.from_user.id)
    ):
        return []
    cursor = getattr(q, "offset", "") or "0"
    if not re.fullmatch("[0-9]{1,8}", cursor):
        return []
    uid, offset = q.from_user.id, int(cursor)
    async with pool.acquire() as conn, conn.transaction():
        p = await conn.fetchrow(
            """SELECT uid,page,screen,updated,can_message,fav,classic_boards,layout_mode,layout_games,settings_locale
               FROM profiles WHERE uid=$1 AND bot_id=$2""",
            uid,
            db.source_bot.get(),
        )
        if not _allowed(p, key):
            return []
        lang = p["settings_locale"] if key in ("views", "custom") else None
        with loc.using(lang or loc.language()):
            items = await _items(conn, p, key, query, offset)
        if not items:
            if offset:
                return []
            return [
                InlineQueryResultArticle(
                    id="none",
                    title=msg("nav.no_results"),
                    description=msg("nav.no_match"),
                    input_message_content=InputTextMessageContent(message_text=msg("nav.no_match")),
                )
            ]
        code = db.code()
        await conn.execute(
            """INSERT INTO panel_picks(code,owner,screen,revision,targets)
                        VALUES($1,$2,$3,$4,$5)""",
            code,
            uid,
            p["screen"],
            p["updated"],
            [item.target for item in items[:BATCH]],
        )
    rows = Results()
    for n, item in enumerate(items[:BATCH]):
        handle = f"pick:{code}:{n}"
        # Even a forwarded or cached result contains no public profile or match data.
        rows.append(
            InlineQueryResultArticle(
                id=handle,
                title=item.title[:110],
                description=item.detail[:220],
                thumbnail_url=thumbs.get(item.icon),
                input_message_content=InputTextMessageContent(message_text=msg("nav.private_pick")),
                reply_markup=ui.markup([[ui.btn(msg("nav.open"), handle)]]),
            )
        )
    if len(items) > BATCH:
        rows.next_offset = str(offset + BATCH)
    return rows


async def choose(conn, user, handle):
    from app.play.service import navigate

    match = CHOICE.fullmatch(handle)
    if not match:
        return False
    # ChosenInlineResult and the incoming via_bot message may race. Lock the profile
    # first, then consume only this owner's current, unexpired selection, once.
    p = await conn.fetchrow(
        "SELECT uid,page,screen,updated,can_message FROM profiles WHERE uid=$1 AND bot_id=$2 FOR UPDATE",
        user.id,
        db.source_bot.get(),
    )
    if not p or not p["can_message"]:
        return False
    target = await conn.fetchval(
        """DELETE FROM panel_picks WHERE owner=$1 AND code=$2 AND screen=$3
             AND revision=$4 AND created > now()-interval '10 minutes' AND targets[$5] IS NOT NULL
             RETURNING targets[$5]""",
        user.id,
        match[1],
        p["screen"],
        p["updated"],
        int(match[2]) + 1,
    )
    if not target:
        return False
    if target.startswith("admin.person."):
        if not _allowed(p, "players"):
            return False
        await admin.show(conn, user.id, target.removeprefix("admin."), picked=True)
    else:
        if not _allowed(p, "views" if target.startswith("look.") else "catalog"):
            return False
        await navigate(conn, user, target, p["screen"], picked=True)
    return True
