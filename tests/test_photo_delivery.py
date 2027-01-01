"""Timing, isolation and fallbacks of the public Telegram photo path."""

import asyncio
import base64
import logging
import struct
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageMedia
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from telethon import types, utils

from app import db
from app.delivery import telegram, telegram_upload
from app.delivery.telegram import Runtime
from app.graphics import brand
from app.play import rooms, ui

BASE = "https://example.invalid"
BOARD = {"id": "board", "inline_id": "inline", "version": 3, "state": {}, "users": [41, 42]}
PAGE = ui.Screen(b"jpeg", "New version", None)


@pytest.fixture
def runtime(monkeypatch):
    app = Runtime(AsyncMock(), None, BASE)
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=BOARD))
    return app


async def test_staging_uses_same_bot_and_photo_location_without_messages():
    photo = types.Photo(
        11,
        22,
        b"ref",
        None,
        [types.PhotoSize("a", 40, 40, 100), types.PhotoSizeProgressive("y", 1024, 1024, [200, 400])],
        4,
    )
    client = AsyncMock(return_value=types.MessageMediaPhoto(photo=photo))
    fid = await telegram_upload.stage(client, b"image")
    request = client.await_args.args[0]
    assert isinstance(request.peer, types.InputPeerSelf)
    assert isinstance(request.media, types.InputMediaUploadedPhoto)
    assert request.media.file is client.upload_file.return_value
    raw = utils._rle_decode(base64.urlsafe_b64decode(fid + "==="))
    assert struct.unpack("<ii4sqqiiiBB", raw) == (33554434, 4, b"\x03ref", 11, 22, 1, 2, ord("y"), 61, 4)
    client.send_message.assert_not_called()


async def test_upload_cache_and_rejection_do_not_repeat_a_successful_edit(runtime, monkeypatch):
    runtime.uploader.client = object()
    stage = AsyncMock(return_value="telegram-id")
    monkeypatch.setattr(telegram_upload, "stage", stage)
    send = runtime.bot.edit_message_media
    send.side_effect = [
        True,
        TelegramBadRequest(
            method=EditMessageMedia.model_construct(), message="wrong file identifier/HTTP URL specified"
        ),
        True,
    ]
    await runtime.inline_screen(BOARD, PAGE)
    assert send.await_args.kwargs["media"].media == "telegram-id"
    assert runtime.photos.size == 0
    runtime.last_frame.clear()
    await runtime.inline_screen(BOARD, PAGE)
    assert [x.kwargs["media"].media for x in send.await_args_list[:2]] == ["telegram-id"] * 2
    assert send.await_args.kwargs["media"].media.startswith(BASE)
    assert not runtime.uploader.cache
    assert await runtime.uploader.prepare(b"new") is None
    stage.assert_awaited_once()


async def test_slow_staging_falls_back_before_any_edit(runtime, monkeypatch):
    runtime.uploader.client = object()

    async def stall(*args):
        await asyncio.Future()

    monkeypatch.setattr(telegram_upload, "stage", stall)
    monkeypatch.setattr(telegram_upload, "UPLOAD_LIMIT", 0.02)
    await runtime.inline_screen(BOARD, PAGE)
    assert runtime.uploader.inflight == 0
    assert runtime.uploader.paused_until == 0
    runtime.bot.edit_message_media.assert_awaited_once()
    assert runtime.bot.edit_message_media.await_args.kwargs["media"].media.startswith(BASE)


async def test_one_timeout_does_not_slow_other_matches(runtime, monkeypatch):
    uploader = runtime.uploader
    uploader.client = object()
    stage = AsyncMock(side_effect=[TimeoutError(), "another-board", TimeoutError(), TimeoutError()])
    monkeypatch.setattr(telegram_upload, "stage", stage)
    assert await uploader.prepare(b"slow") is None
    assert await uploader.prepare(b"other") == "another-board"
    assert await uploader.prepare(b"one") is None
    assert uploader.paused_until == 0
    assert await uploader.prepare(b"two") is None
    assert uploader.paused_until > 0
    assert await uploader.prepare(b"unavailable") is None
    assert await uploader.prepare(b"other") == "another-board"
    assert stage.await_count == 4


