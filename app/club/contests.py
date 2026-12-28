"""One Telegram card, many scored matches. No I/O, all progress lives in the card.

The ordinary game always has exactly two seats. The roster is immutable and
retains animal assignments across seat swaps. Bracket entries and scores refer
to roster positions, never to names or the current left/right seat. A finished
match stays intact for scoring and review until a participant taps Next.
"""

import random
import time
from html import escape

from app.catalog import GAMES
from app.delivery.emoji_delivery import user_html
from app.graphics import contest_art
from app.locales import msg, title
from app.model import Invalid
from app.play import players, ui

# Short, self-contained games with a clear winner or draw. No word lists.
GAMES_POOL = ("ttt", "rps", "bullets", "misere", "auction", "elements", "tug", "nim")
IDLE_SECONDS = 600
CONFIRM_SECONDS = 15


def _draw(c, last=None):
    if not c["bag"]:
        # Draw without replacement, including across a run of tiebreaks.
        c["bag"] = random.sample(GAMES_POOL, len(GAMES_POOL))
        if c["bag"][-1] == last:
            c["bag"][0], c["bag"][-1] = c["bag"][-1], c["bag"][0]
    return c["bag"].pop()


def _tree(count):
    """Random seeding. Only the first round can have byes, at most one per pair."""
    size = 1 << (count - 1).bit_length()
    order = random.sample(range(count), count)
    pairs = [[order.pop(), None] for _ in range(size // 2)]
    for i, slot in enumerate(order):
        pairs[i][1] = slot
    random.shuffle(pairs)
    tree = [[entry for pair in pairs for entry in pair]]
    while size > 1:
        size //= 2
        tree.append([None] * size)
    for i, (seed, other) in enumerate(pairs):
        if other is None:
            tree[1][i] = seed
    return tree


def _next_pair(tree):
    # Completing the earlier round first ensures both entrants are known.
    for level, winners in enumerate(tree[1:]):
        if None in winners:
            i = winners.index(None)
            return tree[level][2 * i : 2 * i + 2]
    return None


def _new_match(m, c, seats, key):
    from app.play.service import new_round

    entrants = [c["roster"][i] for i in seats]
    # A draw in a bracket replays the same fixture. It never advances the match counter.
    c["number"] = sum(c["score"]) + 1 if c["kind"] == "party" else c["number"] + 1
    c["seats"] = seats
    c["closed"] = False
    c.pop("forfeit", None)
    users = [p["uid"] for p in entrants]
    state = new_round(GAMES[key], c["roster"][0]["uid"])
    state["_animals"] = [p["animal"] for p in entrants]
    state["_contest"] = c
    m.update(game=key, users=users, names=[p["name"] for p in entrants], replay=None, state=state)


def start(m, kind, roster):
    """Initialize a series or single-elimination bracket on an existing card."""
    if kind not in ("series", "party") or not 2 <= len(roster) <= (2 if kind == "series" else 8):
        raise Invalid(msg("club.a_series_needs_two_players"))
    if (
        len({p["uid"] for p in roster}) != len(roster)
        or len({p["animal"] for p in roster}) != len(roster)
        or not all(p["uid"] > 0 and p["animal"] in players.ALL_ANIMALS for p in roster)
    ):
        raise Invalid(msg("club.check_the_lineup"))
    c = {
        "kind": kind,
        "roster": [{k: p[k] for k in ("uid", "name", "animal")} for p in roster],
        "winner": None,
        "bag": [],
        "number": 0,
        "score": [0] * len(roster),
    }
    if kind == "party":
        c["tree"] = _tree(len(roster))
        seats = _next_pair(c["tree"])
    else:
        seats = [0, 1]
    _new_match(m, c, seats, _draw(c))


def finish(m):
    """Close exactly one game. Never swap the scored users or destroy a final board here."""
    state = m["state"]
    c = state.get("_contest")
    if not c or c["closed"] or "result" not in state:
        return
    result = state["result"]
    if result not in (0, 1, 2):
        raise ValueError("A contest needs a duel, not a team game")
    c["closed"] = True
    c.pop("timeout", None)
    if result != 2:
        won = c["seats"][result]
        c["score"][won] += 1
        if c["kind"] == "series":
            if c["score"][won] == 3:
                c["winner"] = c["roster"][won]["uid"]
        else:
            winners = next(level for level in c["tree"][1:] if None in level)
            winners[winners.index(None)] = won
            if c["tree"][-1][0] is not None:
                c["winner"] = c["roster"][won]["uid"]
    if c["winner"] is None:
        c["next"] = _draw(c, m["game"])


def _next_seats(m):
    state = m["state"]
    c = state["_contest"]
    if c["kind"] == "series" or state["result"] == 2:
        return c["seats"][::-1]
    return _next_pair(c["tree"])


def advance(m, uid):
    """The transport also checks original chat, card ID and exact revision."""
    c = m["state"].get("_contest")
    if not c or uid not in {p["uid"] for p in c["roster"]}:
        raise Invalid(msg("club.only_participants_can_continue"))
    if c["winner"] is not None:
        raise Invalid(msg("club.the_winner_is_already_known"))
    if not c["closed"] or "result" not in m["state"]:
        raise Invalid(msg("club.finish_the_current_game_first"))
    _new_match(m, c, _next_seats(m), c.pop("next"))


def timeout(m, uid):
    """After ten idle minutes the host can confirm a forfeit against the player due to act.

    Persist only the JSON state on first tap, keeping the timestamp and version.
    On confirmation, use the regular scored finish path.
    """
    state = m["state"]
    c = state.get("_contest")
    if not c or c["kind"] != "party" or uid != c["roster"][0]["uid"]:
        raise Invalid(msg("club.only_the_tournament_host_can"))
    if "result" in state:
        raise Invalid(msg("club.game_over"))
    now = time.time()
    if now - m["updated"].timestamp() < IDLE_SECONDS:
        raise Invalid(msg("club.a_timeout_requires_10_minutes"))
    seat = state.get("turn")
    if seat is None:
        pending = state["pending"]
        if pending.count(None) != 1:
            raise Invalid(msg("club.one_player_must_make_a"))
        seat = pending.index(None)
    version, stamp = c.get("timeout", [-1, 0])
    name = players.Players.of(m).label(seat)
    if version != m["version"] or not 0 <= now - stamp <= CONFIRM_SECONDS:
        c["timeout"] = [m["version"], now]
        return msg("club.will_forfeit_this_match_and", name=name)
    state.pop("_confirm", None)
    state["_retired"] = seat
    state["result"] = 1 - seat
    c["forfeit"] = True
    return None


def _label(c, seat):
    return contest_art.icon(c, seat) + " " + user_html(c["roster"][seat]["name"])


def event_heading(c):
    if c["kind"] == "series":
        return msg("club.first_to_three")
    matches = len(c["roster"]) - 1
    index = c["number"]
    stage = next(
        len(level)
        for level in c["tree"][:-1]
        if all(entrant in level for entrant in c["seats"])
        and level.index(c["seats"][0]) // 2 == level.index(c["seats"][1]) // 2
    )
    return msg("club.tournament_2") + "   ·   " + contest_art.stage(stage) + f"   {index}/{matches}"


def _observer(c, idx, upcoming):
    if c["winner"] is not None:
        return ""
    if idx in upcoming:
        return msg("club.your_match_is_next_tap")
    eliminated = any(
        idx in entrants and winners[entrants.index(idx) // 2] not in (idx, None)
        for entrants, winners in zip(c["tree"], c["tree"][1:])
    )
    if eliminated:
        return msg("club.youre_out_follow_the_bracket")
    return msg("club.wait_for_your_match_this")


def series_line(c):
    # The first move alternates. The scoreboard always follows registration order.
    left, right = c["score"]
    return f"{contest_art.icon(c, 0)} {left} : {right} {contest_art.icon(c, 1)}"


def _outcome(m, c, champion, next_seats):
    if champion is not None:
        prize = msg("club.series_winner") if c["kind"] == "series" else msg("club.tournament_winner")
        return f"🏆 <b>{prize}  ·  {_label(c, champion)}</b>"
    if m["state"]["result"] == 2:
        if c["kind"] == "series":
            return msg("club.a_draw_scores_no_points")
        return msg("club.a_draw_the_same_pair")
    if c["kind"] == "party":
        return msg("club.next_pair") + "\n" + "   /   ".join(_label(c, i) for i in next_seats)
    return ""


def decorate(m, page, viewer=None, *, controls_only=False, compact=False):
    """Wrap the active board or replace it with the result and the next fixture.

    In a room only the current pair gets the underlying game controls. Waiting
    and eliminated players see the public tree, never a personal hint or card.
    """
    state = m["state"]
    c = state.get("_contest")
    if not c:
        return page
    entrants = [p["uid"] for p in c["roster"]]
    if viewer is not None and viewer not in entrants:
        raise Invalid(msg("club.this_room_is_private"))
    party = c["kind"] == "party"
    watching = viewer is not None and viewer not in m["users"]
    champion = entrants.index(c["winner"]) if c["winner"] is not None else None
    upcoming = _next_seats(m) if c["closed"] and champion is None else []
    heading = event_heading(c)
    body = [f"🏆 <b>{heading}</b>" + ("" if party else "    " + series_line(c))]
    if viewer is not None:
        idx = entrants.index(viewer)
        identity = msg("club.you") + "  " + _label(c, idx)
        body.append(identity)
    prefix = f"g:{m['id']}:{m['version']}:"
    if watching:
        rows = []
        note = _observer(c, idx, upcoming)
        if note:
            body[-1] += "\n" + note
        if c["closed"]:
            result = state["result"]
            if result != 2:
                body.append(msg("club.game_winner") + "  " + _label(c, c["seats"][result]))
        else:
            body.append(msg("club.now_playing") + "\n" + "   /   ".join(_label(c, i) for i in c["seats"]))
            body.append(GAMES[m["game"]].icon + " " + escape(title(GAMES[m["game"]])))
    else:
        rows = list(page.keyboard.inline_keyboard)
        body.append(page.text)
    if c["closed"]:
        if c.get("forfeit"):
            body.append(msg("club.won_on_time"))
        outcome = _outcome(m, c, champion, upcoming)
        if outcome:
            body.append(outcome)
        if champion is None:
            game = GAMES[c["next"]]
            label = msg("club.next") + "  ·  " + title(game)
            rows.insert(0, [ui.btn(label, prefix + "!advance", "success")])
        grid = GAMES[m["game"]].view(state).grid if m["game"] in ("ttt", "misere") else None
        if controls_only:
            image = b""
        elif party:
            focus = [champion] if champion is not None else upcoming
            image = contest_art.bracket(c, focus, viewer, grid)
        else:
            image = contest_art.series(c, viewer, grid)
    else:
        if party and viewer in (None, entrants[0]):
            rows.append(
                [
                    ui.btn(
                        msg("club.timeout_host"),
                        prefix + "!timeout",
                    )
                ]
            )
        image = (
            b""
            if controls_only
            else (
                contest_art.bracket(c, c["seats"], viewer)
                if watching
                else contest_art.live(page.image, c, heading, compact=compact)
            )
        )
    return ui.Screen(image, "\n\n".join(body), ui.markup(rows))
