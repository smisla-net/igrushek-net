"""Searchable player profiles. No dashboard addresses, drafts, message text or match state."""

from app.catalog import GAMES
from app.clock import MSK
from app.locales import LANGUAGES, msg, title
from app.management import audience
from app.play import layouts, players

# Keep the shape of the admin card and its search index in sync. None for p.uid means
# this player has only used inline mode and has never opened a private chat.
PLAYER = """
 SELECT u.*, coalesce(u.preference,u.telegram_lang) AS lang, p.name AS profile_name,
        n.name AS last_name, p.news, p.animal, p.fav, p.auto_cards, p.classic_boards, p.layout_mode, p.layout_games,
        p.can_message, p.turn_alerts, p.weekly, p.challenges,
        coalesce(s.played,0) AS played, coalesce(s.wins,0) AS wins,
        coalesce(s.draws,0) AS draws, s.games
 FROM bot_users u LEFT JOIN profiles p USING(uid) LEFT JOIN player_names n USING(uid)
 LEFT JOIN LATERAL (
   SELECT sum(played) AS played,sum(wins) AS wins,sum(draws) AS draws,array_agg(game) AS games
   FROM scores WHERE uid=u.uid
 ) s ON true
"""


def state(value):
    return msg("admin.on" if value else "admin.off")


FIELDS = {
    "news": "nav.news",
    "auto_cards": "nav.auto_cards",
    "can_message": "admin.dm",
    "turn_alerts": "club.your_turn",
    "weekly": "club.weekly_recap",
    "challenges": "club.challenges",
}


def labels(row):
    for key, ref in FIELDS.items():
        if row[key] is not None:
            yield f"{msg(ref)} {state(row[key])}"


def details(row):
    settings = []
    if row["can_message"] is not None:
        settings += [players.animal_label(row["animal"]), audience.layout_name(row)]
        settings += [
            f"{msg(ref)} {state(row[key])}"
            for key, ref in FIELDS.items()
            if key not in {"news", "can_message"}
        ]
    return msg(
        "admin.profile_notes",
        joined=row["first_seen"].astimezone(MSK),
        dm=state(row["can_message"]),
        telegram=LANGUAGES[row["telegram_lang"]],
        settings="  ·  ".join(settings),
    ).rstrip()


def index(row):
    yield from (
        row["name"],
        f"@{row['username']}" if row.get("username") else None,
        row["profile_name"],
        row["last_name"],
        row["uid"],
        row["telegram_lang"],
        row["preference"],
        LANGUAGES[row["lang"]],
        LANGUAGES[row["telegram_lang"]],
        row["animal"],
        players.animal_label(row["animal"]),
        audience.layout_name(row),
        *(
            f"{title(GAMES[key])} {layouts.label(mode)}"
            for key, mode in layouts.overrides(row).items()
            if key in GAMES and mode in layouts.CHOICES
        ),
        row["played"],
        row["wins"],
        row["draws"],
        row["played"] - row["wins"] - row["draws"],
        msg("admin.blocked" if row["blocked"] else "admin.allowed"),
    )
    if not row["preference"]:
        yield msg("admin.auto")
    for field in ("first_seen", "last_seen"):
        stamp = row[field].astimezone(MSK)
        yield stamp.strftime("%d.%m.%Y %H:%M %Y-%m-%d")
    for key in (row["fav"] or []) + (row["games"] or []):
        yield key
        if key in GAMES:
            yield title(GAMES[key])
    yield from labels(row)


def matches(row, query):
    # Keep related switch terms together, e.g. a reminder cannot match the news filter.
    for key, ref in FIELDS.items():
        for flag in (True, False):
            phrase = f"{msg(ref)} {state(flag)}".casefold()
            if phrase in query:
                if row[key] is not flag:
                    return False
                query = query.replace(phrase, " ")
    searchable = " ".join(str(v) for v in index(row) if v is not None).casefold()
    for word in query.split():
        field, sep, value = word.partition("=")
        if sep and field in (*FIELDS, "blocked", "classic_boards"):
            if row[field] is None or str(row[field]).lower() != value:
                return False
        elif word not in searchable:
            return False
    return True


async def find(conn, owner, query, offset, limit):
    """Stream indexed recency order. Do not read all players to fill the first screen."""
    if not audience.admin(owner):
        return
    query = " ".join(query.casefold().split())
    # Keep paired settings together: a disabled newsletter and an enabled
    # reminder must not match the combined filter “news on”.
    async for row in conn.cursor(PLAYER + " ORDER BY u.last_seen DESC,u.uid", prefetch=64):
        if query and not matches(row, query):
            continue
        if offset:
            offset -= 1
            continue
        yield row
        limit -= 1
        if not limit:
            return
