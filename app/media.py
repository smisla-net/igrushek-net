"""Opaque one-use-period links for Telegram's inline photo downloads."""

import time
from collections import OrderedDict
from secrets import token_urlsafe

from aiohttp import web


class Photos:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self._data = OrderedDict()
        self.size = 0
        self.icons = {}

    def put(self, data: bytes, *, icon=None):
        now = time.monotonic()
        if icon and (key := self.icons.get(icon)) and key in self._data and self._data[key][0] > now + 60:
            return self.url(key)
        while self._data and (
            self.size + len(data) > 48 * 1024**2
            or len(self._data) >= 2048
            or next(iter(self._data.values()))[0] < now
        ):
            self.size -= len(self._data.popitem(last=False)[1][1])
        key = token_urlsafe(24)
        self._data[key] = (now + 240, data)
        self.size += len(data)
        if icon:
            self.icons[icon] = key
        return self.url(key)

    def url(self, key):
        return f"{self.base}/media/{key}.jpg"

    async def get(self, req):
        item = self._data.get(req.match_info["key"])
        if not item or item[0] < time.monotonic():
            raise web.HTTPNotFound()
        return web.Response(
            body=item[1],
            content_type="image/jpeg",
            headers={
                "Cache-Control": "no-store",
                "X-Robots-Tag": "noindex",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def routes(self, app):
        app.router.add_get("/media/{key:[a-zA-Z0-9_-]{32}}.jpg", self.get)

    async def server(self, health, port):
        app = web.Application()
        self.routes(app)
        app.router.add_get("/health", health)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", port).start()
        return runner
