"""Authenticated Telegram updates. HTTP success is a commit acknowledgement."""

import asyncio
import logging
import secrets
import time

from aiogram.types import Update
from aiohttp import web
from pydantic import ValidationError

from app.delivery.telegram import ALLOWED

log = logging.getLogger("bot")
PATH = "/telegram/webhook"
HEADER = "X-Telegram-Bot-Api-Secret-Token"
CONNECTIONS = 100
MAX_BODY = 1 << 20


class Webhook:
    def __init__(self, runtime, base):
        self.runtime = runtime
        self.url = base.rstrip("/") + PATH
        # Rotated at startup under the same exclusive leader lock as polling.
        self.secret = secrets.token_urlsafe(32)
        self.ready = False
        self.active = 0
        self._typing = {}

    async def _order_input(self, update):
        """Resequence near-simultaneous keystrokes across parallel HTTP connections."""
        cb = update.callback_query
        if not cb or not (cb.data or "").startswith("g:"):
            return
        action = cb.data.rsplit(":", 1)[-1]
        if not (action.startswith("~") or action.isdecimal() or action == "undo"):
            return
        uid = cb.from_user.id
        loop = asyncio.get_running_loop()
        group = self._typing.setdefault(uid, [])
        if not group:
            # Resolve in update order, so Runtime's fair per-user lock admits
            # the first digit first. Other players do not wait for this group.
            def release():
                for _, waiter in sorted(self._typing.pop(uid), key=lambda item: item[0]):
                    if not waiter.done():
                        waiter.set_result(None)

            loop.call_later(0.012, release)
        future = loop.create_future()
        group.append((update.update_id, future))
        await future

    async def register(self):
        bot = self.runtime.bot
        info = await bot.get_webhook_info(request_timeout=10)
        if info.url and info.url != self.url:
            raise RuntimeError("A different webhook is already registered")
        if not await bot.set_webhook(
            url=self.url,
            max_connections=CONNECTIONS,
            allowed_updates=ALLOWED,
            secret_token=self.secret,
            drop_pending_updates=False,
            request_timeout=12,
        ):
            raise RuntimeError("Webhook registration failed")
        self.ready = True
        await self.check()

    async def check(self):
        info = await self.runtime.bot.get_webhook_info(request_timeout=10)
        if info.url != self.url or info.max_connections != CONNECTIONS:
            raise RuntimeError("Unexpected webhook configuration")
        self.runtime.last_contact = time.monotonic()
        if info.pending_update_count:
            log.info("webhook pending=%d", info.pending_update_count)

    async def monitor(self):
        while True:
            await asyncio.sleep(30)
            try:
                await self.check()
            except Exception as exc:
                log.warning("webhook check %s", type(exc).__name__)
                if time.monotonic() - self.runtime.last_contact > 85:
                    raise

    async def receive(self, request):
        headers = request.headers.getall(HEADER, [])
        if len(headers) != 1 or not secrets.compare_digest(headers[0].encode(), self.secret.encode()):
            raise web.HTTPUnauthorized()
        if not self.ready or self.active >= CONNECTIONS + 8:
            raise web.HTTPServiceUnavailable()
        if request.content_type != "application/json" or "Content-Encoding" in request.headers:
            raise web.HTTPUnsupportedMediaType()
        if (request.content_length or 0) > MAX_BODY:
            raise web.HTTPRequestEntityTooLarge(max_size=MAX_BODY, actual_size=request.content_length)
        self.active += 1
        started = time.monotonic()
        try:
            raw = await request.read()
            try:
                update = Update.model_validate_json(raw, context={"bot": self.runtime.bot})
            except ValidationError:
                raise web.HTTPBadRequest() from None
            try:
                await self._order_input(update)
                answer = await self.runtime.event(update, webhook=True)
            except Exception as exc:  # noqa: BLE001 - uncommitted events must be retried by Telegram
                # Never include the Telegram payload, the secret or a DSN in logs.
                self.runtime.monitor.events["error"] += 1
                log.warning("webhook retry %s", type(exc).__name__)
                raise web.HTTPServiceUnavailable() from None
            elapsed = time.monotonic() - started
            if update.callback_query:
                self.runtime.monitor.timing("hook", elapsed)
            if update.callback_query or elapsed >= 0.25:
                log.info("webhook accepted_ms=%d active=%d", round(elapsed * 1000), self.active)
            return web.json_response(answer) if answer else web.Response(status=200)
        finally:
            self.active -= 1


class WebhookMux:
    """Authenticate on the existing endpoint before decoding an update."""

    def __init__(self, hooks):
        self.hooks = hooks

    async def receive(self, request):
        values = request.headers.getall(HEADER, [])
        if len(values) == 1:
            for hook in self.hooks:
                if secrets.compare_digest(values[0].encode(), hook.secret.encode()):
                    return await hook.receive(request)
        raise web.HTTPUnauthorized()
