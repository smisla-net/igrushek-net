"""Add studio emoji at the last presentation step, after checking Telegram permissions.

Use protect() on user-provided fragments in HTML templates in addition to HTML
escaping. Call either html() or unprotect() on the final message before sending.
In particular, never pass a raw broadcast or player name to html().
"""

import json
import re
from pathlib import Path

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from pydantic import Field

__all__ = ["html", "keyboard", "protect", "unprotect"]

# The export contains string IDs, source glyphs, official Telegram fallback
# emoji and searchable aliases, in that order. The fallback can differ from
# the glyph, notably for each of the chess pieces.
_REGISTRY = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
_ICONS = _REGISTRY["icons"]
_GAMES = _REGISTRY["games"]
_DIGITS = _REGISTRY["digits"]
_KEYS = {
    symbol.replace("\ufe0f", ""): key
    for key, (_, glyph, _, *aliases) in _ICONS.items()
    for symbol in (glyph, *aliases)
}
# The pilot uses the recycling symbol as a compact attempt counter.
_KEYS["♻"] = "ui.sync"
_TAGS = {
    key: f'<tg-emoji emoji-id="{ident}">{fallback}</tg-emoji>'
    for key, (ident, _, fallback, *_) in _ICONS.items()
}

# Keep arrows in coordinates and pipe diagrams, seat placeholders, empty
# squares and separators literal. Aliases such as ‹ and › still work on buttons.
_LITERALS = frozenset("←↑→↓○□①②‹›")
_SYMBOLS = _KEYS.keys() - _LITERALS
_SINGLE = re.escape("".join(sorted(s for s in _SYMBOLS if len(s) == 1)))
_MULTI = "|".join(re.escape(s).replace("\u20e3", "\ufe0f?\u20e3") for s in sorted(_SYMBOLS) if len(s) > 1)
_ICON = rf"(?:{_MULTI}|[{_SINGLE}])\ufe0f?"
# The separator never reaches Telegram. Prefix each protected glyph separately
# so a user can't end a protected range early or hide subsequent template text.
_MARK = "\u2063"
_SHIELD = re.compile(rf"{_MARK}|{_ICON}")
_UNSHIELD = re.compile(rf"{_MARK}({_SHIELD.pattern})")
_GLYPH = re.compile(rf"(?<![{_MARK}\u200d]){_ICON}(?![\u200d\ufe0e\ufe0f🏻-🏿])")


def protect(text: str) -> str:
    """Mark user text as literal, independently of escaping before or after this call."""
    return _SHIELD.sub(lambda m: _MARK + m[0], text)


def unprotect(text: str) -> str:
    """Remove our markers, including on the ordinary non-premium fallback path."""
    return _UNSHIELD.sub(r"\1", text)


# Preserve tags byte for byte, including '>' inside quoted attributes. Leave
# link text alone too, since it often repeats the target or contains a name.
_TAG = re.compile(
    r"""<!--.*?-->|<(?P<close>/)?(?P<name>[a-zA-Z][\w-]*)\b(?:[^<>"']|"[^"]*"|'[^']*')*>|`[^`]*`""",
    re.DOTALL,
)
_VERBATIM = frozenset({"pre", "code", "a", "tg-emoji"})
_ADDRESS = re.compile(r"@|://|(?:mailto|tel|tg):|\.[a-z]{2,}(?:[/?#:]|$)", re.IGNORECASE)
_WORD = re.compile(r"\S+")


def _word(match: re.Match) -> str:
    text = match[0]
    if _ADDRESS.search(text):
        return text
    return _GLYPH.sub(lambda icon: _TAGS[_KEYS[icon[0].replace("\ufe0f", "")]], text)


def html(text: str, *, game_key: str = "") -> str:
    """Decorate plain runs of a trusted Telegram HTML template."""
    # Prefer the exact studio game key in a catalogue header. This also works
    # for a generic controller icon, without changing a training (🤖) header,
    # a normal sentence or an existing tag.
    if game_icon := _GAMES.get(game_key):
        leading, space, rest = text.partition(" ")
        key = _KEYS.get(leading.replace("\ufe0f", ""))
        if rest.startswith("<b>") and key in (game_icon, "ui.game"):
            text = _TAGS[game_icon] + space + rest
    pieces = []
    offset = 0
    skip = None
    for tag in _TAG.finditer(text):
        segment = text[offset : tag.start()]
        pieces.append(segment if skip else _WORD.sub(_word, segment))
        pieces.append(tag[0])
        offset = tag.end()
        name = (tag["name"] or "").lower()
        if tag["close"] and name == skip:
            skip = None
        elif not skip and name in _VERBATIM and not tag["close"] and not tag[0].endswith("/>"):
            skip = name
    tail = text[offset:]
    pieces.append(tail if skip else _WORD.sub(_word, tail))
    return unprotect("".join(pieces))


