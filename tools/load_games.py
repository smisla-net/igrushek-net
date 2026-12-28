"""Synthetic, isolated move benchmark. Run via tools/load_games.sh only."""

import asyncio
import json
import math
import os
import resource
import socket
import sys
import time
from collections import Counter
from contextlib import aclosing, nullcontext
from contextvars import ContextVar
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

ACTIONS = (("mines", "c7"), ("fleet", "c10"), ("radio", "n"), ("ttt", "a3"), ("rps", "0"))
clock = time.monotonic
card_revision = ContextVar("card_revision")


def summary(values):
    xs = sorted(values)
    return (
        {str(p): round(xs[math.ceil(len(xs) * p / 100) - 1] * 1000) for p in (50, 95, 99, 100)}
        if xs
        else {}
    )


class Telegram:
    """Fixed transport latencies, no Bot, no token, no external network."""

    def __init__(self, polling=False, emit=None):
        self.emit = emit or self.observe
        self.render_stats = None
        self.polling = polling
        if polling:
            from aiogram.client.default import DefaultBotProperties

            from app.delivery.emoji_delivery import GameSession

            # Build the real outgoing form, without opening a session or socket.
            self.default = DefaultBotProperties()
            self.session = GameSession()
        self.start = {}
        self.scheduled = {}
        self.public_times = {}
        self.card_times = {}
        self.photos = {}
        self.buttons = {}
        self.private = {}
        self.calls = Counter()
        self.frames = {}
        self.waiters = {}
        self.private_text = {}
        self.photo_versions = {}
        self.live_versions = {}
        self.bytes = 0
        self.stage_bytes = 0

    def record(self, inline, markup):
        for row in markup.inline_keyboard:
            for b in row:
                if b.callback_data and b.callback_data.startswith("g:"):
                    version = int(b.callback_data.split(":")[2])
                    self.emit("button", inline, version, clock())
                    return version

    def observe(self, kind, *args):
        if kind == "button":
            inline, version, at = args
            self.frames.setdefault((inline, version), at)
            self.live_versions[inline] = version
            self.buttons.setdefault(inline, at - self.scheduled[inline, version])
            if waiter := self.waiters.get((inline, version)):
                waiter.set()
        elif kind == "public":
            inline, version, at, link = args
            self.calls["url" if link else "direct"] += 1
            self.photo_versions[inline] = version
            elapsed = at - self.scheduled[inline, version]
            self.public_times.setdefault((inline, version), elapsed)
            self.photos[inline] = elapsed
        elif kind == "private":
            inline, version, uid, at, caption, size = args
            self.calls["private"] += 1
            self.private_text[uid] = caption
            self.bytes += size
            elapsed = at - self.scheduled[inline, version]
            self.card_times.setdefault((inline, version, uid), elapsed)
            self.private[uid] = elapsed
        elif kind == "stage":
            self.stage_bytes += args[0]
            self.calls["stage"] += 1
        elif kind == "stats":
            self.render_stats = args
        else:
            raise AssertionError("unknown observation")

    async def answer_callback_query(self, *args, **kwargs):
        self.calls["answer"] += 1
        await asyncio.sleep(0.09)

    async def edit_message_caption(self, inline_message_id, **kwargs):
        if self.polling:
            from aiogram.methods import EditMessageCaption

            from app.delivery.emoji_delivery import _change

            request = EditMessageCaption(inline_message_id=inline_message_id, **kwargs)
            self.session.build_form_data(self, _change(request, False))
        self.calls["caption"] += 1
        await asyncio.sleep(0.10)
        self.record(inline_message_id, kwargs["reply_markup"])

    async def edit_message_media(self, media, inline_message_id=None, chat_id=None, **kwargs):
        if self.polling:
            from aiogram.methods import EditMessageMedia

            from app.delivery.emoji_delivery import _change

            request = EditMessageMedia(
                media=media, inline_message_id=inline_message_id, chat_id=chat_id, **kwargs
            )
            self.session.build_form_data(self, _change(request, False))
        if inline_message_id is None:
            await asyncio.sleep(0.18)
            self.emit(
                "private", *card_revision.get(), chat_id, clock(), media.caption, len(media.media.data)
            )
            return True
        link = media.media.startswith("https:")
        await asyncio.sleep(0.61 if link else 0.09)
        version = self.record(inline_message_id, kwargs["reply_markup"])
        self.emit("public", inline_message_id, version, clock(), link)
        return True

    async def stage(self, client, jpeg):
        assert jpeg[:2] == b"\xff\xd8"
        self.emit("stage", len(jpeg))
        await asyncio.sleep(0.20)
        return "mock-id"


