"""Stage public JPEGs inside Telegram without sending any chat messages."""

import asyncio
import base64
import json
import logging
import struct
import time
from collections import OrderedDict
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from telethon import types

log = logging.getLogger("bot")
SESSION = Path("/run/game-media/telegram.json")
# Only the pre-upload can be abandoned safely. Reserve time for the HTTPS
# fallback (~600 ms), without cancelling an edit Telegram could still apply.
UPLOAD_LIMIT = 0.50
# A Rich Message cannot refer to our short-lived HTTPS URL. Give Telegram
# time to finish a cold upload instead of making the user request it twice.
FIELD_UPLOAD_LIMIT = 1.8
FIELD_SLOT_WAIT = 0.4
# Static illustrations are staged off the move path. They have no URL
# fallback and must not trip the circuit breaker for live game boards.
COVER_UPLOAD_LIMIT = 3.0
TIMEOUT_WINDOW = 5.0
CACHE_SECONDS = 240


def photo_id(photo: types.Photo) -> str:
    """Encode a modern Telegram photo location for the HTTP Bot API.

    Telethon 1.x pack_bot_file_id still expects PhotoSize.location. Current
    photos use a TL file reference and a size letter (TDLib source Thumbnail).
    Only this adapter knows the wire format. Rejected IDs fall back to HTTPS.
    """
    from telethon import types, utils
    from telethon.tl.tlobject import TLObject

    size = max(
        (s for s in photo.sizes if isinstance(s, (types.PhotoSize, types.PhotoSizeProgressive))),
        key=lambda s: s.w * s.h,
    )
    if not photo.file_reference or len(size.type) != 1:
        raise ValueError("Missing photo reference or size")
    photo_type, has_reference, thumbnail = 2, 1 << 25, 1
    subversion, version = 61, 4
    payload = (
        struct.pack("<ii", photo_type | has_reference, photo.dc_id)
        + TLObject.serialize_bytes(photo.file_reference)
        + struct.pack(
            "<qqiiiBB",
            photo.id,
            photo.access_hash,
            thumbnail,
            photo_type,
            ord(size.type),
            subversion,
            version,
        )
    )
    return base64.urlsafe_b64encode(utils._rle_encode(payload)).rstrip(b"=").decode("ascii")


async def stage(client, jpeg: bytes) -> str:
    # No sendMessage, destination user, channel, message history or text.
    from telethon import functions, types

    upload = await client.upload_file(jpeg, file_name="board.jpg", part_size_kb=512)
    result = await client(
        functions.messages.UploadMediaRequest(
            peer=types.InputPeerSelf(), media=types.InputMediaUploadedPhoto(upload)
        )
    )
    if not isinstance(result, types.MessageMediaPhoto) or not isinstance(result.photo, types.Photo):
        raise TypeError("Telegram returned no photo")
    return photo_id(result.photo)


