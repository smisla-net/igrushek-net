"""Play the catalogue using real inline results, keyboards and disposable PostgreSQL schemas.

Run with pytest -s to see successful button presses (join and rejected requests excluded).
The solver may inspect a deal, but can only commit actions advertised on the current card.
"""

import random
import re
import sys
from collections import deque
from types import SimpleNamespace as NS

import pytest

from app import db, locales
from app.catalog import GAMES
from app.games.tactics import radio
from app.model import Invalid
from app.play import mini, mini_photo, personal, service, ui

PLAYERS = (NS(id=401, first_name="Анна"), NS(id=402, first_name="Лев"))
SPECTATOR = NS(id=403, first_name="Женя")
CARD = "full-game-card"
ROOM = "two-person-chat"
MATE = ("sf2", "mf2f3", "se7", "me7e5", "sg2", "mg2g4", "sd8", "md8h4")


def seed_deal(key, monkeypatch):
    # Restrict the reproducible shuffle to this engine. Invitation IDs stay random.
    engine = sys.modules[GAMES[key].new.__module__]
    rng = random.Random("full-match/" + key)
    if hasattr(engine, "RNG"):
        monkeypatch.setattr(engine, "RNG", rng)
    elif getattr(engine, "random", None) is random:
        monkeypatch.setattr(engine, "random", rng)


def safe_route(state):
    """Find a route from the two radio operators' maps, within the fuel and anchor limits."""
    queue = deque([(state["pos"], state["power"], ())])
    seen = set()
    while queue:
        pos, power, moves = queue.popleft()
        if pos == radio.PORT:
            return moves
        if (pos, power) in seen or len(moves) >= 2 * state["fuel"]:
            continue
        seen.add((pos, power))
        for direction, step in radio.NEIGHBORS[pos].items():
            if step in state["mines"]:
                continue
            landing = radio.PORT if step == radio.PORT else state["drift"][step]
            if landing not in state["mines"]:
                queue.append((landing, power, (*moves, direction, "drift")))
            if power:
                queue.append((step, power - 1, (*moves, direction, "anchor")))
    pytest.fail("No safe route to the port")


async def tap(pool, user, data):
    data = mini.callback_data(data)
    cb = NS(from_user=user, data=data, inline_message_id=CARD, chat_instance=ROOM, message=None)
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(conn, cb)


async def start(pool, key):
    host, guest = PLAYERS
    (invite,) = await service.inline(pool, NS(query=key, from_user=host), {})
    assert invite.id.startswith("j:") and invite.id.endswith(":" + key)
    chosen = NS(from_user=host, result_id=invite.id, inline_message_id=CARD, query=key)
    async with pool.acquire() as conn, conn.transaction():
        await service.chosen(conn, chosen)
    waiting = await db.game_by_id(pool, service.slot(CARD))
    assert waiting["users"] == [host.id]
    join = ui.match_screen(waiting).keyboard.inline_keyboard[0][0].callback_data
    assert join == invite.reply_markup.inline_keyboard[0][0].callback_data == invite.id
    await tap(pool, guest, join)
    match = await db.game_by_id(pool, waiting["id"])
    assert match["users"] == [host.id, guest.id] and match["room"] == ROOM
    assert match["game"] == key and match["version"] == 1
    with pytest.raises(Invalid):
        await tap(pool, SPECTATOR, join)
    return match