def first_button(game, state):
    # The first hand can already total 21. Drawing again would be illegal.
    # Keep the shared keyboard identical regardless of a private hand.
    if game.key == "twenty":
        return "stand"
    if game.key in {"wave", "keys", "clues"}:
        # A letter is private. Time the public submission of a prepared draft.
        if game.key == "wave":
            # The random pair may itself contain the usual demo answer.
            word = next(w for w in ("вода", "снег", "фонарь") if w not in state["pair"])
        elif game.key == "keys":
            word = "я" * len(state["word"])
        if game.key == "clues":
            word = state["cards"][0][0].lower()
        state["_drafts"] = [word, ""]
        return "~ok"
    return next(
        action
        for row in game.view(state).rows
        for _, action in row
        if action not in {"-", "input", "cancel", "undo", "back"} and not action.startswith(("!", "?"))
    )


def observed(bot, pool, renderer, hook):
    class Observed(Runtime):
        async def _panel_page(self, uid, p):
            page, sensitive, hand = await super()._panel_page(uid, p)
            if hand:
                card_revision.set((hand["inline_id"], hand["version"]))
            return page, sensitive, hand

    return Observed(bot, pool, "https://benchmark.invalid", renderer=renderer, webhook=hook)


DSN = "postgresql://postgres@127.0.0.1:5432/load_test"


async def child(fd, path, username):
    async with (
        aclosing(await media_worker.Channel.open(socket.socket(fileno=int(fd)))) as channel,
        await db.pool(DSN) as pool,
        aclosing(rendering.Renderer()) as renderer,
    ):
        bot = Telegram(True, channel.send)
        runtime = observed(bot, pool, renderer, True)
        runtime.username = username
        runtime.uploader.client = object()
        await renderer.warm()
        before = renderer.completed
        with patch.object(telegram_upload, "stage", bot.stage):
            async with media_worker.origin(runtime.photos, path):
                await media_worker.run_lanes(runtime, channel)
        channel.send("stats", renderer.completed - before, len(renderer.pids))
        channel.send("done")


