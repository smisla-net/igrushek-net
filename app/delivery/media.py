"""Immutable public catalogue art and short-lived, unguessable public boards."""

import logging
import time
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from secrets import token_urlsafe

from aiohttp import ClientError, web

log = logging.getLogger("bot")


@dataclass(slots=True)
class Fetch:
    start: float = field(default_factory=time.monotonic)
    first: float | None = None
    count: int = 0
    revoked: bool = False

    def seen(self):
        self.count += 1
        if self.first is None:
            self.first = time.monotonic()


class Photos:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.origin = None
        self._data = OrderedDict()
        self.size = 0
        self._public: dict[str, bytes] = {}
        self._active: dict[str, Fetch] = {}

    def cover(self, data: bytes):
        # Only packaged illustrations are registered here. Content-addressed
        # URLs survive restarts and change automatically when the art changes.
        key = sha256(data).hexdigest()[:32]
        self._public[key] = data
        return self.url(key)

    def put(self, data: bytes):
        now = time.monotonic()
        while self._data and (
            self.size + len(data) > 48 * 1024**2
            or len(self._data) >= 2048
            or next(iter(self._data.values()))[0] < now
        ):
            self.size -= len(self._data.popitem(last=False)[1][1])
        key = token_urlsafe(24)
        self._data[key] = (now + 240, data)
        self.size += len(data)
        return self.url(key)

    def url(self, key):
        return f"{self.base}/media/{key}.jpg"

    def revoke_unread(self, url: str) -> bool:
        """Atomically close a one-off URL, but only before the first GET.

        get() and this method run on the same event loop without yielding.
        This works only with the single origin and no-store private URLs.
        """
        key = url.rsplit("/", 1)[1].removesuffix(".jpg")
        active = self._active.get(key)
        if not active or active.count or active.revoked:
            return False
        entry = self._data.pop(key, None)
        if entry is None:
            return False
        self.size -= len(entry[1])
        active.revoked = True
        return True

    @contextmanager
    def publication(self, data: bytes):
        """Time a Telegram pull without recording URLs, users or image data."""
        url = self.put(data)
        key = url.rsplit("/", 1)[1].removesuffix(".jpg")
        fetch = self._active[key] = Fetch()
        status = "failed"
        try:
            yield url
            status = "ok"
        finally:
            self._active.pop(key, None)
            end = time.monotonic()
            log.info(
                "photo status=%s bytes=%d gets=%d to_get_ms=%d after_get_ms=%d total_ms=%d",
                "revoked" if fetch.revoked else status,
                len(data),
                fetch.count,
                round(1000 * (fetch.first - fetch.start)) if fetch.first is not None else -1,
                round(1000 * (end - fetch.first)) if fetch.first is not None else -1,
                round(1000 * (end - fetch.start)),
            )

    async def get(self, req):
        key = req.match_info["key"]
        body = self._public.get(key)
        headers = {"X-Robots-Tag": "noindex", "X-Content-Type-Options": "nosniff"}
        if body is not None:
            headers.update({"Cache-Control": "public, max-age=31536000, immutable", "ETag": f'"{key}"'})
            if any(etag.value in ("*", key) for etag in req.if_none_match or ()):
                return web.Response(status=304, headers=headers)
        else:
            item = self._data.get(key)
            if item is None and self.origin:
                # Forward only the validated public key, never request headers.
                headers["Cache-Control"] = "no-store"
                try:
                    async with self.origin.request(
                        req.method, f"http://localhost/media/{key}.jpg", allow_redirects=False
                    ) as response:
                        if response.status != 200:
                            raise web.HTTPNotFound(headers=headers)
                        if response.content_length is not None:
                            headers["Content-Length"] = str(response.content_length)
                        return web.Response(
                            body=await response.read(), content_type="image/jpeg", headers=headers
                        )
                except ClientError, TimeoutError:
                    raise web.HTTPServiceUnavailable(headers=headers) from None
            if not item or item[0] < time.monotonic():
                raise web.HTTPNotFound(headers={"Cache-Control": "no-store"})
            body = item[1]
            if req.method == "GET" and (fetch := self._active.get(key)):
                fetch.seen()
            headers["Cache-Control"] = "no-store"
        return web.Response(body=body, content_type="image/jpeg", headers=headers)

    def routes(self, app):
        app.router.add_get("/media/{key:[a-zA-Z0-9_-]{32}}.jpg", self.get)

    async def server(self, health, port, *, hook=None):
        app = web.Application()
        self.routes(app)
        app.router.add_get("/health", health)
        if hook:
            from app.delivery.webhook import PATH

            app.router.add_post(PATH, hook.receive)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=20, auto_decompress=False)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", port).start()
        return runner