def buttons(match):
    screen = ui.match_screen(match)
    early = ui.match_screen(match, controls_only=True)
    assert early.image == b""
    assert early.text == screen.text and early.keyboard == screen.keyboard
    assert screen.image.startswith(b"\xff\xd8") and screen.image.endswith(b"\xff\xd9")
    assert len(screen.text.encode("utf-16-le")) <= 2048
    rows = early.keyboard.inline_keyboard
    assert all(1 <= len(row) <= 8 for row in rows) and sum(map(len, rows)) <= 100
    prefix = f"g:{match['id']}:{match['version']}:"
    actions = {}
    for row in rows:
        for button in row:
            data = button.callback_data
            if data and data.startswith("g:"):
                assert data.startswith(prefix) and len(data.encode()) <= 64
                actions[data.removeprefix(prefix)] = data
    if not mini.enabled(match):
        return actions
    # Compare every position with the ordinary keyboard, including hidden
    # hands, the Cyrillic draft controls, promoted pieces and forced jumps.
    moves = {a for a in actions if not a.startswith("!")}
    if match["game"] == "radio" and "?radar" in moves:
        moves.add("?brief")
    for lang in ("en", "zh", "ru"):
        with locales.using(lang):
            for fallback in (True, False):
                page = mini.render(match, "example_bot", fallback=fallback)
                rows = page.keyboard.inline_keyboard
                assert all(1 <= len(row) <= 8 for row in rows)
                assert sum(map(len, rows)) <= 100
                embedded = re.findall(r' data="([^"]+)"', page.text)
                assert not fallback or not embedded
                wire = embedded + [b.callback_data for row in rows for b in row if b.callback_data]
                playable = {}
                for item in wire:
                    assert len(item.encode()) <= 64
                    data = mini.callback_data(item)
                    if data.startswith("g:"):
                        assert data.startswith(prefix)
                        playable[data.removeprefix(prefix)] = item
                assert moves == {a for a in playable if not a.startswith("!")}
                if "result" in match["state"]:
                    assert {"!again", "!score", "!rules"} <= playable.keys()
                else:
                    assert {"!tip", "!who", "!rules", "!example", "!sync", "!give"} <= playable.keys()
    # Press the exact new Rich HTML payload, in the same deterministic order
    # as the old solver, and send it through the webhook's normalizer.
    return {action: playable[action] for action in actions if action in playable}


def word_action(key, state, seat):
    if key == "letters":
        if not state["tried"]:
            return "l0"
        if not state.get("_typing"):
            return "~open"
    if key == "wave":
        word = "путеводитель"
    elif key == "clues":
        word = state["cards"][len(state["cleared"])][0]
    elif key == "keys" and not state["attempts"]:
        # Give the second player a chance to answer.
        word = "я" * len(state["word"])
    else:
        word = state["word"]
    draft = state.get("_drafts", ["", ""])[seat]
    assert word.lower().startswith(draft)
    return "~ok" if len(draft) == len(word) else "~" + word[len(draft)].lower()


def choose(key, state, seat, buttons):
    options = [
        a for a in buttons if not a.startswith(("!", "?", "~")) and a not in ("back", "cancel", "undo")
    ]
    if key in ("wave", "letters", "keys", "clues"):
        return word_action(key, state, seat)
    if key == "chess":
        return MATE[state["_step"]]
    if key == "sudoku" and (pos := state["selected"]) >= 0:
        return f"d{pos}x{state['solution'][pos]}"
    if key == "cipher":
        return state["codes"][1 - seat][len(state["draft"])]
    if key == "pairs" and len(state["open"]) == 1:
        first = state["deck"][state["open"][0]]
        # One mismatch changes the active player. Then find the actual pairs.
        return next(a for a in options if (state["deck"][int(a)] == first) == bool(state["turns"]))
    if key == "fleet":
        occupied = {pos for ship in state["ships"][1 - seat] for pos in ship}
        return next(a for a in options if (int(a[1:]) in occupied) == bool(state["shots"][seat]))
    if key == "dig":
        return f"c{state['tombs'][len(state['opened'])]}"
    if key == "fifth":
        ballot = state["ballots"][state["rounds"]]
        return max(options, key=lambda a: len(set(ballot[int(a)]).intersection(state["target"])))
    if key == "unique" and "ok" not in options:
        return next(a for a in options if int(a) not in state["picks"][seat])
    if key == "bullets":
        return "shoot" if state["rounds"] and seat == 0 else "load"
    if key in ("rps", "elements", "tug", "auction"):
        return str(seat)
    if key == "bluff" and "call" in options:
        return "call"
    if key == "twenty":
        return "stand"
    if key == "balloon" and state["size"] >= seat + 1:
        return "bank"
    return options[0]