async def test_cover_deadline_is_independent_of_boards_and_respects_flood_wait(runtime, monkeypatch):
    from telethon import errors

    uploader = runtime.uploader
    uploader.client = object()
    stage = AsyncMock(
        side_effect=[
            TimeoutError(),
            TimeoutError(),
            "live",
            errors.FloodWaitError(request=None, capture=9),
        ]
    )
    monkeypatch.setattr(telegram_upload, "stage", stage)
    timeout = asyncio.timeout
    limits = []

    def measure(seconds):
        limits.append(seconds)
        return timeout(seconds)

    monkeypatch.setattr(telegram_upload, "asyncio", NS(timeout=measure))
    assert await uploader.prepare(b"first", cover=True) is None
    assert await uploader.prepare(b"second", cover=True) is None
    assert not uploader.paused_until and uploader.last_timeout is None
    assert await uploader.prepare(b"turn") == "live"
    assert limits == [3.0, 3.0, 0.5]
    assert await uploader.prepare(b"limited", cover=True) is None
    assert uploader.paused_until > 0
    assert await uploader.prepare(b"too early") is None
    assert stage.await_count == 4 and not uploader.inflight


async def test_late_turn_during_stall_never_sends_outdated_url(runtime, monkeypatch):
    runtime.uploader.client = object()
    monkeypatch.setattr(telegram_upload, "stage", AsyncMock(side_effect=TimeoutError()))
    db.game_by_id.return_value = BOARD | {"version": 4}
    await runtime.inline_screen(BOARD, PAGE)
    runtime.bot.edit_message_media.assert_not_awaited()
    assert runtime.photos.size == 0


async def test_staging_never_commits_an_old_turn(runtime, monkeypatch):
    runtime.uploader.client = object()
    monkeypatch.setattr(telegram_upload, "stage", AsyncMock(return_value="telegram-id"))
    db.game_by_id.return_value = BOARD | {"version": 4}
    await runtime.inline_screen(BOARD, PAGE)
    runtime.bot.edit_message_media.assert_not_awaited()
    assert not runtime.last_frame


async def test_media_timeout_cannot_trigger_a_competing_url_edit(runtime, monkeypatch):
    runtime.uploader.client = object()
    monkeypatch.setattr(telegram_upload, "stage", AsyncMock(return_value="telegram-id"))
    runtime.bot.edit_message_media.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        await runtime.inline_screen(BOARD, PAGE)
    runtime.bot.edit_message_media.assert_awaited_once()
    assert runtime.photos.size == 0 and not runtime.last_frame


@pytest.mark.parametrize("read", [True, False])
async def test_unread_link_can_be_replaced_only_before_get(runtime, monkeypatch, read, caplog):
    # A local HTTP request may itself take >50ms on a busy test machine.
    # Keep the response in flight until the real rescue check has run.
    checked = asyncio.Event()
    revoke = runtime.photos.revoke_unread

    def check(url):
        result = revoke(url)
        checked.set()
        return result

    monkeypatch.setattr(runtime.photos, "revoke_unread", check)
    caplog.set_level(logging.INFO, logger="bot")
    server = web.Application()
    runtime.photos.routes(server)
    attempts = []
    async with TestClient(TestServer(server)) as http:

        async def fetch(**kwargs):
            path = kwargs["media"].media.removeprefix(BASE)
            attempts.append(path)
            if len(attempts) == 1:
                if read:
                    assert await (await http.get(path)).read() == PAGE.image
                    await checked.wait()
                else:
                    assert (await http.head(path)).status == 200
                    await asyncio.Future()
            else:
                assert (await http.get(attempts[0])).status == 404
                assert await (await http.get(path)).read() == PAGE.image
            return True

        runtime.bot.edit_message_media.side_effect = fetch
        await asyncio.wait_for(runtime.inline_screen(BOARD, PAGE, controls_sent=True), 5)
    assert checked.is_set()
    assert len(attempts) == (1 if read else 2)
    assert not runtime.photos._active and runtime.photos.size == len(PAGE.image)
    logs = " ".join(record.getMessage() for record in caplog.records if record.name == "bot")
    assert not any(path in logs for path in attempts)
    assert "gets=1" in logs and ("status=revoked" in logs) == (not read)


async def test_control_and_jpeg_edits_overlap_but_wait_for_both(runtime, monkeypatch):
    gate = asyncio.Event()

    async def caption(**kwargs):
        await gate.wait()

    async def picture(**kwargs):
        assert runtime.bot.edit_message_caption.await_count == 1
        gate.set()
        return True

    runtime.bot.edit_message_caption.side_effect = caption
    runtime.bot.edit_message_media.side_effect = picture
    seen = []

    def render(*args, **kwargs):
        seen.append(brand.variant.get())
        return PAGE

    monkeypatch.setattr(rooms, "render", render)
    due = telegram.time.monotonic() - 0.65
    await asyncio.wait_for(runtime.board(BOARD, due_at=due), 2)
    assert runtime.monitor.hist["controls"].total() == 1
    assert min(runtime.monitor.hist["controls"]) >= 650
    assert seen == [telegram.match_variant("board")] * 2
    assert brand.variant.get() == 0 and not runtime.changed


