"""No Telegram or network access. Test the real buttons and studio export."""

import json
from html import escape
from pathlib import Path

import pytest
from aiogram.types import DisabledButton, InlineKeyboardButton, InlineKeyboardMarkup

from app import studio_emoji
from app.catalog import ALL
from app.studio_emoji import html, keyboard, protect, unprotect

DATA = json.loads(Path(studio_emoji.__file__).with_suffix(".json").read_text(encoding="utf-8"))
ICONS = DATA["icons"]


def _tag(key):
    ident, _, fallback, *_ = ICONS[key]
    return f'<tg-emoji emoji-id="{ident}">{fallback}</tg-emoji>'


def _key(label, data=None, **kwargs):
    return InlineKeyboardButton(text=label, callback_data=data, **kwargs)


def _board(*buttons):
    return InlineKeyboardMarkup(inline_keyboard=[list(buttons)])


def test_real_ids_from_published_game_and_reaction_packs():
    assert ICONS["ui.home"][0] == "5296247335179824914"
    assert ICONS["ui.anchor"][0] == "5296350521769114628"
    assert ICONS["emoji.thumb"][0] == "5294482923959923348"
    assert len({entry[0] for entry in ICONS.values()}) == len(ICONS)
    for key, (ident, glyph, *_) in ICONS.items():
        assert key.startswith(("ui.", "emoji.")) and ident.isascii() and ident.isdecimal()
        assert html(glyph) == _tag(key)
        assert html(glyph.replace("\ufe0f", "")) == _tag(key)
        assert html(protect(glyph)) == glyph
        assert unprotect(protect(glyph)) == glyph
    assert html("♔") == '<tg-emoji emoji-id="5296686289427412635">♟️</tg-emoji>'
    assert html("♚") != html("♔")


def test_catalogue_game_icons_match_their_published_keys():
    assert set(DATA["games"]) == {g.key for g in ALL}
    for game in ALL:
        key = DATA["games"][game.key]
        heading = f" <b>{game.title}</b>"
        assert html(game.icon + heading) == _tag(key) + heading
        assert html("🎮" + heading, game_key=game.key) == _tag(key) + heading
        assert html("🤖" + heading, game_key=game.key) == _tag("ui.bot") + heading
        for data in (f"p:game.{game.key}/cat.all.0", f"g:abc:3:!offer.{game.key}"):
            original = _board(_key(f"{game.icon}  {game.title}", data))
            button = keyboard(original).inline_keyboard[0][0]
            assert button.text == game.title
            assert button.icon_custom_emoji_id == ICONS[key][0]
            assert button.callback_data == data


@pytest.mark.parametrize("lang", ["Меню", "Home", "主页"])
def test_markup_preserves_tags_addresses_user_content_and_existing_entities(lang):
    untouched = (
        '<a href="https://example.org/🏠?q=👆&amp;v=1">👆 🏠</a> '
        '<pre><code class="language-🔥">🔥 ＆ 😄</code></pre> '
        "<CODE>🏠 + 👍</CODE> <code>@игра 🎮</code> `🔒 🧩` "
        '<tg-emoji emoji-id="999">🏠</tg-emoji> '
        '<!-- 🏆 --> <i title="⭐ > 2">xyz</i> '
        "https://example.net/🏠?q=⭐ tg://user?id=👍 t.me/🎮/123 @🏆 ui🎮@example.org "
        "┃ ┗ ┛ ━ ┏ ┓ ▧ ① ② □ ○ a1 → h8"
    )
    source = f"⌂ <b>{lang}</b>\n{untouched}\n<i>👍</i>"
    result = html(source)
    assert result == f"{_tag('ui.home')} <b>{lang}</b>\n{untouched}\n<i>{_tag('emoji.thumb')}</i>"
    assert html(result) == result


@pytest.mark.parametrize(
    "name",
    [
        "Иван 🏆",
        "🔥✨元气",
        "🐱 A & B <🎮>",
        "\u2063🔥\u2063\u2063⭐",
        '😎 <a href="⚓">🎮</a> & 🌌',
        "🐨🔥😶‍🌫️",
    ],
)
def test_player_names_do_not_trigger_custom_emoji_or_escape_protection(name):
    for safe in (protect(escape(name)), escape(protect(name))):
        card = f"🐼 <b>{safe}</b> 🏆"
        assert html(card) == f"{_tag('ui.panda')} <b>{escape(name)}</b> {_tag('ui.trophy')}"
        assert unprotect(card) == f"🐼 <b>{escape(name)}</b> 🏆"
    assert unprotect(protect(name)) == name