class BoardUploader:
    """Optional upload-only connection. Polling and edits stay on the Bot API."""

    def __init__(self, *, max_inflight=6, source_id=0):
        self.session_path = SESSION.with_name(f"telegram-{source_id}.json") if source_id else SESSION
        self.max_inflight = max_inflight
        self.client = None
        self.connected = asyncio.Event()
        self.paused_until = 0.0
        self.last_timeout: float | None = None
        self.inflight = 0
        self.slot_freed = asyncio.Event()
        self.cache = OrderedDict()

    async def run(self, bot_id: int):
        if not self.session_path.is_file():
            return
        # The session is provisioned offline. Never try an interactive login
        # or persist login state in the container or application database.
        from telethon import TelegramClient
        from telethon.sessions import StringSession

        logging.getLogger("telethon").setLevel(logging.CRITICAL)
        while True:
            client = None
            try:
                auth = json.loads(self.session_path.read_text())
                client = TelegramClient(
                    StringSession(auth["session"]),
                    int(auth["api_id"]),
                    "session-only",
                    receive_updates=False,
                    request_retries=0,
                    connection_retries=2,
                    flood_sleep_threshold=0,
                    timeout=6,
                    entity_cache_limit=32,
                )
                async with asyncio.timeout(18):
                    await client.connect()
                    me = await client.get_me()
                if not me or not me.bot or me.id != bot_id:
                    log.error("media session has no matching bot")
                    return
                self.client = client
                self.connected.set()
                log.info("photo upload ready via MTProto")
                await client.disconnected
            except Exception as exc:  # noqa: BLE001 - optional transport, keep Bot API available
                log.warning("media connection unavailable %s", type(exc).__name__)
            finally:
                self.connected.clear()
                self.client = None
                if client:
                    await client.disconnect()
            await asyncio.sleep(60)

    async def prepare(self, jpeg, *, cover=False, field=False):
        now = time.monotonic()
        key = sha256(jpeg).digest()
        cached = self.cache.get(key)
        if cached and cached[0] > now:
            log.info("photo reuse source=mtproto")
            return cached[1]
        if now < self.paused_until:
            return None
        if field:
            # Rich boards can briefly wait for a free slot. The ordinary
            # photo path can immediately fall back to its one-use URL.
            try:
                async with asyncio.timeout(FIELD_SLOT_WAIT):
                    if self.client is None and self.session_path.is_file():
                        await self.connected.wait()
                    while self.inflight >= self.max_inflight:
                        self.slot_freed.clear()
                        await self.slot_freed.wait()
            except TimeoutError:
                return None
        if (
            self.client is None
            or time.monotonic() < self.paused_until
            or self.inflight >= self.max_inflight
        ):
            return None
        from telethon import errors

        self.inflight += 1
        try:
            # Only preparation may time out early. There is no edit in flight.
            limit = COVER_UPLOAD_LIMIT if cover else FIELD_UPLOAD_LIMIT if field else UPLOAD_LIMIT
            async with asyncio.timeout(limit):
                fid = await stage(self.client, jpeg)
        except errors.FloodWaitError as exc:
            self.paused_until = max(self.paused_until, time.monotonic() + exc.seconds + 1)
            log.warning("photo staging limited seconds=%d", exc.seconds)
            return None
        except TimeoutError:
            if field:
                log.warning("Mini field upload timed out")
                return None
            if cover:
                log.warning("Mini illustration upload timed out")
                return None
            # A single slow file shouldn't move every other match onto HTTPS.
            end = time.monotonic()
            if self.last_timeout is not None and end - self.last_timeout <= TIMEOUT_WINDOW:
                self.paused_until = max(self.paused_until, end + TIMEOUT_WINDOW)
            self.last_timeout = end
            log.warning("photo staging fallback TimeoutError ms=%d", round(1000 * (end - now)))
            return None
        except Exception as exc:  # noqa: BLE001 - optional transport, keep Bot API available
            if not cover:
                self.paused_until = max(self.paused_until, time.monotonic() + 5)
            log.warning("photo staging fallback %s", type(exc).__name__)
            return None
        finally:
            self.inflight -= 1
            self.slot_freed.set()
        if not cover:
            self.last_timeout = None
        self.cache[key] = time.monotonic() + CACHE_SECONDS, fid
        self.cache.move_to_end(key)
        if len(self.cache) > 512:
            self.cache.popitem(last=False)
        log.info("photo staged ms=%d bytes=%d", round(1000 * (time.monotonic() - now)), len(jpeg))
        return fid

    def discard(self, fid):
        """A single expired static file must not pause other uploads."""
        for key, (_, cached_id) in list(self.cache.items()):
            if cached_id == fid:
                del self.cache[key]

    def reject(self, jpeg):
        self.cache.pop(sha256(jpeg).digest(), None)
        self.paused_until = max(self.paused_until, time.monotonic() + 30)
        log.warning("photo id rejected, falling back to HTTPS")
