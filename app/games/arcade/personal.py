"""Personal progress and button guidance, with no access to puzzle answers."""

from app.model import Game, State

from . import pipes, snake

KEYS: frozenset[str] = frozenset({"slide", "pipes", "snake", "sudoku", "merge"})


def _location(i: int, size: int) -> str:
    row, col = divmod(i, size)
    return f"ряд {row + 1}, столбец {col + 1}"


def hint(game: Game, state: State, seat: int) -> str:
    """Rows are counted from the top, columns from the left, for both players."""
    active = state["turn"] == seat
    press = "Нажми" if active else "В свой ход нажми"
    match game.key:
        case "slide":
            placed = sum(tile == i + 1 for i, tile in enumerate(state["board"]))
            progress = f"На месте {placed} из 8 плиток. Ходов осталось {state['remaining']}."
            if not active and state["remaining"] == 1:
                return f"{progress}\nВ свой ход напарник может сдвинуть ещё одну плитку."
            return (
                f"{progress}\n"
                f"{press} плитку со стрелкой. Расставь числа по порядку, оставь пустую клетку внизу справа."
            )
        case "pipes":
            wet = pipes._flow(state)
            progress = f"С водой · {len(wet)} из 16 клеток. Ходов осталось {state['remaining']}."
            if not active and state["remaining"] == 1:
                return f"{progress}\nВ свой ход напарник может повернуть ещё одну трубу."
            if state["sink"] in wet:
                return f"{progress}\nРосток уже полит. {press} трубу, чтобы подключить сухой участок."
            return f"{progress}\n{press} трубу для поворота на 90° ↻. Соедини 💧 и 🌱 через все клетки."
        case "snake":
            body = state["snakes"][seat]
            if not active and state["remaining"] == 1:
                return f"Твоя змейка {snake.HEAD[seat]} · яблок {len(body) - 3} из 4.\nВ свой ход соперник сделает последний шаг."
            return (
                f"Голова твоей змейки {snake.HEAD[seat]} · {_location(body[0], 7)}. Яблок {len(body) - 3} из 4.\n"
                f"{press} стрелку к зелёной клетке. Собери 4 🍎 или запри соперника."
            )
        case "sudoku":
            pos = state["selected"]
            if active and pos >= 0:
                action = "Выбери цифру для 🔵 в ряду под полем."
            else:
                action = f"{press} «+», затем цифру от 1 до 4."
            return (
                f"Твои очки · {state['scores'][seat]}. Набери больше соперника.\n{action} "
                "В строке, столбце и блоке 2×2 цифры не повторяются."
            )
        case "merge":
            pos = state["selected"]
            if active and pos >= 0:
                value = state["board"][pos]
                action = f"Выбрано 🔵 {value}. Нажми 🟢 рядом. За пару +{value * 2}."
            else:
                action = f"{press} число с 🟢, затем такое же рядом. Сумма пойдёт в твой счёт."
            return f"Твои очки · {state['scores'][seat]}. Набери больше соперника.\n{action}"
        case _:
            raise ValueError(f"Unknown arcade game {game.key!r}")