async def test_backlog_prefers_one_complete_edit_and_keeps_keyboard(runtime, monkeypatch):
    runtime.uploader.client = object()
    monkeypatch.setattr(telegram_upload, "stage", AsyncMock(return_value="telegram-id"))
    page = ui.Screen(b"board", "Next turn", ui.markup([[ui.btn("Play", "next")]]))
    monkeypatch.setattr(rooms, "render", lambda *args, **kwargs: page)
    await runtime.board(BOARD, busy=True)
    runtime.bot.edit_message_caption.assert_not_called()
    edit = runtime.bot.edit_message_media
    edit.assert_awaited_once()
    assert edit.await_args.kwargs["media"].caption == page.text
    assert edit.await_args.kwargs["reply_markup"] == page.keyboard
    await runtime.board(BOARD | {"version": 4}, busy=True)
    edit.assert_awaited_once()
    runtime.bot.edit_message_caption.assert_awaited_once()


async def test_backlogged_slow_board_still_exposes_controls(runtime):
    ready = asyncio.Event()

    async def caption(**kwargs):
        ready.set()

    async def photo(**kwargs):
        await ready.wait()
        return True

    runtime.bot.edit_message_media.side_effect = photo
    runtime.bot.edit_message_caption.side_effect = caption
    await asyncio.wait_for(runtime.inline_screen(BOARD, PAGE, busy=True), 3)
    assert ready.is_set()
    runtime.bot.edit_message_media.assert_awaited_once()
    assert runtime.bot.edit_message_caption.await_args.kwargs["caption"] == PAGE.text


async def test_menu_rotation_retries_and_identical_jpeg_file_ids(runtime, monkeypatch):
    p = {"page": "home", "updated": 1, "screen": 101, "lang": "ru", "card_notice": None}
    style = runtime.banners.choose(10, p)
    assert runtime.banners.choose(10, p) == style
    assert runtime.banners.choose(10, dict(p, updated=2)) != style
    for prefix in ("hand.", "room.", "play.", "entry."):
        assert runtime.banners.choose(42, dict(p, page=prefix + "board")) == telegram.match_variant(
            "board"
        )
    fresh = ui.Screen(b"image_a", "home", None, "home")
    other = ui.Screen(b"image_b", "home", None, "home")
    monkeypatch.setattr(rooms, "panel", AsyncMock(side_effect=[fresh, other, fresh]))
    send = runtime.bot.edit_message_media
    send.side_effect = [NS(photo=[NS(file_id=f)]) for f in ("A", "B", "A")]
    for _ in range(3):
        await runtime.panel(10, p)
    refs = [call.kwargs["media"].media for call in send.await_args_list]
    assert refs[0].data == fresh.image and refs[1].data == other.image and refs[2] == "A"


async def test_join_from_a_text_invite_can_play_before_first_photo(runtime, monkeypatch):
    monkeypatch.setattr(rooms, "render", lambda *args, **kwargs: PAGE)
    first = asyncio.Event()

    async def text(**kwargs):
        assert kwargs["text"] == PAGE.text
        first.set()

    async def photo(**kwargs):
        await asyncio.wait_for(first.wait(), 1)
        assert kwargs["media"].caption == PAGE.text
        return True

    runtime.bot.edit_message_text.side_effect = text
    runtime.bot.edit_message_media.side_effect = photo
    await runtime.board(BOARD | {"version": 1})
    assert first.is_set()
    runtime.bot.edit_message_text.assert_awaited_once()
    runtime.bot.edit_message_media.assert_awaited_once()


