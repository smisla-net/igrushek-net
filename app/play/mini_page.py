"""Use one set of versioned game actions for Rich HTML and native keyboards."""

import re
from html import escape

from aiogram.types import DisabledButton

from app.delivery.emoji_delivery import literal_text, user_html
from app.locales import msg
from app.play import drafts, ui

# The client's own text colour stays legible on both sides of a Rich
# conversation. Disabled red emoji can almost disappear on dark buttons.
MARK_BUTTONS = ("✕", "◯")
MARK_GAMES = frozenset({"ttt", "tttfour", "echo", "misere"})

# Telegram can return the literal HTML entity for punctuation in a
# <tg-button> payload. Use an ASCII alphabet in the embedded controls.
_PREFIX = r"(g:[A-Za-z0-9_-]{12}:[0-9]{1,8}:)"
_COMMAND = re.compile(
    _PREFIX + r"(?:m\.|&#33;)(cell[0-9]{1,2}|piece[01]|rules|example|tip|sync|give|entry)"
)
_PRIVATE = re.compile(_PREFIX + r"q\.([a-z]{1,20})")
_ALPHABET = "".join(drafts.LAYOUT).lower() + "ё"
_EDITS = {
    **{str(i): c for i, c in enumerate(_ALPHABET)},
    **{k: k for k in ("back", "clear", "del", "ok", "open", "show")},
}
_LETTERS = {v: k for k, v in _EDITS.items()}
_DRAFT = re.compile(_PREFIX + r"d\.([0-9]{1,2}|[a-z]{2,5})")
_CHAR = re.compile(_PREFIX + r"d\.u([0-9a-f]{2,4})")
_NATURAL = re.compile(r"[a-z\u4e00-\u9fff]")


def callback_data(data):
    """Decode only embedded controls. The normal turn and ownership checks still apply."""
    if not data or not data.startswith("g:"):
        return data
    if match := _COMMAND.fullmatch(data):
        return match[1] + "!" + match[2]
    if match := _PRIVATE.fullmatch(data):
        return match[1] + "?" + match[2]
    if (match := _DRAFT.fullmatch(data)) and match[2] in _EDITS:
        return match[1] + "~" + _EDITS[match[2]]
    if match := _CHAR.fullmatch(data):
        letter = chr(int(match[2], 16))
        if _NATURAL.fullmatch(letter):
            return match[1] + "~" + letter
    return data


def _wire(data):
    prefix, _, action = data.rpartition(":")
    if action.startswith("~"):
        key = action[1:]
        code = f"u{ord(key):x}" if _NATURAL.fullmatch(key) else _LETTERS[key]
        data = prefix + ":d." + code
    elif action.startswith(("!", "?")):
        data = prefix + (":m." if action[0] == "!" else ":q.") + action[1:]
    if len(data.encode()) > 64:
        raise ValueError("callback too large")
    return data


def tag(button):
    """Encode only the supported Telegram controls. Labels never become markup."""
    if button.disabled:
        attrs = 'type="disabled"'
    elif button.url:
        attrs = f'type="url" url="{escape(button.url)}"'
    elif button.switch_inline_query_current_chat is not None:
        attrs = f'type="switch_inline_query_current_chat" query="{escape(button.switch_inline_query_current_chat)}"'
    else:
        attrs = f'type="callback_data" data="{escape(_wire(button.callback_data))}"'
    # A Rich card is outgoing for its author and incoming for the opponent.
    # Web K can render "primary" as white on white for the sender and tint
    # success/danger text against an unrelated bubble colour. Let Telegram
    # choose the contrasting foreground. Keep links inline.
    if button.style == "link":
        attrs += ' style="link"'
    label = user_html(button.text) if button.style == "link" else escape(button.text)
    return f"<tg-button {attrs}>{label}</tg-button>"


class Page:
    def __init__(self, m, rich, pair):
        self.rich = rich
        self.overview = rich and m.get("state", {}).get("_mini") == "rich"
        self.pair = pair
        self.key = m["game"]
        self.preview = bool(m.get("preview"))
        self.bot = 0 in m.get("users", ())
        self.training = self.bot and not m.get("inline_id")
        self.prefix = ("d" if self.preview else "g") + f":{m['id']}:{m['version']}:"
        self.blocks = []
        self.keys = []
        self.extra = []

    def button(self, label, action, style=None, *, literal=False):
        # Web K also renders primary *native* buttons with a white foreground
        # on a white background for the author. Use the default chat palette
        # on both surfaces. Confirm and resign keep their semantic colours.
        if style == "primary":
            style = None
        if literal and self.rich and style != "link":
            label = literal_text(label)
        if action == "-":
            return ui.btn(label, disabled=DisabledButton(), style=style)
        if action == "input" and self.preview:
            return ui.btn(label, self.prefix + "!entry")
        if action == "input":
            _, mid, rev, _ = self.prefix.split(":")
            return ui.btn(
                label, style=style, switch_inline_query_current_chat=f"{msg('play.move')} {mid} {rev} "
            )
        return ui.btn(label, self.prefix + action, style)

    def tile(self, label, action):
        """Keep aligned icons at the same width whether or not the bot has Premium."""
        if action == "-":
            return user_html(label)
        return tag(self.button(label, action, "link"))

    def line(self, *lines, gap=False):
        if not lines:
            return
        if not self.rich:
            self.blocks.append("\n".join(lines))
            return
        # Web K places consecutive paragraphs flush against one another.
        content = "<br>".join(lines)
        if gap and self.blocks and self.blocks[-1].endswith("</p>"):
            self.blocks[-1] = self.blocks[-1][:-4] + "<br><br>" + content + "</p>"
        else:
            self.blocks.append(f"<p>{content}</p>")

    def row(self, buttons):
        if self.rich:
            self.blocks.append("<tg-button-row>" + "".join(map(tag, buttons)) + "</tg-button-row>")
        else:
            self.keys.append(buttons)

    def history(self, title, lines):
        """An on-device disclosure never alters a turn or the other player's screen."""
        if not self.rich or not lines:
            return
        self.blocks.append(f"<details><summary>{escape(title)}</summary>")
        self.line(*lines)
        self.blocks.append("</details>")

    def inline(self, buttons):
        if self.rich:
            self.line(" ".join(map(tag, buttons)))
        else:
            self.keys.append(buttons)

    def grid(self, rows):
        """Use one centered strip per row. Web K reserves 96px per table cell."""
        body = "".join(f'<tr><td align="center">{row}</td></tr>' for row in rows)
        self.blocks.append(f"<table striped compact>{body}</table>")

    def screen(self):
        return ui.Screen(b"", ("" if self.rich else "\n\n").join(self.blocks), ui.markup(self.keys))
