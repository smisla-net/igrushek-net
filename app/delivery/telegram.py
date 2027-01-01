"""aiogram transport: one update receiver, independent render/delivery workers."""

import asyncio
import time
from collections import OrderedDict

from aiogram import Bot
from aiohttp import web

from app import db
from app.catalog import ALL
from app.delivery.intake import MoveIntake
from app.delivery.latency import Monitor
from app.delivery.media import Photos
from app.delivery.media_queue import MediaLane
from app.delivery.telegram_upload import BoardUploader
from app.delivery.turn_queue import MAX_ACTIVE, TurnQueue
from app.graphics import picture, rendering

from . import inline_board, outbox, panels, replies, updates
from .inline_board import OPEN_FIELDS, match_variant
from .panels import BannerChoices
from .updates import ALLOWED, Limiter, location

__all__ = ["ALLOWED", "OPEN_FIELDS", "WORKER_MODES", "Runtime", "location", "match_variant"]

ANSWER_SLOTS = 32
# Ordinary inline taps answer in the webhook response. Reassign those HTTP
# connections to keyboards, leaving room for media edits and regular messages.
WEBHOOK_SLOTS = 22
# Reserve capacity for public boards when many protected panels follow them.
# These workers share the media budget. Turns have a separate bounded reader.
WORKER_MODES = (True,) * 6 + (False,) * 5


class Runtime:
    """Own shared resources and provide the transport API for both worker modes.

    The receiver, webhook and split media worker use the same entry points.
    Module functions take this instance explicitly so they never share queues,
    staged images or private session data across runtimes.
    """

    def __init__(self, bot: Bot, pool, base, *, renderer=None, webhook=False, source_id=0):
        self.source_id = source_id
        self.mirrors = None
        self.primary_username = ""
        self.monitor = Monitor()
        self.renderer = renderer
        self.outbound = self.on_turn_ready = None
        self.fields = rendering.PublicFields()
        self.shed_until = 0.0
        self.turn_edits = OrderedDict()
        self.deferred_frames = 0
        self.bot, self.pool = bot, pool
        self.photos = Photos(base)
        self.uploader = BoardUploader(max_inflight=34 if webhook else 6, source_id=source_id)
        self.username = ""
        self.icons = {}
        self.mini_covers = {}
        self.mini_refresh = asyncio.Event()
        self.banners = BannerChoices()
        self.file_ids = OrderedDict()
        self.last_frame = OrderedDict()
        self.prepared = OrderedDict()
        self.warming = {}
        self.warmed = OrderedDict()
        self.next_warm = 0.0
        # Only timestamps, no private artwork, text, Telegram file IDs or secrets.
        self.card_edits = OrderedDict()
        self.pressure_until = 0.0
        self.next_rescue = 0.0
        self.changed = {}
        self.replies = None
        self.signal = asyncio.Event()
        self.panel_pulse = None
        self.last_contact = 0
        self.next_write = 0
        self.panel_slot = asyncio.Lock()
        self.empty_polls = {}
        self.gate = Limiter()
        self.lookup_gate = Limiter()
        self.capacity = asyncio.Semaphore(16)
        self.move_capacity = asyncio.Semaphore(64)
        self.intake = MoveIntake(pool)
        extra = WEBHOOK_SLOTS if webhook else 0
        self.answer_slots = asyncio.Semaphore(ANSWER_SLOTS - extra)
        self.order = [asyncio.Lock() for _ in range(256)]
        self.turns = TurnQueue(MAX_ACTIVE + extra, webhook=webhook)

        self.media = [MediaLane(self.turns, cards=kind) for kind in (False, True)] if webhook else []

    def wake_media(self):
        if not self.media:
            self.signal.set()
        for lane in self.media:
            lane.changed.set()

    def warm(self, artwork=None):
        artwork = artwork or {}
        keys = [g.key for g in ALL] + list(picture.MODE_THUMBS)
        self.icons = {key: self.photos.cover(artwork.get(key) or picture.thumb(key)) for key in keys}

    async def health(self, req):
        receivers = self.mirrors.by_id.values() if self.mirrors else (self,)
        if any(time.monotonic() - rt.last_contact > 85 for rt in receivers):
            raise web.HTTPServiceUnavailable()
        await asyncio.wait_for(self.pool.fetchval("SELECT 1"), 2)
        return web.json_response({"ok": True, "catalog": len(ALL)})

    def notify_media(self, inline, reset, busy):
        if inline:
            if reset:
                self.last_frame.pop(inline, None)
            if wake := self.changed.get(inline):
                wake.set()
        if self.media:
            self.media[1].changed.set()
        if busy:
            self.pressure_until = time.monotonic() + 1
            if self.panel_pulse is None:
                self.panel_pulse = asyncio.get_running_loop().call_later(0.08, self.wake_panels)
        else:
            self.signal.set()

    def wake_panels(self):
        self.panel_pulse = None
        self.signal.set()

    async def maintain(self):
        while True:
            await db.cleanup(self.pool)
            await asyncio.sleep(1800)

    async def event(self, u, *, webhook=False):
        return await updates.event(self, u, webhook=webhook)

    async def act(self, u, *, webhook=False):
        with db.source_bot.set(self.source_id):
            return await updates.act(self, u, webhook=webhook)

    async def answer(self, cb, text="", alert=False):
        return await replies.answer(self, cb, text, alert)

    async def poll(self):
        await updates.poll(self)

    async def deliver(self, item, *, interactive=False, controls_only=False):
        return await outbox.deliver(self, item, interactive=interactive, controls_only=controls_only)

    def defer_turn(self, item, when):
        return outbox.defer_turn(self, item, when)

    async def claim_panel(self, inline_only):
        return await outbox.claim_panel(self, inline_only)

    async def worker(self, *, inline_only=False):
        await outbox.worker(self, inline_only=inline_only)

    async def screen(
        self,
        target,
        *,
        force_media=False,
        busy=False,
        frame=None,
        defer=False,
        snapshot=None,
        queued_s=0.0,
    ):
        prefix, key = target.split(":", 1)
        if prefix == "m":
            return await inline_board.show(
                self,
                key,
                force_media=force_media,
                busy=busy,
                frame=frame,
                defer=defer,
                snapshot=snapshot,
                queued_s=queued_s,
            )
        return await panels.show(self, key, snapshot=snapshot, queued_s=queued_s)

    async def panel(self, uid, p, *, queued_s=0.0):
        return await panels.panel(self, uid, p, queued_s=queued_s)

    async def _panel_page(self, uid, p):
        # Also used by the local benchmark to observe the exact revision sent.
        return await panels.panel_page(self, uid, p)

    async def quick_controls(self, m, started_edit=None, *, waiting=False, page=None, due_at=None):
        return await inline_board.quick_controls(
            self, m, started_edit, waiting=waiting, page=page, due_at=due_at
        )

    async def board(self, m, *, busy=False, catchup=False, due_at=None):
        return await inline_board.board(self, m, busy=busy, catchup=catchup, due_at=due_at)

    def warm_board(self, m):
        inline_board.warm_board(self, m)

    async def inline_screen(self, m, page, *, controls_sent=False, controls=None, busy=False):
        return await inline_board.inline_screen(
            self, m, page, controls_sent=controls_sent, controls=controls, busy=busy
        )
