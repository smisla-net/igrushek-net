"""Apply studio artwork only at the Telegram boundary, with reversible capability checks."""

import logging
import os
import time
from contextvars import ContextVar
from html import escape

from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.methods import (
    AnswerInlineQuery,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageReplyMarkup,
    EditMessageText,
    SendMessage,
    SendPhoto,
    SendRichMessage,
)
from aiogram.types import BufferedInputFile, InlineKeyboardMarkup, InputRichMessageContent, Message
from aiohttp import FormData

from app import studio_emoji

log = logging.getLogger("emoji")
_installed = ContextVar("studio_markup", default=False)


class GameSession(AiohttpSession):
    """Use Pydantic's native JSON encoder for the repeated, file-free keyboard field."""

    def build_form_data(self, bot, method):
        if isinstance(method, (EditMessageCaption, EditMessageMedia)) and isinstance(
            method.reply_markup, InlineKeyboardMarkup
        ):
            keyboard = method.reply_markup.model_dump_json(exclude_none=True)
            method = method.model_copy(update={"reply_markup": keyboard})
        # A rendered card is already in memory. Pass bytes so aiohttp can send
        # a known Content-Length instead of streaming a tiny JPEG in chunks.
        photo = (
            method.media.media
            if isinstance(method, EditMessageMedia)
            else method.photo
            if isinstance(method, SendPhoto)
            else None
        )
        if isinstance(photo, BufferedInputFile) and photo.filename == "game.jpg":
            files = {}
            form = FormData(quote_fields=False)
            for key, value in method.model_dump(warnings=False).items():
                field = self.prepare_value(value, bot=bot, files=files)
                if field:
                    form.add_field(key, field)
            if len(files) == 1 and next(iter(files.values())) is photo:
                form.add_field(
                    next(iter(files)), photo.data, filename=photo.filename, content_type="image/jpeg"
                )
                return form
        return super().build_form_data(bot, method)


def literal_text(value):
    """Protect glyphs in user names and aligned cells before HTML escaping."""
    return studio_emoji.protect(value) if _installed.get() else value


def user_html(value):
    """Keep player names, campaign drafts and similar text literal inside HTML."""
    return escape(literal_text(value))


def _change(method, rich):
    markup = studio_emoji.html if rich else studio_emoji.unprotect
    changes = {}
    if isinstance(method, AnswerInlineQuery):
        results = []
        for item in method.results:
            if not item.id.startswith("j:") and item.id != "categories":
                results.append(item)
                continue
            content = item.input_message_content
            if isinstance(content, InputRichMessageContent):
                message = content.rich_message
                update = {"rich_message": message.model_copy(update={"html": markup(message.html)})}
            else:
                update = {"message_text": markup(content.message_text)}
            new = item.model_copy(
                update={
                    "input_message_content": content.model_copy(update=update),
                    "reply_markup": studio_emoji.keyboard(item.reply_markup)
                    if rich
                    else item.reply_markup,
                }
            )
            results.append(new)
        return method.model_copy(update={"results": results})
    if isinstance(method, EditMessageMedia):
        media = method.media
        if media.caption and media.parse_mode == "HTML":
            changes["media"] = media.model_copy(update={"caption": markup(media.caption)})
    elif (
        isinstance(method, (EditMessageCaption, SendPhoto))
        and method.caption
        and method.parse_mode == "HTML"
    ):
        changes["caption"] = markup(method.caption)
    elif (
        isinstance(method, (EditMessageText, SendRichMessage))
        and method.rich_message
        and method.rich_message.html
    ):
        changes["rich_message"] = method.rich_message.model_copy(
            update={"html": markup(method.rich_message.html)}
        )
    elif (
        isinstance(method, (EditMessageText, SendMessage)) and method.parse_mode == "HTML" and method.text
    ):
        changes["text"] = markup(method.text)
    if rich and isinstance(method.reply_markup, InlineKeyboardMarkup):
        changes["reply_markup"] = studio_emoji.keyboard(method.reply_markup)
    return method.model_copy(update=changes)


def _icons(keyboard):
    return (
        [
            b.icon_custom_emoji_id
            for row in keyboard.inline_keyboard
            for b in row
            if b.icon_custom_emoji_id
        ]
        if isinstance(keyboard, InlineKeyboardMarkup)
        else []
    )


def _stripped(styled, message):
    if not isinstance(message, Message):
        return False
    expected = _icons(styled.reply_markup)
    if expected and expected != _icons(message.reply_markup):
        return True
    caption = getattr(getattr(styled, "media", styled), "caption", None)
    return bool(
        caption
        and "<tg-emoji " in caption
        and not any(e.custom_emoji_id for e in message.caption_entities or [])
    )


class StudioDelivery:
    """Direct support is probed by the actual menu edit. Inline requires confirmed Fragment access."""

    def __init__(self, mode="auto"):
        self.mode = mode
        self.retry_at = {"inline": 0, "direct": 0}

    def fallback(self, scope):
        self.retry_at[scope] = time.monotonic() + 3600
        log.info("studio icons unavailable for %s, ordinary icons enabled", scope)

    async def __call__(self, make_request, bot, method):
        if not isinstance(
            method,
            (
                AnswerInlineQuery,
                EditMessageCaption,
                EditMessageMedia,
                EditMessageText,
                SendMessage,
                SendPhoto,
                SendRichMessage,
            ),
        ):
            return await make_request(bot, method)
        inline = isinstance(method, AnswerInlineQuery) or getattr(method, "inline_message_id", None)
        scope = "inline" if inline else "direct"
        plain = _change(method, False)
        direct = isinstance(getattr(method, "chat_id", None), int) and method.chat_id > 0
        if (self.mode != "fragment" and (self.mode != "auto" or not direct)) or self.retry_at[
            scope
        ] > time.monotonic():
            return await make_request(bot, plain)
        styled = _change(method, True)
        try:
            result = await make_request(bot, styled)
        except TelegramBadRequest as exc:
            if not any(
                s in exc.message.lower()
                for s in (
                    "emoji",
                    "document_invalid",
                    "document invalid",
                    "entity",
                    "entities",
                    "premium",
                    "button_icon",
                )
            ):
                raise
            self.fallback(scope)
            return await make_request(bot, plain)
        if direct and _stripped(styled, result):
            # A successful send may silently lose custom entities. Edit the same
            # message, never repeat sendPhoto/sendMessage or upload private media again.
            self.fallback(scope)
            if isinstance(plain, (SendMessage, SendRichMessage, EditMessageText)):
                restore = EditMessageReplyMarkup(
                    chat_id=method.chat_id, message_id=result.message_id, reply_markup=plain.reply_markup
                )
            else:
                restore = EditMessageCaption(
                    chat_id=method.chat_id,
                    message_id=result.message_id,
                    caption=getattr(plain, "media", plain).caption,
                    parse_mode="HTML",
                    reply_markup=plain.reply_markup,
                )
            try:
                await make_request(bot, restore)
            except (TelegramAPIError, TimeoutError) as exc:
                if "not modified" not in str(exc).lower():
                    log.warning("Could not restore ordinary icons after successful edit")
        return result


def install(bot):
    bot.session.middleware(StudioDelivery(os.getenv("STUDIO_EMOJI", "auto")))
    _installed.set(True)
