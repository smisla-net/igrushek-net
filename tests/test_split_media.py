"""Receiver/worker boundaries, including the public HTTPS fallback."""

import asyncio
import socket
import time
from contextlib import aclosing
from unittest.mock import AsyncMock, Mock

import pytest
from aiohttp import ClientSession, UnixConnector, web
from aiohttp.test_utils import TestClient, TestServer

from app import db
from app.delivery import media_worker
from app.delivery.media import Photos
from app.delivery.telegram import Runtime
from app.delivery.turn_queue import WritePaused

BASE = "https://example.invalid"


def runtime():
    return Runtime(AsyncMock(), AsyncMock(), BASE, webhook=True)


async def test_public_fallback_tracks_reads_only_in_the_media_owner(tmp_path):
    external, owner = Photos(BASE), Photos(BASE)
    path = str(tmp_path / "socket")
    app = web.Application()
    external.routes(app)
    async with (
        media_worker.origin(owner, path),
        ClientSession(connector=UnixConnector(path=path)) as origin,
        TestClient(TestServer(app)) as client,
    ):
        external.origin = origin
        with owner.publication(b"board") as url:
            key = url.removeprefix(BASE)
            head = await client.head(key)
            assert head.status == 200 and head.content_length == 5
            assert owner.revoke_unread(url)
            assert (await client.get(key)).status == 404
        with owner.publication(b"move") as url:
            response = await client.get(url.removeprefix(BASE))
            assert await response.read() == b"move"
            assert response.headers["Cache-Control"] == "no-store"
            assert not owner.revoke_unread(url)
        assert not external._data
        assert (await client.get("/media/bad.jpg")).status == 404
        static = external.cover(b"static")
        assert await (await client.get(static.removeprefix(BASE))).read() == b"static"


async def test_throttle_wakes_and_reset_cross_process_without_echo():
    first, second = socket.socketpair()
    parent, child = runtime(), runtime()
    async with (
        aclosing(await media_worker.Channel.open(first)) as tx,
        aclosing(await media_worker.Channel.open(second)) as rx,
    ):
        tx.bind(parent)
        rx.bind(child)
        child.last_frame["inline"] = b"digest"
        child.changed["inline"] = asyncio.Event()
        parent.turns.throttle(time.monotonic(), 3)
        tx.send("commit", "inline", True, True)
        tx.send("photo")
        tx.send("stop")
        await asyncio.wait_for(rx.listen(child), 1)
        assert child.turns.blocked == pytest.approx(parent.turns.blocked, abs=0.01)
        assert child.changed["inline"].is_set() and not child.last_frame
        assert all(lane.changed.is_set() for lane in child.media)
        with pytest.raises(WritePaused):
            child.turns.check_write()
        assert child.media[0].available(child.turns.blocked + 3) == 2
        child.turns.throttle(time.monotonic(), 6)
        rx.send("turn")
        rx.send("done")
        await asyncio.wait_for(tx.listen(parent, ready=asyncio.Event()), 1)
        assert parent.turns.blocked == pytest.approx(child.turns.blocked, abs=0.01)
        assert parent.turns.changed.is_set()
        assert not rx.reader._buffer and not tx.reader._buffer


@pytest.mark.parametrize("sent", [True, False])
async def test_control_failure_hands_off_without_local_picture(sent, monkeypatch):
    app = runtime()
    app.outbound = Mock()
    app.board = AsyncMock()
    app.quick_controls = AsyncMock(return_value=sent)
    handoff = AsyncMock(return_value=True)
    monkeypatch.setattr(db, "defer_photo", handoff)
    item = {"target": "m:x", "id": "x", "inline_id": "inline", "tries": 0, "frame": "turn"}
    await app.deliver(item, interactive=True)
    app.quick_controls.assert_awaited_once()
    app.board.assert_not_called()
    handoff.assert_awaited_once_with(app.pool, item, 0)
    app.outbound.assert_called_once_with("photo")


