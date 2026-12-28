"""On-card word entry. Only the pressing user's callback receives the draft."""

import re

from app.locales import t
from app.model import Invalid

LAYOUT = ["АБВГДЕЖЗ", "ИЙКЛМНОП", "РСТУФХЦЧ", "ШЩЪЫЬЭЮЯ"]


def enabled(view):
    return any(a == "input" for row in view.rows for _, a in row)


def typing(game, state):
    return game.key != "letters" or state.get("_typing", False)


def validate_word(game, state, word):
    """An unfinished clue answer must not use a turn, regardless of the input method."""
    if game.key == "clues":
        answer = state["cards"][len(state["cleared"])][0]
        if len(word) != len(answer):
            raise Invalid(
                t(
                    "Длина слова · {}. Сейчас набрано · {}.\n\nИсправь слово. Попытка сохранена.",
                    len(answer),
                    len(word),
                )
            )


def edit(game, state, seat, command):
    """Apply one validated edit under the existing match lock. Return either a hint or a move."""
    if not enabled(game.view(state)) or state.get("turn", seat) != seat:
        raise Invalid(t("Сейчас ввод недоступен."))
    if state.get("pending", [None, None])[seat] is not None:
        raise Invalid(t("Слово уже принято. Ждём второго игрока."))
    if command == "~open" and game.key == "letters" and not typing(game, state):
        state["_typing"] = True
        return "", False
    if not typing(game, state):
        raise Invalid(t("Сначала откройте набор слова."))
    drafts = state.setdefault("_drafts", ["", ""])
    value = drafts[seat]
    if command == "~back" and game.key == "letters":
        clear(state, seat)
        return "", False
    if command == "~ok":
        if len(value) < 2:
            raise Invalid(t("Сначала выберите хотя бы две буквы."))
        return "text:" + value, False
    if command == "~show":
        return t("Ваше слово · ") + (value.upper() or t("пока пусто")), True
    if command == "~del":
        value = value[:-1]
    elif command == "~clear":
        value = ""
    elif re.fullmatch("~[а-яё]", command):
        if len(value) >= 20:
            raise Invalid(t("До 20 букв. Удалите лишние буквы или подтвердите слово."))
        value += command[1]
    else:
        raise Invalid(t("Выберите букву на клавиатуре."))
    drafts[seat] = value
    return "✎ " + (value.upper() or t("Пусто")), False


def clear(state, seat):
    state.pop("_typing", None)
    if drafts := state.get("_drafts"):
        drafts[seat] = ""
        if not any(drafts):
            del state["_drafts"]