@pytest.mark.parametrize("key", GAMES)
async def test_full_match(sql, key, monkeypatch):
    seed_deal(key, monkeypatch)
    # Chess defaults to the full keyboard. Exercise the opt-in photo view here.
    if key == "chess":
        await sql.execute(
            "INSERT INTO profiles(uid,name,layout_mode) VALUES($1,'A','mini')", PLAYERS[0].id
        )
    match = await start(sql, key)
    assert mini.enabled(match)
    if key in mini_photo.GAMES:
        preview = mini.render(match, "example_bot")
        assert preview.image and "<table" not in preview.text
        (open_pad,) = (
            button.callback_data
            for row in preview.keyboard.inline_keyboard
            for button in row
            if (button.callback_data or "").endswith(":!keys")
        )
        await tap(sql, PLAYERS[0], open_pad)
        match = await db.game_by_id(sql, match["id"])
        assert match["state"]["_mini"] == "keys"
    route = safe_route(match["state"]) if key == "radio" else None
    counts = [0, 0]
    for _ in range(350):
        state = match["state"]
        if "result" in state:
            break
        seat = state["turn"] if "turn" in state else state["pending"].index(None)
        actions = buttons(match)
        action = route[state["_step"]] if route else choose(key, state, seat, actions)
        assert action in actions and not action.startswith(("!", "?")), (key, action, actions)
        last = actions[action]
        if not any(counts):
            for actor, data in (
                (SPECTATOR, last),
                (PLAYERS[seat], last.rsplit(":", 1)[0] + ":unknown"),
                (PLAYERS[seat], last.rsplit(":", 1)[0] + ":text:ответ"),
                (PLAYERS[seat], last.rsplit(":", 1)[0] + ":~ok"),
                (PLAYERS[seat], last.rsplit(":", 1)[0] + ":?unknown"),
            ):
                with pytest.raises(Invalid):
                    await tap(sql, actor, data)
            if "turn" in state:
                with pytest.raises(Invalid):
                    await tap(sql, PLAYERS[1 - seat], last)
            assert await db.game_by_id(sql, match["id"]) == match
        await tap(sql, PLAYERS[seat], last)
        counts[seat] += 1
        after = await db.game_by_id(sql, match["id"])
        assert after["state"] != state and after["users"] == match["users"]
        if "result" not in after["state"]:
            assert not await sql.fetchval("SELECT EXISTS (SELECT 1 FROM scores)")
        match = after
    else:
        pytest.fail(f"{key} did not finish in 350 actions")
    assert all(counts) and "_retired" not in state
    assert set(buttons(match)) == {"!again", "!score", "!rules"}
    result = state["result"]
    assert result in range(5)
    for seat, user in enumerate(PLAYERS):
        final = personal.screen(match, user.id)
        assert final.image.startswith(b"\xff\xd8") and final.cache_key is None
        assert len(final.text.encode("utf-16-le")) <= 2048
        assert "Ходи в общем чате" not in final.text
        if result in (0, 1):
            assert ("Твоя победа" if result == seat else "Победа соперника") in final.text
    if key in ("radio", "keys", "clues", "wave", "dig", "fifth"):
        assert result == 3
    expected = [
        (u.id, key, 1, int(result in (seat, 3)), int(result == 2)) for seat, u in enumerate(PLAYERS)
    ]
    scores = "SELECT uid,game,played,wins,draws FROM scores ORDER BY uid"
    assert await sql.fetch(scores) == expected
    with pytest.raises(Invalid):
        await tap(sql, PLAYERS[seat], last)
    with pytest.raises(Invalid):
        await tap(sql, PLAYERS[seat], f"g:{match['id']}:{match['version']}:{action}")
    assert await db.game_by_id(sql, match["id"]) == match
    assert await sql.fetch(scores) == expected
    print(f"{key} actions={sum(counts)} seats={counts} steps={state['_step']} result={result}")