def test_unknown_emoji_and_skin_tones_are_not_split():
    text = "🏴‍☠️ 👩🏻‍💻 🧑‍🎮 👍🏾 ✊🏻 ❤️‍🔥 🐻‍❄️ 1 2 ✋︎"
    assert html(text) == text
    assert html("😶‍🌫️") == _tag("emoji.error")
    assert html("🎮 <b>Browse</b>", game_key="unknown") == _tag("ui.game") + " <b>Browse</b>"


def test_only_non_field_actions_are_decorated_without_changing_payloads():
    source = _board(
        _key("⌂ Меню", "p:home"),
        _key("🔒 私聊", url="https://t.me/game?start=match_id", style="primary"),
        _key("Пример хода", "ex:fleet"),
        _key("Rules", "g:m:1:!rules"),
        _key("弃权", "g:m:4:!give", style="danger"),
        _key("Invite", switch_inline_query="boxes"),
        _key("Type instead ↗", switch_inline_query_current_chat="ход 2 1 "),
        _key("✓ 确认", "g:m:4:~ok", style="success"),
        _key("下一步 ›", "g:m:4:!next"),
        _key("🗺 My map", "g:m:4:?map"),
        _key("✂️ Ножницы", "g:m:4:1"),
        _key("沉默", "g:m:3:no"),
        _key("♟ На доске", "p:cat.board.0"),
        _key("↻ Обновить", "p:hand.qq"),
        _key("✊ 石头", "g:m:4:0"),
        _key("Мини", "p:layout.mini"),
        _key("Classic", "p:layout.classic"),
        _key("支持哪些游戏？", "p:layout.games"),
    )
    expected = [
        ("Меню", "ui.home"),
        ("私聊", "ui.lock"),
        ("Пример хода", "emoji.click"),
        ("Rules", "ui.book"),
        ("弃权", "emoji.out"),
        ("Invite", "ui.invite"),
        ("Type instead", "ui.out"),
        ("确认", "ui.ok"),
        ("下一步", "ui.right"),
        ("My map", "ui.map"),
        ("Ножницы", "ui.scissors"),
        ("沉默", "emoji.nope"),
        ("На доске", "ui.pawn-b"),
        ("Обновить", "ui.sync"),
        ("石头", "ui.fist"),
        ("Мини", "ui.chat"),
        ("Classic", "ui.keyboard"),
        ("支持哪些游戏？", "ui.help"),
    ]
    before = source.model_dump()
    localized = keyboard(source)
    assert source.model_dump() == before
    assert localized is not source
    assert keyboard(localized) == localized
    for orig, new, (text, key) in zip(
        source.inline_keyboard[0], localized.inline_keyboard[0], expected, strict=True
    ):
        assert new.model_dump() == orig.model_dump() | {
            "text": text,
            "icon_custom_emoji_id": ICONS[key][0],
        }


def test_personal_buttons_symbols_pieces_and_grid_controls_are_exactly_preserved():
    original = _board(
        _key("⚓ Саша · 3 / 4", "p:stats.pair.opponent.0"),
        _key("🟢 ⚓ Морской бой · 🔥 Игрок · 4", "p:hand.match"),
        _key("🎲 Training · 3", "p:resume.abc"),
        _key("⚓", "g:m:3:c12"),
        _key("🟢 e2", "g:m:3:me2e4"),
        _key("🟢 2", "g:m:3:s12"),
        _key("♕", "g:m:3:sb2"),
        _key("↑ А5", "g:m:2:n"),
        _key("🍒", "g:m:3:4"),
        _key("1", "g:m:3:1"),
        _key("❌", disabled=DisabledButton()),
        _key("🐶", "p:animal.dog"),
        _key("✓ 🐼", "p:animal.panda"),
        _key("‹", "p:cat.board.0"),
        _key("›", "p:cat.board.1"),
        _key("🎮 Already styled", "p:home", icon_custom_emoji_id="111"),
        _key("★ Done", "-"),
    )
    assert keyboard(original).model_dump() == original.model_dump()


def test_real_opening_fields_retain_their_labels_and_callbacks():
    for game in ALL:
        rows = game.view(game.new()).rows
        original = InlineKeyboardMarkup(
            inline_keyboard=[[_key(label, "g:m:0:" + action) for label, action in row] for row in rows]
        )
        rendered = keyboard(original)
        assert len(rendered.inline_keyboard) == len(rows)
        for source, decorated in zip(original.inline_keyboard, rendered.inline_keyboard, strict=True):
            for old, new in zip(source, decorated, strict=True):
                assert new.callback_data == old.callback_data
                if len(old.text) == 1 or not any(c.isalpha() for c in old.text):
                    assert new == old
