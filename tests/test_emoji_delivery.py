from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import AnswerInlineQuery, EditMessageCaption, SendMessage, SendPhoto
from aiogram.types import Message

from app.catalog import GAMES
from app.delivery import emoji_delivery as ed
from app.play import ui


def photo():
    return SendPhoto(
        chat_id=3,
        photo="file",
        caption="🎲 <b>Игра</b>",
        parse_mode="HTML",
        reply_markup=ui.markup([[ui.btn("🏆 Результаты", "p:stats")]]),
    )


async def test_permission_error_and_cooldown():
    delivery = ed.StudioDelivery()
    m = photo()
    call = AsyncMock(side_effect=[TelegramBadRequest(m, "PREMIUM_ACCOUNT_REQUIRED"), True, True])
    assert await delivery(call, None, m)
    assert await delivery(call, None, m)
    rich, plain, subsequent = [c.args[1] for c in call.await_args_list]
    assert "<tg-emoji" in rich.caption and ed._icons(rich.reply_markup)
    assert m == plain == subsequent and not ed._icons(m.reply_markup)


async def test_silent_stripping_only_edits_original_message():
    delivery = ed.StudioDelivery()
    m = photo()
    api_result = Message.model_validate(
        {"message_id": 7, "date": 1, "chat": {"id": 3, "type": "private"}}
    )
    call = AsyncMock(side_effect=[api_result, True])
    assert await delivery(call, None, m) is api_result
    restore = call.await_args.args[1]
    assert isinstance(restore, EditMessageCaption) and restore.message_id == 7
    assert restore.caption == m.caption and restore.reply_markup == m.reply_markup


async def test_never_repeat_unknown_delivery():
    m = photo()
    call = AsyncMock(side_effect=TelegramNetworkError(m, "error"))
    with pytest.raises(TelegramNetworkError):
        await ed.StudioDelivery()(call, None, m)
    call.assert_awaited_once()


async def test_announcement_text_is_literal():
    m = SendMessage(
        chat_id=5,
        text="🎲 🎮 <b>test</b>",
        parse_mode=None,
        reply_markup=ui.markup([[ui.btn("🔕 Unsubscribe", "news:stop")]]),
    )
    call = AsyncMock(return_value=True)
    await ed.StudioDelivery()(call, None, m)
    rendered = call.await_args.args[1]
    assert rendered.text == m.text
    assert ed._icons(rendered.reply_markup)


@pytest.mark.parametrize("scope", ["auto", "off", "fragment"])
async def test_fragment_only_and_protected_names(scope):
    token = ed._installed.set(True)
    try:
        items = ui.offers([GAMES["fleet"]], "⚓ <⚡>", "abcdef101234", {})
        request = AnswerInlineQuery(inline_query_id="1", results=items)
        send = AsyncMock(return_value=True)
        await ed.StudioDelivery(scope)(send, None, request)
        item = send.await_args.args[1].results[0]
        text = item.input_message_content.message_text
        assert "⚓ &lt;⚡&gt;" in text and "\u2063" not in text
        assert bool(ed._icons(item.reply_markup)) == (scope == "fragment")
        assert ("<tg-emoji " in text) == (scope == "fragment")
        assert (
            item.reply_markup.inline_keyboard[0][0].callback_data
            == items[0].reply_markup.inline_keyboard[0][0].callback_data
        )
    finally:
        ed._installed.reset(token)