@pytest.mark.parametrize("stale", [False, True])
async def test_parallel_public_preparation_deduplicates_and_rechecks_before_edit(
    runtime, monkeypatch, stale
):
    item = dict(BOARD, game="elements", locale="ru")
    gate = asyncio.Event()
    staging = asyncio.Event()

    async def stage(_client, data):
        assert data == b"only public"
        staging.set()
        await gate.wait()
        return "telegram-public-id"

    def render(m, username, *, compact):
        assert m == item and compact
        return ui.Screen(b"only public", "public", None)

    runtime.renderer = NS(waiting=0)
    runtime.on_turn_ready = lambda: None
    runtime.uploader.client = object()
    monkeypatch.setattr(rooms, "render", render)
    upload = AsyncMock(side_effect=stage)
    monkeypatch.setattr(telegram_upload, "stage", upload)
    monkeypatch.setattr(
        db, "game_by_id", AsyncMock(return_value=dict(item, version=4) if stale else item)
    )
    runtime.warm_board(item)
    runtime.warm_board(item)
    await asyncio.wait_for(staging.wait(), 2)
    assert len(runtime.warming) == 1
    assert not runtime.bot.edit_message_media.called
    publication = asyncio.create_task(runtime.board(item, catchup=True))
    await asyncio.sleep(0.02)
    assert not runtime.bot.edit_message_media.called
    gate.set()
    await asyncio.wait_for(publication, 2)
    assert not runtime.warming
    upload.assert_awaited_once()
    assert runtime.bot.edit_message_media.await_count == int(not stale)
    if not stale:
        assert runtime.bot.edit_message_media.await_args.kwargs["media"].media == "telegram-public-id"


def test_speculative_render_skips_busy_worker_and_terminal_frames(runtime):
    runtime.on_turn_ready = lambda: None
    runtime.uploader.client = object()
    runtime.renderer = NS(waiting=1)
    runtime.warm_board(BOARD)
    runtime.renderer.waiting = 0
    runtime.warm_board(dict(BOARD, state={"result": 1}))
    runtime.warm_board(dict(BOARD, inline_id=None))
    assert not runtime.warming


async def test_private_delivery_finishes_before_old_card_removal(runtime, monkeypatch):
    runtime.replies = set()
    runtime.pool = AsyncMock()
    runtime.bot.send_photo.return_value = NS(message_id=42, photo=[])
    monkeypatch.setattr(runtime, "_panel_page", AsyncMock(return_value=(PAGE, True, BOARD)))
    waiting, release = asyncio.Event(), asyncio.Event()

    async def remove(*args, **kwargs):
        assert runtime.pool.execute.await_count == 1
        waiting.set()
        await release.wait()

    runtime.bot.delete_message.side_effect = remove
    profile = {"page": "hand.board", "screen": 37, "screen_protected": True, "card_notice": "new"}
    try:
        await asyncio.wait_for(runtime.panel(5, profile, queued_s=0.3), 2)
        await asyncio.wait_for(waiting.wait(), 2)
        assert runtime.monitor.hist["hand"].total() == 1
        assert min(runtime.monitor.hist["hand"]) >= 300
        assert "cleanup" not in runtime.monitor.hist
        assert len(runtime.replies) == 1
    finally:
        release.set()
        await asyncio.gather(*runtime.replies)
    assert runtime.monitor.hist["cleanup"].total() == 1
    runtime.bot.delete_message.assert_awaited_once_with(5, 37, request_timeout=4)


async def test_card_rate_limit_counts_request_time(runtime, monkeypatch):
    from time import monotonic

    runtime.pool = AsyncMock()
    monkeypatch.setattr(runtime, "_panel_page", AsyncMock(return_value=(PAGE, True, BOARD)))
    stamps = []

    async def edit(**kwargs):
        stamps.append(monotonic())
        await asyncio.sleep(0.04)
        return NS(photo=None)

    runtime.bot.edit_message_media.side_effect = edit
    profile = {"page": "hand.board", "screen": 37, "screen_protected": True, "card_notice": None}
    await runtime.panel(41, profile, queued_s=0.2)
    assert runtime.card_edits[41] <= stamps[0]
    assert min(runtime.monitor.hist["hand_api"]) >= 40
    assert runtime.monitor.hist["hand_prepare"].total() == 1
    assert min(runtime.monitor.hist["hand"]) >= 240


@pytest.mark.parametrize("initial", [True, False])
async def test_buffered_card_is_sent_with_known_length(initial):
    from aiogram.client.default import DefaultBotProperties
    from aiogram.methods import SendPhoto
    from aiogram.types import BufferedInputFile, InputMediaPhoto

    from app.delivery.emoji_delivery import GameSession

    data = b"\xff\xd8private-card\xff\xd9"
    photo = BufferedInputFile(data, filename="game.jpg")
    if initial:
        method = SendPhoto(chat_id=42, photo=photo, protect_content=True)
    else:
        method = EditMessageMedia(chat_id=42, message_id=5, media=InputMediaPhoto(media=photo))
    form = GameSession().build_form_data(NS(default=DefaultBotProperties()), method)
    fields = {meta["name"]: value for meta, _, value in form._fields}
    (name,) = [k for k, v in fields.items() if v == data]
    assert "attach://" + name in fields["photo" if initial else "media"]
    if initial:
        assert fields["protect_content"] == "true"
    assert form().size > len(data)
