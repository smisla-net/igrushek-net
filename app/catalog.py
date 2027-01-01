"""Registry, search and training opponents. Modules own their game state."""

import random
import re
from copy import deepcopy

from app import locales as loc
from app.games import arcade, boards, duels, tactics
from app.locales.resources import read
from app.model import Game, Invalid

ALL = [*boards.GAMES, *duels.GAMES, *tactics.GAMES, *arcade.GAMES]
GAMES = {g.key: g for g in ALL}
if len(ALL) != len(GAMES):
    raise RuntimeError("Duplicate game key")
ALIASES = read("shared", "aliases")
_SECTION_ALIASES = {
    alias: section for section, names in read("shared", "search")["sections"].items() for alias in names
}
POPULAR = [
    "fleet",
    "ttt",
    "wave",
    "rps",
    "chess",
    "radio",
    "clues",
    "four",
    "bullets",
    "mines",
    "draughts",
    "pairs",
]
TRAIN = {
    "twenty",
    "letters",
    "pool",
    "tttfour",
    "gomoku",
    "unique",
    "balloon",
    "snake",
    "merge",
    "courier",
    "ferry",
    "trail",
    "ttt",
    "tttfive",
    "echo",
    "misere",
    "four",
    "rps",
    "elements",
    "bullets",
    "nim",
    "fleet",
    "auction",
    "tug",
    "reversi",
    "pairs",
    "capture",
    "mines",
    "boxes",
    "cipher",
    "chess",
    "draughts",
    "giveaway",
    "bluff",
}


def normalize(text):
    text = text.casefold().replace("ё", "е").replace("\ufe0f", "")
    text = re.sub(r"(?<=\d)[xх×](?=\d)", "х", text)
    return " ".join(re.sub(r"[-.,·!?:/]+", " ", text).split())


# Search public copy only. Names outrank aliases, aliases outrank descriptions.
_INDEX = {
    g.key: (
        normalize(loc.title(g)),
        normalize(f"{g.key} {g.icon} {ALIASES.get(g.key, '')}"),
        normalize(loc.summary(g)),
    )
    for g in ALL
}


def search(q):
    phrase = normalize(q)
    if phrase in GAMES:
        return [GAMES[phrase]]
    # Telegram category buttons use tagged, disjoint catalogue shelves. Plain
    # searches keep the broader "together" and "words" filters, including hybrids.
    tag, _, remaining = phrase.partition(" ")
    category = _SECTION_ALIASES.get(tag[1:]) if tag.startswith("#") else None
    if category:
        phrase = remaining
        if phrase in GAMES:
            game = GAMES[phrase]
            return [game] if game.category == category else []
    sections = {
        "coop": lambda g: g.cooperative,
        "duel": lambda g: not g.cooperative,
        "word": lambda g: g.category == "word" or g.key in {"wave", "fifth"},
        "board": lambda g: g.category == "board",
    }
    section = None
    for alias, key in _SECTION_ALIASES.items():
        if phrase == alias or phrase.startswith(alias + " "):
            section = sections[key]
            phrase = phrase[len(alias) :].strip()
            break
    words = phrase.split()
    hits = []
    for g in ALL:
        if (category and g.category != category) or (section and not section(g)):
            continue
        title, aliases, description = _INDEX[g.key]
        if words and (loc.language() != "ru" or re.search(r"[a-z\u3400-\u9fff]", phrase)):
            copy = loc.games()[g.key].COPY[g.key]
            names = [normalize(info[0]) for info in copy.values()]
            if phrase in names:
                title = phrase
            else:
                aliases += " " + " ".join(names)
            description += " " + " ".join(normalize(info[1]) for info in copy.values())
        line = f"{title} {aliases} {description}"
        if all(w in line for w in words):
            rank = (
                0
                if not words or title == phrase
                else 1
                if phrase in title
                else 2
                if phrase in aliases
                else 3
            )
            priority = POPULAR.index(g.key) if g.key in POPULAR else len(POPULAR)
            hits.append(((rank, priority), g))
    return [g for _, g in sorted(hits, key=lambda hit: hit[0])]


def next_games(page: int) -> list[Game]:
    """The same order as an empty inline query, nine games per screen."""
    return search("")[page * 9 : page * 9 + 9]


def train(game: Game, state: dict):
    """Play a legal button move, including multi-stage decisions. No inspection of hidden targets."""
    for _ in range(64):
        if "result" in state:
            return
        if "pending" in state:
            if state["pending"][1] is not None or state["pending"][0] is None:
                return
        elif state.get("turn", 0) != 1:
            return
        options = [
            a
            for row in game.view(state).rows
            for _, a in row
            if not a.startswith("?") and a not in ("-", "input", "flag", "private")
        ]
        random.shuffle(options)
        if "cancel" in options and len(options) > 1:
            options.remove("cancel")
        if game.key in ("cipher", "unique") and "undo" in options:
            options.remove("undo")
        duels.order_training(game.key, state, options)
        move = tactics.training_move(game.key, state, options)
        if move in options:
            options.remove(move)
            options.insert(0, move)
        best = None
        best_score = -10000
        for action in options:
            test = deepcopy(state)
            try:
                game.play(test, 1, action)
            except Invalid:
                continue
            if game.key not in (
                "ttt",
                "tttfour",
                "tttfive",
                "gomoku",
                "four",
                "echo",
                "misere",
                "reversi",
            ):
                best = test
                break
            score = 0
            if "result" in test:
                score = {0: -100, 1: 500, 2: 10}.get(test["result"], 0)
            elif game.key == "reversi":
                score = test.get("board", []).count(1)
            else:
                for reply in options:
                    response = deepcopy(test)
                    try:
                        game.play(response, 0, reply)
                    except Invalid:
                        continue
                    if response.get("result") == 0:
                        score -= 10
            if score > best_score:
                best_score, best = score, test
        if best is None:
            raise Invalid(loc.msg("play.training_unavailable"))
        state.clear()
        state.update(best)
    raise Invalid(loc.msg("play.move_limit"))
