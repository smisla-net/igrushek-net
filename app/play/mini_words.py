"""Word games. A draft is visible only in the callback to the person typing it."""

from html import escape

from app import locales as loc
from app.delivery.emoji_delivery import user_html
from app.locales import msg
from app.play import drafts, mini_photo
from app.play.mini_page import tag


def guide(key):
    return msg("mini_words.guide." + key)


def _keyboard(page, rows):
    # A shared control cannot say which of the two players has typed a letter.
    # Never derive a label, colour or action from the private drafts.
    if page.rich:
        lines = [" ".join(tag(page.button(label, action)) for label, action in row) for row in rows]
        page.grid(lines)
    else:
        for row in rows:
            page.row([page.button(letter, action) for letter, action in row])


def _input(page, state):
    # Some clients skip a second tap while a callback is still in flight.
    # Allow one inline choice for a whole word. Keep the receipt-free keyboard
    # inside a local disclosure so opening it cannot disrupt the other player.
    if page.preview:
        page.line(msg("mini.settings.demo_input"), gap=True)
    elif page.training:
        page.line(msg("ui.or_send_a_word_in").strip(), gap=True)
        if error := state.get("_input_error"):
            page.line("⚠️ " + escape(loc.translate(page.key, error)))
    else:
        page.line(msg("mini_words.choose"), gap=True)
        page.row([page.button(msg("mini_words.type"), "input", "primary")])
    if page.rich:
        page.blocks.append(f"<details><summary>{msg('mini_words.by_letter')}</summary>")
    page.line(msg("mini_words.wait"))
    rows = [[(c, "~" + c.lower()) for c in row] for row in drafts.layout(state)]
    _keyboard(page, rows)
    page.inline(
        [
            *([page.button("Ё", "~ё")] if "_lexicon" not in state else []),
            page.button("⌫", "~del"),
            page.button(msg("mini_words.clear"), "~clear"),
            page.button(msg("mini_words.draft"), "~show"),
        ]
    )
    page.row([page.button(msg("mini_words.confirm"), "~ok", "success")])
    if page.rich:
        page.blocks.append("</details>")


def _pattern(cells):
    return " ".join(escape(c.removeprefix("🟩")) or "□" for c in cells)


def _wave(page, view, state, done):
    # The pending reply and both drafts belong to their authors. Only a
    # jointly revealed pair can enter the history, including at game end.
    a, b = map(user_html, view.lines[:2])
    if not page.overview:
        if state["used"]:
            left, right = page.pair.icons
            words = f"{left} <b>{a}</b> · {right} <b>{b}</b>"
        else:
            words = f"<b>{a} + {b}</b>"
        page.line(words, escape(view.lines[2]), gap=True)
    else:
        page.line(escape(view.lines[2]))
    if done:
        if not page.rich:
            page.line(*(user_html(f"{x} · {y}") for x, y in mini_photo.past_pairs(state)))
        return

    page.line(msg("mini_words.link" if not state["used"] else "mini_words.again"))
    if page.overview:
        page.line(msg("mini.settings.demo_input" if page.preview else "mini.photo.choose_word"))
        if state["used"]:
            page.extra.append(page.button(msg("mini_words.past"), "?past"))
        return
    page.line(msg("mini_words.wait"))
    for row in drafts.layout(state):
        page.keys.append([page.button(c, "~" + c.lower()) for c in row])
    tools = [
        *([page.button("Ё", "~ё")] if "_lexicon" not in state else []),
        page.button("⌫", "~del"),
        page.button(msg("mini_words.reset"), "~clear"),
    ]
    if state["used"]:
        tools.append(page.button(msg("mini_words.past"), "?past"))
    page.keys.append(tools)
    page.keys.append(
        [
            *([] if page.preview else [page.button(msg("mini.photo.word"), "input")]),
            page.button(msg("mini_words.draft"), "~show"),
            page.button(msg("mini_words.confirm"), "~ok", "success"),
        ]
    )


def _clues(page, view, state, done):
    if done:
        page.line(*map(escape, view.status.splitlines()), gap=True)
        return
    count = len(state["cleared"])
    length = len(state["cards"][count][0])
    page.line(msg("mini_words.round", sum(state["cleared"]), count + 1, length), gap=True)
    if state["last"]:
        page.line(escape(loc.translate("clues", state["last"])))
    # Exactly the hints that the public View has already revealed.
    visible = view.status.splitlines()[-state["revealed"] :]
    page.line(*map(escape, visible), gap=True)
    page.line(msg("mini_words.guess", 4 - state["revealed"]), gap=True)
    _input(page, state)


def _keys(page, view, state, done):
    if done:
        page.line(*map(escape, view.status.splitlines()), gap=True)
        return
    page.line(escape(view.lines[0]), f"<b>{_pattern(view.grid[0][1:])}</b>", gap=True)
    if state["attempts"]:
        page.line(msg("mini_words.miss", user_html(state["attempts"][-1])))
    if len(state["attempts"]) >= 2:
        page.line(escape(view.lines[1]))
    page.line(msg("mini_words.share"), gap=True)
    page.inline([page.button(msg("mini_words.key"), "?key", "primary")])
    _input(page, state)


def _letters(page, view, state, done):
    page.line(
        escape(view.lines[1]), f"{escape(view.lines[0])} · <b>{_pattern(view.grid[0])}</b>", gap=True
    )
    if state["last"]:
        page.line(user_html(page.pair.translate(loc.translate("letters", state["last"]))))
    if done:
        return
    if state.get("_typing"):
        page.line(msg("mini_words.spell", len(view.grid[0])), gap=True)
        page.inline([page.button(msg("mini_words.back"), "~back")])
        _input(page, state)
        return
    page.line(msg("mini_words.pick"), gap=True)
    _keyboard(page, view.rows[:4])
    if drafts.enabled(view):
        left = state["guesses"][state["turn"]]
        page.row([page.button(msg("mini_words.solve", left), "~open", "primary")])


_RENDERERS = {"wave": _wave, "letters": _letters, "clues": _clues, "keys": _keys}
GAMES = frozenset(_RENDERERS)


def render(page, view, state, done):
    if "_retired" not in state:
        _RENDERERS[page.key](page, view, state, done)
