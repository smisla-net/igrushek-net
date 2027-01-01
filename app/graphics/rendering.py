"""Bounded JPEG workers. Keep Telegram objects, SQL connections and keyboards in the poller."""

import asyncio
import logging
import multiprocessing
import os
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from app import locales
from app.graphics import brand

log = logging.getLogger("bot")
_capture = ContextVar("collect_artwork", default=False)


@dataclass(frozen=True, slots=True)
class Artwork:
    draw: Callable
    args: tuple
    kwargs: dict
    language: str
    variant: int

    def render(self):
        # A contest ribbon and its underlying game are one job, without a
        # round trip through the parent for the intermediate full-size JPEG.
        args = [a.render() if isinstance(a, Artwork) else a for a in self.args]
        token = brand.variant.set(self.variant)
        try:
            with locales.using(self.language):
                return self.draw(*args, **self.kwargs)
        finally:
            brand.variant.reset(token)


def artwork(draw):
    """Capture at the drawing boundary, after game logic and presentation."""

    @wraps(draw)
    def wrapper(*args, **kwargs):
        if _capture.get():
            return Artwork(wrapper, args, kwargs, locales.language(), brand.variant.get())
        return draw(*args, **kwargs)

    return wrapper


@contextmanager
def capture(renderer):
    # asyncio.to_thread propagates this context, including across a screen
    # built in several async steps. Standalone render tools still return bytes.
    token = _capture.set(renderer is not None)
    try:
        yield
    finally:
        _capture.reset(token)


def _run(job):
    return os.getpid(), job.render()


class Renderer:
    """Two isolated Pillow processes shared by public boards and protected panels."""

    def __init__(self, workers=2):
        self.workers = workers
        self.slots = asyncio.Semaphore(workers)
        self.waiting = 0
        self.completed = 0
        self.pids = set()
        self._pool = self._create()

    def _create(self):
        # Never fork the live HTTP client or PostgreSQL connection pool.
        return ProcessPoolExecutor(
            max_workers=self.workers, mp_context=multiprocessing.get_context("spawn")
        )

    async def warm(self):
        # Preload the image libraries and studio assets before polling begins.
        from app.graphics import picture

        with capture(self):
            jobs = [picture.thumb(key) for key in picture.MODE_THUMBS]
        return dict(
            zip(picture.MODE_THUMBS, await asyncio.gather(*(self.draw(job) for job in jobs)), strict=True)
        )

    async def draw(self, job: Artwork):
        self.waiting += 1
        try:
            await self.slots.acquire()
        finally:
            self.waiting -= 1
        try:
            # Other callers may have observed and replaced the same dead pool.
            for attempt in range(2):
                pool = self._pool
                try:
                    pid, image = await asyncio.get_running_loop().run_in_executor(pool, _run, job)
                except BrokenProcessPool:
                    if pool is self._pool:
                        log.warning("restarting image workers")
                        pool.shutdown(wait=False, cancel_futures=True)
                        self.pids.clear()
                        self._pool = self._create()
                    if attempt:
                        raise
                else:
                    if pool is self._pool and pid not in self.pids:
                        self.pids.add(pid)
                        log.info("image worker ready pid=%d", pid)
                    self.completed += 1
                    return image
        finally:
            self.slots.release()

    async def aclose(self):
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)


async def resolve(image, renderer):
    if isinstance(image, Artwork):
        return await renderer.draw(image)
    return image


class PublicFields:
    """One short-lived draw per identical public field. Never accepts a private hand."""

    def __init__(self):
        self.pending = OrderedDict()

    async def draw(self, mid, image, renderer):
        if not isinstance(image, Artwork):
            return image
        key = (mid, image.language)
        entry = self.pending.get(key)
        # Check the actual inputs too, including variant, names and public
        # view. A revision number alone cannot describe every screen.
        if entry and entry[0] == image:
            return await asyncio.shield(entry[1])
        task = asyncio.create_task(renderer.draw(image))
        self.pending[key] = image, task
        self.pending.move_to_end(key)
        if len(self.pending) > 96:
            self.pending.popitem(last=False)

        def forget():
            current = self.pending.get(key)
            if current and current[1] is task:
                del self.pending[key]

        def finished(future):
            if future.cancelled() or future.exception():
                forget()
            else:
                asyncio.get_running_loop().call_later(2, forget)

        task.add_done_callback(finished)
        return await asyncio.shield(task)