async def run(
    pool,
    renderer,
    players,
    interval,
    cards,
    offset,
    catalog,
    repeat=False,
    polling=False,
    hook=False,
    steady=False,
    long_game=False,
):
    split = hook and os.getenv("GAME_SPLIT_MEDIA", "1") != "0"
    bot = Telegram(polling or hook)
    runtime = observed(bot, pool, None if split else renderer, hook)
    if hook:
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer

        from app.delivery.webhook import CONNECTIONS, HEADER, PATH, Webhook

        receiver = Webhook(runtime, runtime.photos.base)
        receiver.ready = True
        server = web.Application()
        server.router.add_post(PATH, receiver.receive)
        client = TestClient(TestServer(server))
        slots = asyncio.Semaphore(CONNECTIONS)

        async def post(update):
            cb = update.callback_query
            body = {
                "update_id": update.update_id,
                "callback_query": {
                    "id": cb.id,
                    "from": vars(cb.from_user),
                    "data": cb.data,
                    "inline_message_id": cb.inline_message_id,
                    "chat_instance": cb.chat_instance,
                },
            }
            # Same simulated RTT as polling. A connection remains busy until ACK.
            async with slots:
                await asyncio.sleep(0.03)
                async with client.post(PATH, json=body, headers={HEADER: receiver.secret}) as reply:
                    assert reply.status == 200
                    if payload := await reply.read():
                        answer = json.loads(payload)
                        assert answer["method"] == "answerCallbackQuery"
                        assert answer["callback_query_id"] == cb.id
                        bot.calls["inline_answer"] += 1
                await asyncio.sleep(0.03)

    before = renderer.completed
    runtime.replies = set()
    runtime.username = "DemoBot"
    runtime.uploader.client = object()
    updates, matches, profiles = [], [], []
    for i in range(players // 2):
        key, action = (ALL[i].key, None) if catalog else ACTIONS[i % len(ACTIONS)]
        if repeat:
            key, action = ("gomoku", "a8") if long_game else ("ttt", "a3")
        uid = 1 + 2 * (offset + i)
        inline = f"inline-{uid}"
        mid = service.slot(inline)
        state = service.new_round(GAMES[key], uid) | {"_animals": ["bear", "fox"]}
        if catalog:
            action = first_button(GAMES[key], state)
        names = [f"Alex {uid}", f"Alex {uid + 1}"]
        matches.append((mid, key, [uid, uid + 1], names, inline, inline, state))
        if cards:
            profiles.extend((uid + seat, names[seat], "hand." + mid) for seat in (0, 1))
        actor = NS(id=uid, is_bot=False, first_name=names[0], language_code="ru")
        cb = NS(
            id=str(uid),
            from_user=actor,
            inline_message_id=inline,
            chat_instance=inline,
            message=None,
            data=f"g:{mid}:1:{action}",
        )
        updates.append(
            NS(
                update_id=uid,
                callback_query=cb,
                inline_query=None,
                message=None,
                chosen_inline_result=None,
            )
        )
    await pool.executemany(
        "INSERT INTO matches(id,game,users,names,inline_id,room,state,version) VALUES($1,$2,$3,$4,$5,$6,$7,1)",
        matches,
    )
    if profiles:
        await pool.executemany(
            "INSERT INTO profiles(uid,name,page,screen,screen_protected) VALUES($1,$2,$3,1,true)",
            profiles,
        )
    peak = 0
    accepted = []
    if hook:
        await client.start_server()
    button_times = []
    # 20 moves on a full 8x8 keyboard per pair. Fill two and a half
    # rows in order, so neither colour can complete a five.
    sequence = (
        tuple(f"{chr(97 + n % 8)}{8 - n // 8}" for n in range(20))
        if long_game
        else ("a3", "a2", "b3", "b2", "c1")
    )

    async def tap(i, update):
        due = start + i * interval
        await asyncio.sleep(max(0, due - clock()))
        cb = update.callback_query
        bot.start[cb.inline_message_id] = bot.start[cb.from_user.id] = bot.start[cb.from_user.id + 1] = (
            due
        )
        uid = cb.from_user.id
        card = cb.inline_message_id
        for j in range(len(sequence) if repeat else 1):
            if repeat:
                if j and steady:
                    # One turn per board in each sweep. Keep the original due
                    # time so stalls remain visible even if a board is late.
                    due = start + (j * len(updates) + i) * interval
                    await asyncio.sleep(max(0, due - clock()))
                elif j:
                    await asyncio.sleep(0.15)
                    due = clock()
                cb.from_user.id = uid + j % 2
                cb.from_user.first_name = f"Alex {cb.from_user.id}"
                update.update_id = 100000 + uid * 32 + j
                cb.id = str(update.update_id)
                cb.data = f"g:{service.slot(card)}:{j + 1}:{sequence[j]}"
                bot.start[card] = due
                for seat in (uid, uid + 1):
                    bot.start[seat] = due
            bot.scheduled[card, j + 2] = due
            if repeat:
                bot.waiters[card, j + 2] = asyncio.Event()
            if hook:
                await post(update)
            else:
                await runtime.event(update)
            accepted.append(clock() - due)
            if repeat:
                # Wait for this exact revision without a high-frequency poll
                # per simulated player when the application falls behind.
                await bot.waiters[card, j + 2].wait()
                del bot.waiters[card, j + 2]
                button_times.append(bot.frames[card, j + 2] - due)

    async def intake():
        if not polling:
            await asyncio.gather(*(tap(i, update) for i, update in enumerate(updates)))
            return
        # An already waiting queue of updates. Simulate a 60 ms long-poll RTT
        # and the same commit barrier between 100-update pages as Runtime._poll.
        for base in range(0, len(updates), 100):
            await asyncio.sleep(0.06)
            await asyncio.gather(*(tap(i, u) for i, u in enumerate(updates[base : base + 100], base)))

    async def watch():
        nonlocal peak
        while True:
            count = await pool.fetchval("SELECT count(*) FROM delivery")
            peak = max(peak, count)
            if len(accepted) == len(updates) * (len(sequence) if repeat else 1) and not count:
                return
            await asyncio.sleep(0.05)

    owner = (
        media_worker.start(runtime, command=(__file__, "--media"), observe=bot.observe)
        if split
        else nullcontext()
    )
    await pool.execute("TRUNCATE latency_samples")
    placement = None
    async with owner as pid, runtime.monitor.watch(pool, "receiver"):
        if split:
            assert pid != os.getpid()
            if os.getenv("GAME_MEDIA_CPUS"):
                media_mask = {int(v) for v in os.environ["GAME_MEDIA_CPUS"].split(",")}
                assert os.sched_getaffinity(pid) == media_mask
                assert not os.sched_getaffinity(0) & media_mask
                placement = [len(os.sched_getaffinity(0)), len(media_mask)]
        main_start = time.process_time()
        cpu_start = cpu_snapshot()
        start = clock()
        with patch.object(telegram_upload, "stage", bot.stage):
            modes = getattr(telegram, "WORKER_MODES", (True,) + (False,) * 5)
            tasks = [asyncio.create_task(runtime.worker(inline_only=mode)) for mode in modes if not split]
            tasks.extend(
                asyncio.create_task(lane.run(pool, runtime.deliver))
                for lane in runtime.media
                if not split
            )
            tasks.append(asyncio.create_task(runtime.turns.run(pool, runtime.deliver)))
            try:
                async with asyncio.timeout(180):
                    await asyncio.gather(watch(), intake())
                elapsed = clock() - start
                cpu_end = cpu_snapshot()
                main_busy = time.process_time() - main_start
                await asyncio.gather(*runtime.replies)
            finally:
                if hook:
                    await client.close()
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    applied = await pool.fetchval(
        "SELECT count(*) FROM matches WHERE version=$2 AND id=ANY($1)",
        [m[0] for m in matches],
        len(sequence) + 1 if repeat else 2,
    )
    expected = {m[4]: len(sequence) + 1 if repeat else 2 for m in matches}
    if bot.live_versions != expected:
        missing = [m[1] for m in matches if bot.live_versions.get(m[4]) != expected[m[4]]]
        raise AssertionError(f"Missing final keyboard for {Counter(missing)}, updated {applied}")
    assert bot.photo_versions == expected, "missing final photo"
    if repeat:
        from app.play import personal

        assert len(button_times) == len(matches) * len(sequence)
        for mid, _, users, *_ in matches:
            match = await db.game_by_id(pool, mid)
            for uid in users:
                with rendering.capture(renderer):
                    final_caption = personal.screen(match, uid).text
                assert bot.private_text[uid] == final_caption, "stale final personal card"
    observed_counts = Counter()
    for row in await pool.fetch("SELECT summary FROM latency_samples"):
        for key, counts in row["summary"]["ms"].items():
            observed_counts[key] += sum(counts.values())
    if split:
        assert observed_counts["hook"] == len(accepted)
        assert observed_counts["photo"] == len(bot.public_times)
        assert observed_counts["hand"] == len(bot.card_times)
    print(
        json.dumps(
            {
                "players": players,
                "placement": placement,
                "observations": observed_counts,
                "interval_ms": interval * 1000,
                "cards": cards,
                "applied": len(accepted),
                "offered_per_second": round(1 / interval, 1)
                if interval and not (repeat and not steady)
                else None,
                "stage_bytes": bot.stage_bytes,
                "main_cores": round(main_busy / elapsed, 3),
                "cpu": cpu_report(cpu_start, cpu_end, elapsed),
                "repeat": repeat,
                "steady": steady,
                "long_game": long_game,
                "polling": polling,
                "webhook": hook,
                "batched": runtime.intake.committed,
                "within_second": sum(t <= 1 for t in (button_times or bot.buttons.values())),
                "photo_frames": len(bot.public_times),
                "private_frames": len(bot.card_times),
                "photo_within_second": sum(t <= 1 for t in bot.public_times.values()),
                "private_within_second": sum(t <= 1 for t in bot.card_times.values()),
                "photo_all_ms": summary(bot.public_times.values()),
                "private_all_ms": summary(bot.card_times.values()),
                "private_bytes": bot.bytes,
                "photos": len(bot.photos),
                "private": len(bot.private),
                "calls": bot.calls,
                "peak": peak,
                "turn_peak": runtime.turns.peak,
                "elapsed_s": round(elapsed, 2),
                "moves_s": round(len(accepted) / elapsed, 2),
                "accepted_ms": summary(accepted),
                "buttons_ms": summary(button_times or bot.buttons.values()),
                "photos_ms": summary(bot.photos.values()),
                "deferred": runtime.deferred_frames,
                "split": split,
                "renders": bot.render_stats[0] if split else renderer.completed - before,
                "processes": bot.render_stats[1] if split else len(renderer.pids),
                "memory_peak_mib": memory_peak(),
                "catalog_ms": {
                    m[1]: round(bot.photos[m[4]] * 1000) if m[4] in bot.photos else None for m in matches
                }
                if catalog
                else None,
                "private_ms": summary(bot.private.values()),
                "rss_mib": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
            }
        ),
        flush=True,
    )
    assert applied == len(updates) == len(bot.photos) == len(bot.buttons)
    assert len(bot.private) == len(profiles)
    assert bot.calls["answer"] + bot.calls["inline_answer"] == len(accepted)


def cpu_snapshot():
    # cgroup v2 includes the main process and all Pillow workers.
    root = Path("/sys/fs/cgroup")
    try:
        times = dict(line.split() for line in (root / "cpu.stat").read_text().splitlines())
        pressure = (root / "cpu.pressure").read_text().splitlines()[0]
        return (
            int(times["usage_usec"]),
            int(times.get("throttled_usec", 0)),
            int(pressure.split("total=")[1]),
        )
    except OSError, IndexError, ValueError, KeyError:
        return None


def cpu_report(before, after, elapsed):
    if before is None or after is None:
        return None
    used, limited, waiting = [(b - a) / 1e6 for a, b in zip(before, after, strict=True)]
    return {
        "cores_used": round(used / elapsed, 2),
        "throttled_s": round(limited, 2),
        "waiting_s": round(waiting, 2),
    }


def memory_peak():
    for name in ("memory.peak", "memory/memory.max_usage_in_bytes"):
        path = Path("/sys/fs/cgroup") / name
        if path.exists():
            return round(int(path.read_text()) / 2**20)


async def main():
    if {iface.name for iface in Path("/sys/class/net").iterdir()} != {"lo"}:
        raise SystemExit("Run inside the isolated loopback namespace via tools/load_games.sh")
    media_worker.prepare_imports(
        uploader=sys.argv[1] == "--media" or os.getenv("GAME_SPLIT_MEDIA") == "0"
    )
    if sys.argv[1] == "--media":
        return await child(*sys.argv[2:])
    pool = await db.pool(DSN)
    async with pool, pool.acquire() as leader:
        await db.setup(leader)
        renderer = rendering.Renderer()
        try:
            if os.getenv("GAME_SPLIT_MEDIA") == "0" or not all(
                case.startswith("hook") for case in sys.argv[1:]
            ):
                await renderer.warm()
            await scenarios(pool, renderer)
        finally:
            await renderer.aclose()


async def scenarios(pool, renderer):
    for i, case in enumerate(sys.argv[1:]):
        count, interval, cards = case.split("/")
        hook = count.startswith("hook")
        count = count.removeprefix("hook")
        catalog = count == "catalog"
        long_game = count.startswith("long")
        steady = long_game or count.startswith("steady")
        repeat = steady or count.startswith("repeat")
        polling = count.startswith("poll")
        players = (
            2 * len(ALL)
            if catalog
            else int(
                count.removeprefix("repeat")
                .removeprefix("steady")
                .removeprefix("long")
                .removeprefix("poll")
            )
        )
        interval, cards = int(interval), int(cards)
        assert 2 <= players <= 1000 and not players % 2 and 0 <= interval <= 1000 and cards in (0, 1)
        assert not repeat or cards
        assert not steady or (interval and hook)
        assert not polling or interval == 0
        assert not (polling and hook)
        await run(
            pool,
            renderer,
            players,
            interval / 1000,
            bool(cards),
            i * 1000,
            catalog,
            repeat,
            polling,
            hook,
            steady,
            long_game,
        )


if __name__ == "__main__":
    # Keep the heavy Telegram client out of spawned Pillow workers.
    from app import db
    from app.catalog import ALL, GAMES
    from app.delivery import media_worker, telegram, telegram_upload
    from app.delivery.telegram import Runtime
    from app.graphics import rendering
    from app.play import service

    asyncio.run(main())