async def test_worker_death_is_fatal_to_receiver(tmp_path, monkeypatch):
    monkeypatch.setattr(media_worker.tempfile, "tempdir", str(tmp_path))
    app = runtime()
    stub = """
import socket, sys
peer = socket.socket(fileno=int(sys.argv[1]))
peer.sendall(b'["ready"]\\n')
peer.recv(200)
peer.close()
"""
    async with asyncio.timeout(5):
        with pytest.raises(ExceptionGroup) as errors:
            async with media_worker.start(app, command=("-c", stub)):
                app.outbound("photo")
                await asyncio.Future()
    assert errors.value.subgroup(ConnectionError)
    assert app.photos.origin is None and app.outbound is None
    assert not list(tmp_path.iterdir())


async def test_batched_hands_keep_independent_permissions_and_versions(sql):
    await sql.execute("""
        INSERT INTO matches(id, game, users, names, inline_id, state, version)
        VALUES ('match','fleet',ARRAY[1,2],ARRAY['a','b'],'inline','{}',4);
        INSERT INTO profiles(uid, name, page)
        VALUES (1,'a','hand.match'),(2,'b','hand.match'),(3,'c','hand.match');
    """)
    lane = runtime().media[1]
    lane.active = 10
    hand = {"id": "match", "version": 4}
    assert await asyncio.gather(
        lane.current_hand(sql, 1, hand),
        lane.current_hand(sql, 2, dict(hand, version=3)),
        lane.current_hand(sql, 3, hand),
        lane.current_hand(sql, 2, hand),
    ) == [True, False, False, True]
    await sql.execute("UPDATE profiles SET page='home' WHERE uid=1")
    await sql.execute("UPDATE profiles SET can_message=false WHERE uid=2")
    assert not any(await asyncio.gather(*(lane.current_hand(sql, uid, hand) for uid in (1, 2))))


async def test_check_failure_never_confirms_a_private_edit(monkeypatch):
    lane = runtime().media[1]
    lane.active = 10
    monkeypatch.setattr(db, "current_hands", AsyncMock(side_effect=TimeoutError))
    results = await asyncio.gather(
        *(lane.current_hand(None, uid, {"id": "demo", "version": 2}) for uid in (1, 2)),
        return_exceptions=True,
    )
    assert all(isinstance(result, Exception) for result in results)
    assert not lane.checks


async def test_media_owner_drops_a_superseded_public_url(monkeypatch):
    app = runtime()
    app.on_turn_ready = Mock()
    item = {"id": "board", "inline_id": "inline", "version": 3, "state": {}}
    monkeypatch.setattr(db, "game_by_id", AsyncMock(return_value=dict(item, version=4)))
    page = Mock(image=b"jpeg", text="move", keyboard=None)
    await app.inline_screen(item, page, controls_sent=True)
    app.bot.edit_message_media.assert_not_called()
    assert not app.photos.size and not app.last_frame


async def test_mini_image_ids_cross_the_worker_boundary_and_expire_independently():
    from app.delivery import mini_covers

    first, second = socket.socketpair()
    parent, child = runtime(), runtime()
    async with (
        aclosing(await media_worker.Channel.open(first)) as tx,
        aclosing(await media_worker.Channel.open(second)) as rx,
    ):
        parent.outbound = tx.send
        child.uploader.prepare = AsyncMock(side_effect=["ttt-cover", "four-cover"])
        await mini_covers.prime(child, {"ttt": b"a", "four": b"b"}, rx.send)
        rx.send("done")
        await asyncio.wait_for(tx.listen(parent, ready=asyncio.Event()), 1)
        assert parent.mini_covers == child.mini_covers == {"ttt": "ttt-cover", "four": "four-cover"}
        mini_covers.forget(parent, "ttt", "ttt-cover")
        tx.send("stop")
        await asyncio.wait_for(rx.listen(child), 1)
        assert parent.mini_covers == child.mini_covers == {"four": "four-cover"}
