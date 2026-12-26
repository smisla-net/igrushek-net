"""Registry, search and training opponents. Modules own their game state."""

import random
from copy import deepcopy

from app.games import arcade, boards, duels, tactics
from app.model import Game, Invalid

ALL = [*boards.GAMES, *duels.GAMES, *tactics.GAMES, *arcade.GAMES]
GAMES = {g.key: g for g in ALL}
if len(ALL) != len(GAMES):
    raise RuntimeError("Duplicate game key")
ALIASES = {
    "snake": "змейка змеи змейки",
    "wave": "ассоциации одно на двоих",
    "merge": "цифры числа",
    "keys": "вордли угадай ключи wordly wordle",
    "twenty": "21 блэкджек очко",
    "cipher": "быки коровы код",
    "pairs": "мемори",
    "nim": "спички",
    "letters": "виселица буквы",
    "bluff": "блеф кубик",
    "ttt": "xo хo хо крестики нолики",
    "fleet": "корабли battleship море",
    "four": "4 в ряд connect",
    "rps": "кнб цуефа",
    "chess": "chess",
    "clues": "word слово вордли",
    "draughts": "шашки",
    "mines": "сапер сапёр",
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


def search(q):
    words = q.lower().replace("ё", "е").strip().split()

    def matches(g):
        line = f"{g.key} {g.title} {ALIASES.get(g.key, '')} {g.summary}".lower().replace("ё", "е")
        return all(w in line for w in words)

    if q in GAMES:
        return [GAMES[q]]
    return sorted(
        filter(matches, ALL), key=lambda g: POPULAR.index(g.key) if g.key in POPULAR else len(POPULAR)
    )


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
            if not a.startswith("?") and a not in ("-", "input")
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
            raise Invalid("Тренировка недоступна. Попробуйте партию с другом.")
        state.clear()
        state.update(best)
    raise Invalid("Слишком длинная серия. Попробуйте другой ход.")
