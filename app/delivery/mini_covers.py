"""Upload the public game banners once, outside the path of a move.

An inline rich edit must reference a Telegram file ID. No URL, private
card or player text ever goes through this cache.
"""

import asyncio
import time
from itertools import batched

from aiogram.types import (
    InputMediaPhoto,
    InputRichMessage,
    InputRichMessageContent,
    InputRichMessageMedia,
)

from app import locales
from app.catalog import GAMES, POPULAR
from app.delivery.telegram_upload import SESSION
from app.graphics import mini_art
from app.locales import language
from app.play import mini, mini_photo, ui

RETRY_DELAY = 2.0
# Concurrency alone can still send over ten photos a second on a fast connection.
# Pace only cold headers, leaving the shared Telegram connection free for moves.
HEADER_INTERVAL = 1.0


def message(html, fid=None, *, field=False, slide=None, after_header=False):
    if not fid:
        return InputRichMessage(html=html)
    name = "field" if field else "cover"
    block = f'<img src="tg://photo?id={name}"/>'
    media = [InputRichMessageMedia(id=name, media=InputMediaPhoto(media=fid))]
    if slide:
        block = f'<tg-slideshow>{block}<img src="tg://photo?id=chart"/></tg-slideshow>'
        media.append(InputRichMessageMedia(id="chart", media=InputMediaPhoto(media=slide)))
    if after_header and "</p>" in html:
        header, end, rest = html.partition("</p>")
        html = header + end + block + rest
    else:
        html = block + html
    return InputRichMessage(html=html, media=media)


def strips():
    art = {}
    # The live-field games and popular titles get their short headers first.
    games = list(dict.fromkeys([*sorted(mini_photo.GAMES), *POPULAR, *sorted(mini.GAMES)]))
    for key in games:
        for lang in locales.LANGUAGES:
            with locales.using(lang):
                title = locales.title(GAMES[key])
                art[mini_photo.band_key(key, lang)] = mini_art.strip(
                    key, title, locales.msg("mini.photo.brand")
                )
    return art


def invitations(results, covers):
    """A warm header is optional. Keep the original invitation for one plain retry."""
    decorated = None
    for i, result in enumerate(results):
        content = getattr(result, "input_message_content", None)
        if not isinstance(content, ui.MiniInvitation):
            continue
        key = ui.join_id(result.id).rsplit(":", 1)[-1]
        fid = covers.get(mini_photo.band_key(key, language()))
        if not fid:
            continue
        if decorated is None:
            decorated = list(results)
        html = "<p>" + content.message_text.replace("\n", "<br>") + "</p>"
        invite = InputRichMessageContent(rich_message=message(html, fid))
        decorated[i] = result.model_copy(update={"input_message_content": invite})
    return decorated if decorated is not None else results


def reject_invitations(rt, results):
    """Re-stage only headers included in the rejected answer, never live fields."""
    for result in results:
        content = getattr(result, "input_message_content", None)
        if not isinstance(content, InputRichMessageContent) or not result.id.startswith("j:"):
            continue
        key = ui.join_id(result.id).rsplit(":", 1)[-1]
        for item in content.rich_message.media or ():
            if item.id == "cover":
                forget(rt, mini_photo.band_key(key, language()), item.media.media)


async def prime(rt, art, notify=None):
    async def upload(key, jpeg):
        fid = await rt.uploader.prepare(jpeg, cover=True)
        if fid:
            rt.mini_covers[key] = fid
            if notify:
                notify("mini_cover", key, fid)

    pending = (key for key in art if key not in rt.mini_covers)
    next_batch = 0.0
    for batch in batched(pending, 2):
        delay = next_batch - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        if time.monotonic() < rt.uploader.paused_until:
            return
        next_batch = time.monotonic() + HEADER_INTERVAL
        async with asyncio.TaskGroup() as tasks:
            for key in batch:
                tasks.create_task(upload(key, art[key]))


async def maintain(rt, notify=None):
    if not (rt.uploader.session_path if getattr(rt, "source_id", 0) else SESSION).is_file():
        return
    art = await asyncio.to_thread(strips)
    delay = RETRY_DELAY
    while art:
        await rt.uploader.connected.wait()
        rt.mini_refresh.clear()
        await prime(rt, art, notify)
        if art.keys() <= rt.mini_covers.keys():
            # No polling when all images are ready. A rejected file wakes us.
            delay = RETRY_DELAY
            await rt.mini_refresh.wait()
        else:
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)


def forget(rt, key, fid):
    """An old failed request must not evict a more recent file ID."""
    if rt.mini_covers.get(key) == fid:
        del rt.mini_covers[key]
        rt.uploader.discard(fid)
        rt.mini_refresh.set()
        if rt.outbound:
            rt.outbound("mini_reject", key, fid)