# Use stable actions rather than Russian, English or Chinese labels. An
# existing leading icon on a menu button takes priority over these defaults.
_MENU = {
    "home": "ui.home",
    "help": "ui.help",
    "settings": "ui.settings",
    "layout.mini": "ui.chat",
    "layout.classic": "ui.keyboard",
    "layout.games": "ui.help",
    "stats": "ui.trophy",
    "animal": "ui.paw",
    "random": "ui.dice",
    "fav": "ui.favorite",
    "cards": "ui.lock",
    "cat.all": "ui.game",
    "cat.board": "ui.pawn-b",
    "cat.coop": "ui.pair",
    "cat.duel": "ui.bolt",
    "cat.word": "ui.chat",
    "cat.fav": "ui.favorite",
    "stats.recent": "ui.time",
    "stats.games": "ui.game",
    "stats.people": "ui.pair",
    "train": "ui.bot",
}
_ACTIONS = {
    "!rules": "ui.book",
    "!example": "emoji.click",
    "!who": "ui.profile",
    "!keys": "ui.keyboard",
    "!rich": "ui.chat",
    "!sync": "ui.sync",
    "!tip": "ui.idea",
    "!give": "emoji.out",
    "!score": "ui.rank",
    "!again": "ui.loading",
    "!accept": "ui.play",
    "!close": "ui.back",
    "!reset": "ui.sync",
    "!prev": "ui.left",
    "!next": "ui.right",
    "?key": "ui.key",
    "?beats": "ui.help",
    "?mine": "ui.numbers",
    "?dice": "ui.dice",
    "?hand": "ui.joker",
    "?map": "ui.map",
    "?fleet": "ui.anchor",
    "?radar": "ui.signal",
    "?ticket": "ui.ticket",
    "?clue": "ui.log",
    "?route": "ui.map",
    "?pick": "ui.pick",
    "?hint": "ui.search",
    "?cards": "ui.pass",
    "?flags": "ui.flag",
    "?code": "ui.pass",
    "?notes": "ui.copy",
    "?past": "ui.log",
    "~open": "ui.keyboard",
    "~back": "ui.back",
    "~clear": "ui.trash",
    "~show": "ui.eye",
    "~ok": "ui.ok",
    "cancel": "ui.back",
    "back": "ui.back",
    "claim": "ui.pair",
    "flag": "ui.flag",
    "all": "ui.coin",
    "hit": "ui.add",
    "stand": "ui.pause",
    "load": "ui.add",
    "shoot": "ui.bang",
    "guard": "ui.shield",
    "pump": "ui.balloon",
    "bank": "ui.save",
    "fact": "ui.verified",
    "fake": "emoji.sus",
    "yes": "emoji.thumb",
    "yes2": "emoji.thumb",
    "no": "emoji.nope",
    "no2": "emoji.nope",
    "ok": "ui.ok",
}
_GESTURES = frozenset(
    {"ui.fist", "ui.scissors", "ui.palm", "ui.fire", "ui.drops", "ui.leaf", "ui.ice", "ui.rock"}
)
_ROUTE = {"ex": "emoji.click", "r": "ui.book", "hr": "ui.book", "j": "ui.play", "news": "ui.mute"}


