"""One supervised media owner per webhook receiver. PostgreSQL owns the work."""

import asyncio
import gc
import json
import logging
import os
import socket
import sys
import tempfile
import time
from contextlib import aclosing, asynccontextmanager, contextmanager

log = logging.getLogger("bot")


def prepare_imports(*, uploader):
    # Telethon builds a large graph of generated TL classes. Only the uploader
    # needs it. Exclude long-lived schema objects from repeated full GC walks.
    if uploader:
        from telethon import TelegramClient  # noqa: F401

    gc.collect()
    gc.freeze()


class Channel:
    """Private, inherited socket. Loss of a wakeup is harmless to the outbox."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer

    @classmethod
    async def open(cls, sock):
        return cls(*await asyncio.open_connection(sock=sock))

    async def aclose(self):
        self.writer.close()
        await self.writer.wait_closed()

    def send(self, kind, *args):
        if self.writer.transport.get_write_buffer_size() > 1024**2:
            self.writer.transport.abort()
            raise ConnectionError("stalled media channel")
        self.writer.write(json.dumps((kind, *args)).encode() + b"\n")

    def bind(self, runtime):
        runtime.turns.on_block = lambda deadline: self.send("block", deadline)

    async def listen(self, runtime, *, ready=None, observe=None):
        while True:
            line = await asyncio.wait_for(
                self.reader.readline(), 30 if ready is not None and ready.is_set() else None
            )
            if not line:
                raise ConnectionError("lost media peer")
            kind, *args = json.loads(line)
            if kind == "stop" and ready is None:
                return
            if kind == "done" and ready is not None:
                return
            if kind == "ready":
                ready.set()
            elif kind == "beat":
                continue
            elif kind == "block":
                now = time.monotonic()
                if args[0] > now:
                    runtime.turns.throttle(now, args[0] - now, remote=True)
            elif kind == "turn":
                runtime.turns.changed.set()
            elif kind == "photo":
                runtime.media[0].changed.set()
            elif kind == "commit":
                runtime.notify_media(*args)
            elif kind == "mini_cover" and ready is not None:
                key, fid = args
                runtime.mini_covers[key] = fid
            elif kind == "mini_reject" and ready is None:
                from app.delivery import mini_covers

                mini_covers.forget(runtime, *args)
            elif observe:
                observe(kind, *args)
            else:
                raise ValueError("unexpected media signal")


@asynccontextmanager
async def origin(photos, path):
    from aiohttp import web

    app = web.Application()
    photos.routes(app)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=3)
    await runner.setup()
    try:
        await web.UnixSite(runner, path).start()
        yield
    finally:
        await runner.cleanup()


@contextmanager
def placement(pid):
    """Optional Linux affinity within the container's existing CPU allocation."""
    value = os.getenv("GAME_MEDIA_CPUS", "").strip()
    if not value:
        yield
        return
    allowed = os.sched_getaffinity(0)
    media = {int(item) for item in value.split(",")}
    if not media < allowed:
        raise ValueError("GAME_MEDIA_CPUS must leave a receiver CPU and stay inside the cpuset")
    # Set the new process mask before it creates any render workers. They
    # inherit it on spawn. This does not exclude unrelated host services.
    os.sched_setaffinity(pid, media)
    try:
        os.sched_setaffinity(0, allowed - media)
        if os.sched_getaffinity(pid) != media or os.sched_getaffinity(0) != allowed - media:
            raise RuntimeError("CPU assignment mismatch")
        log.info("CPU placement receiver=%d media=%d", len(allowed - media), len(media))
        yield
    finally:
        os.sched_setaffinity(0, allowed)


