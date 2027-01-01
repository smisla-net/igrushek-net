"""Resolve a shared game's presentation independently of its rules and state."""

from app.catalog import GAMES
from app.locales import msg
from app.model import Invalid

# Keys, not translated names, are stored in profiles and staff recommendations.
MODES = ("mini", "classic")
CHOICES = ("auto", *MODES)
DEFAULTS = {key: "classic" if key == "chess" else "mini" for key in GAMES}
# A single aggregate is small even when every game has a custom recommendation.
RECOMMENDATIONS = "(SELECT jsonb_object_agg(game,mode) FROM game_layout_defaults)"
SETTINGS = ("settings", "language", "layout")
PAGES = ("look.", "demo.", "recommend.", "confirmview.")


def settings_page(page):
    return page in SETTINGS or page.startswith(PAGES)


def base(profile):
    value = profile.get("layout_mode")
    if value in CHOICES:
        return value
    return "classic" if profile.get("classic_boards") else "auto"


def overrides(profile):
    return profile.get("layout_games") or {}


def selection(profile, key):
    mode = overrides(profile).get(key)
    return mode if mode in CHOICES else base(profile)


def suggested(key, defaults):
    value = (defaults or {}).get(key)
    return value if value in MODES else DEFAULTS[key]


def resolve(profile, key, defaults):
    mode = selection(profile, key)
    return suggested(key, defaults) if mode == "auto" else mode


def label(mode):
    return msg("mini.settings." + mode)


def description(profile, key, defaults):
    mode = selection(profile, key)
    name = label(resolve(profile, key, defaults))
    if mode == "auto":
        name = label("auto") + " · " + name
    if key in overrides(profile):
        return "★ " + name
    return name


async def preferences(conn, uid):
    return await conn.fetchrow(
        f"""SELECT p.classic_boards, p.layout_mode, p.layout_games, {RECOMMENDATIONS} AS defaults
            FROM (SELECT $1::bigint AS uid) owner LEFT JOIN profiles p USING(uid)""",
        uid,
    )


async def save(conn, profile, key, mode):
    if key not in GAMES or mode not in (*CHOICES, "inherit"):
        raise Invalid(msg("ui.game_unavailable"))
    choices = dict(overrides(profile))
    if mode == "inherit" or mode == "auto" and base(profile) == "auto":
        choices.pop(key, None)
    else:
        choices[key] = mode
    await conn.execute("UPDATE profiles SET layout_games=$2 WHERE uid=$1", profile["uid"], choices)


async def set_recommendation(conn, key, mode):
    if key not in GAMES or mode not in MODES:
        raise Invalid(msg("ui.game_unavailable"))
    await conn.execute(
        """INSERT INTO game_layout_defaults(game,mode) VALUES($1,$2)
           ON CONFLICT (game) DO UPDATE SET mode=excluded.mode,updated=now()""",
        key,
        mode,
    )
