"""On-card word entry. Only the pressing user's callback receives the draft."""

from app.games.duels import wordsets
from app.locales import language, msg
from app.model import Invalid


def layout(state):
    letters = wordsets.pad(state).upper()
    width = (len(letters) + 3) // 4
    return [letters[i : i + width] for i in range(0, len(letters), width)]


LAYOUT = layout({})


def different_language(m):
    return m["game"] in ("wave", "keys", "letters", "clues", "fifth") and language() != m["state"].get(
        "_lexicon", "ru"
    )


def explain_language(m, text):
    """An invitation fixes the vocabulary even if a player switches their UI."""
    if not text or not different_language(m):
        return text
    deck = m["state"].get("_lexicon", "ru")
    return msg("mini_words.deck." + deck) + "\n" + text


def enabled(view):
    return any(a == "input" for row in view.rows for _, a in row)


def typing(game, state):
    return game.key != "letters" or state.get("_typing", False)


def validate_word(game, state, word):
    """An unfinished clue answer must not use a turn, regardless of the input method."""
    if game.key == "clues":
        answer = state["cards"][len(state["cleared"])][0]
        if len(word) != len(answer):
            raise Invalid(msg("ui.word_length_entered_correct_your", len(answer), len(word)))


def edit(game, state, seat, command):
    """Apply one validated edit under the existing match lock. Return either a hint or a move."""
    if not enabled(game.view(state)) or state.get("turn", seat) != seat:
        raise Invalid(msg("ui.you_cannot_type_right_now"))
    if state.get("pending", [None, None])[seat] is not None:
        raise Invalid(msg("ui.word_accepted_waiting_for_the"))
    if command == "~open" and game.key == "letters" and not typing(game, state):
        state["_typing"] = True
        return "", False
    if not typing(game, state):
        raise Invalid(msg("ui.open_word_entry_first"))
    drafts = state.setdefault("_drafts", ["", ""])
    value = drafts[seat]
    if command == "~back" and game.key == "letters":
        clear(state, seat)
        return "", False
    if command == "~ok":
        if not value and wordsets.minimum(state) == 1:
            raise Invalid(msg("mini_words.empty"))
        if len(value) < wordsets.minimum(state):
            raise Invalid(msg("ui.pick_at_least_two_letters"))
        return "text:" + value, False
    if command == "~show":
        return msg("ui.your_word") + (value.upper() or msg("ui.empty")), True
    if command == "~del":
        value = value[:-1]
    elif command == "~clear":
        value = ""
    elif (
        len(command) == 2
        and command.startswith("~")
        and (command[1] in wordsets.pad(state) or (command[1] == "ё" and "_lexicon" not in state))
    ):
        if len(value) >= 20:
            raise Invalid(msg("ui.20_letters_maximum_delete_a"))
        value += command[1]
    else:
        raise Invalid(msg("ui.pick_a_letter_on_the"))
    drafts[seat] = value
    return "✎ " + (value.upper() or msg("ui.empty_2")), False


def clear(state, seat):
    state.pop("_typing", None)
    if drafts := state.get("_drafts"):
        drafts[seat] = ""
        if not any(drafts):
            del state["_drafts"]