@asynccontextmanager
async def start(runtime, *, command=("-m", "app.delivery.media_worker"), observe=None):
    """Keep the advisory lock in the receiver until the media owner exits."""
    from aiohttp import ClientSession, ClientTimeout, UnixConnector

    local, peer = socket.socketpair()
    with tempfile.TemporaryDirectory(prefix="boards-") as work, local, peer:
        path = work + "/origin"
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            *command,
            str(peer.fileno()),
            path,
            runtime.username,
            pass_fds=(peer.fileno(),),
            stdin=asyncio.subprocess.DEVNULL,
        )
        peer.close()
        try:
            with placement(proc.pid):
                async with (
                    aclosing(await Channel.open(local)) as channel,
                    ClientSession(
                        connector=UnixConnector(path=path, limit=48), timeout=ClientTimeout(total=4)
                    ) as client,
                    asyncio.TaskGroup() as group,
                ):
                    ready = asyncio.Event()
                    listener = group.create_task(channel.listen(runtime, ready=ready, observe=observe))
                    await asyncio.wait_for(ready.wait(), 90)
                    channel.bind(runtime)
                    runtime.outbound = channel.send
                    runtime.photos.origin = client
                    try:
                        yield proc.pid
                    finally:
                        runtime.outbound = runtime.photos.origin = runtime.turns.on_block = None
                        if not listener.done():
                            channel.send("stop")
                            await asyncio.wait_for(listener, 8)
        finally:
            try:
                await asyncio.wait_for(proc.wait(), 10)
            except TimeoutError:
                proc.kill()
                await proc.wait()


async def run_lanes(runtime, channel, *, production=False):
    from app.delivery.telegram import WORKER_MODES

    channel.bind(runtime)
    runtime.on_turn_ready = lambda: channel.send("turn")

    async def heartbeat():
        while True:
            await asyncio.sleep(4)
            channel.send("beat")

    async with runtime.monitor.watch(runtime.pool, "media"), asyncio.TaskGroup() as group:
        tasks = [group.create_task(heartbeat())]
        tasks.extend(group.create_task(lane.run(runtime.pool, runtime.deliver)) for lane in runtime.media)
        tasks.extend(group.create_task(runtime.worker(inline_only=mode)) for mode in WORKER_MODES)
        if production:
            from app.club import reminders
            from app.delivery import mini_covers
            from app.management import broadcast

            runtime.replies = set()
            tasks.extend(
                (
                    group.create_task(runtime.uploader.run(runtime.bot.id)),
                    group.create_task(mini_covers.maintain(runtime, channel.send)),
                    group.create_task(broadcast.worker(runtime.pool, runtime.bot)),
                    group.create_task(
                        reminders.worker(runtime.pool, runtime.bot, renderer=runtime.renderer)
                    ),
                )
            )
        channel.send("ready")
        try:
            await channel.listen(runtime)
        finally:
            for task in tasks:
                task.cancel()
            pending = list(runtime.warming.values())
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            if production:
                cleanup, runtime.replies = runtime.replies, None
                if cleanup:
                    _, unfinished = await asyncio.wait(cleanup, timeout=5)
                    for task in unfinished:
                        task.cancel()
                    await asyncio.gather(*unfinished, return_exceptions=True)


async def main(fd, path, username):
    from aiogram import Bot

    from app import db
    from app.delivery import emoji_delivery
    from app.delivery.telegram import Runtime
    from app.graphics import rendering

    prepare_imports(uploader=True)
    async with (
        aclosing(await Channel.open(socket.socket(fileno=int(fd)))) as channel,
        await db.pool(os.environ["DATABASE_URL"]) as pool,
        Bot(os.environ["BOT_TOKEN"], session=emoji_delivery.GameSession(limit=160)) as bot,
        aclosing(rendering.Renderer()) as renderer,
    ):
        emoji_delivery.install(bot)
        runtime = Runtime(bot, pool, os.environ["MEDIA_BASE_URL"], renderer=renderer, webhook=True)
        runtime.username = username
        await renderer.warm()
        async with origin(runtime.photos, path):
            await run_lanes(runtime, channel, production=True)
        channel.send("done")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        asyncio.run(main(*sys.argv[1:]))
    except Exception as exc:  # noqa: BLE001 - no credentials or Telegram payloads in logs
        log.error("media worker stopped %s", type(exc).__name__)
        raise SystemExit(1) from None
