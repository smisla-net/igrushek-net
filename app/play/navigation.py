"""A bounded Back stack for private panels. Only inert destinations can be revisited."""

_PARENTS = {
    "catalog": "home",
    "cat.bot.0": "home",
    "club": "home",
    "settings": "home",
    "sections": "catalog",
    "fav": "catalog",
    "help": "catalog",
    "language": "settings",
    "layout": "settings",
    "alerts": "settings",
    "account": "club",
    "arena": "club",
    "daily": "club",
    "suggestions": "club",
    "cards": "club",
    "rivals": "arena",
    "quick": "arena",
    "series": "arena",
    "party": "arena",
    "stats": "account",
    "week": "account",
    "week.prev": "week",
    "collection": "account",
    "awards": "account",
    "animal": "account",
}


def parent(page):
    if page in _PARENTS:
        return _PARENTS[page]
    if page.startswith("confirmview."):
        return "recommend." + page.split(".")[1]
    if page.startswith(("demo.", "recommend.")):
        return "look." + page.split(".")[1]
    if page.startswith("look."):
        return "layout"
    if page.startswith("game."):
        source = page.partition("/")[2]
        return source if source in _PARENTS else "catalog"
    return {
        "play": "cat.bot.0",
        "hand": "cards",
        "room": "cards",
        "entry": "cards",
        "unavailable": "cards",
        "challenge": "rivals",
        "rivals": "arena",
        "stats": "stats",
        "admin": "settings",
        "find": "catalog",
        "found": "catalog",
        "cat": "catalog",
        "cards": "club",
    }.get(page.partition(".")[0], "home")


def trail(current, previous, target):
    if target == "home":
        return []
    if current == target:
        return previous
    if target in previous:
        return previous[: previous.index(target)]
    # Don't record typed queries, a live game, or an action such as a challenge.
    if current.startswith(("find.", "found.")):
        current = "catalog"
    if current.startswith("game."):
        current = current.partition("/")[0]
    if (
        current in _PARENTS
        or current == "home"
        or current.startswith(("game.", "stats.", "look.", "recommend."))
    ):
        return [*previous[-11:], current]
    return previous