def _button_key(button: InlineKeyboardButton, candidate: str | None) -> str | None:
    data = button.callback_data or ""
    route, _, value = data.partition(":")
    if data in {"p:news.on", "p:news.off", "p:cards.on", "p:cards.off"} or (
        route == "n"
        and value.partition(".")[0] in {"turn", "weekly", "invite"}
        and value.partition(".")[2] in {"0", "1"}
    ):
        # The action describes the next state. Show the current one.
        return "ui.switch-on" if value.endswith((".off", ".0")) else "ui.switch-off"
    if route == "g":
        # Use an allowlist here. Legal targets and pieces on the actual
        # keyboard must always stay aligned, even when they have text labels.
        action = value.split(":", 2)[-1]
        if action.startswith("!offer."):
            return _GAMES.get(action.partition(".")[2])
        if action.startswith("!pick."):
            return candidate or "ui.game"
        if action.isdecimal() and candidate in _GESTURES:
            return candidate
        if default := _ACTIONS.get(action.partition(".")[0]):
            return candidate or default
        return None
    if route == "p":
        if value.startswith(("room.", "animal.")) and value != "animal.random":
            return None
        if value.startswith(("stats.pair.", "resume.")) or (
            value.startswith("hand.") and candidate != "ui.sync"
        ):
            # These buttons can contain arbitrary player names.
            return None
        if candidate:
            return candidate
        if value.startswith(("game.", "stats.game.")):
            key = value.removeprefix("stats.").partition(".")[2].split("/")[0].split(".")[0]
            return _GAMES.get(key)
        page = value.split(".")
        return _MENU.get(".".join(page[:2])) or _MENU.get(page[0])
    if data == "-":
        return None
    if candidate:
        return candidate
    if button.switch_inline_query is not None:
        return "ui.invite"
    if button.switch_inline_query_current_chat is not None:
        return "ui.out" if button.switch_inline_query_current_chat else "ui.game"
    return _ROUTE.get(route)


def _decorate_button(button: InlineKeyboardButton) -> InlineKeyboardButton:
    if button.icon_custom_emoji_id or button.disabled is not None:
        return button
    text = button.text
    first, _, rest = text.partition(" ")
    candidate = _KEYS.get(first.replace("\ufe0f", ""))
    if candidate:
        text = rest.lstrip()
    elif text.endswith((" ›", " ↗", " ↗️")):
        text, _, last = text.rpartition(" ")
        candidate = _KEYS[last.replace("\ufe0f", "")]
    # Do not hide single-symbol navigation, the animal picker, or any other
    # control that would lose its only visible label.
    if not any(c.isalnum() for c in text):
        return button
    key = _button_key(button, candidate)
    if not key:
        return button
    return button.model_copy(update={"text": text, "icon_custom_emoji_id": _ICONS[key][0]})


class BoardKeyboard(InlineKeyboardMarkup):
    """Local hint for the delivery middleware, never a Telegram field."""

    board_game: str = Field(exclude=True, repr=False)
    black_to_move: bool = Field(default=False, exclude=True, repr=False)


def _board_button(board, button):
    # This function runs only on the custom-emoji copy. On a rights failure
    # the untouched, fully labelled keyboard is sent by StudioDelivery.
    if button.icon_custom_emoji_id or button.disabled is not None:
        return button
    action = (button.callback_data or "").rsplit(":", 1)[-1]
    label = button.text
    game = board.board_game
    if action == "!rich":
        return button.model_copy(update={"icon_custom_emoji_id": _ICONS["ui.eye"][0]})
    if game == "chess":
        piece, _, square = label.partition(" ")
        if piece == "♙" and board.black_to_move:
            piece = "♟"
        if piece in "♔♕♖♗♘♙♚♛♜♝♞♟" and len(piece) == 1 and square and action.startswith(("s", "p")):
            return button.model_copy(
                update={"text": square, "icon_custom_emoji_id": _ICONS[_KEYS[piece]][0]}
            )
        if action.startswith("m") and label.startswith("× "):
            return button.model_copy(update={"icon_custom_emoji_id": _ICONS["ui.target"][0]})
    if game in ("cipher", "four") and action == label and label in _DIGITS:
        icon = _DIGITS[label]
    elif game == "rps" and action in ("0", "1", "2"):
        icon = _ICONS[_KEYS[label.replace("\ufe0f", "")]][0]
    elif game == "mines" and action.startswith(("!cell", "c")):
        icon = _ICONS["ui.flag"][0] if label == "🚩" else _DIGITS.get(label)
    else:
        icon = None
    if icon:
        # InlineKeyboardButton requires non-empty text. Avoid drawing the
        # same number twice in a six-column grid. Never change the callback.
        return button.model_copy(update={"text": "⠀", "icon_custom_emoji_id": icon})
    return _decorate_button(button)


def keyboard(markup: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """Return new rows, preserving callback data, switch queries and all button options."""
    if isinstance(markup, BoardKeyboard):
        rows = [[_board_button(markup, b) for b in row] for row in markup.inline_keyboard]
    else:
        rows = [[_decorate_button(button) for button in row] for row in markup.inline_keyboard]
    return markup.model_copy(update={"inline_keyboard": rows})
