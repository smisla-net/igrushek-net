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
from app.locales import title, tr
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
        raise Invalid(
            tr(
                "Для серии нужны двое, для турнира от 2 до 8 игроков.",
                "A series needs two players. A tournament needs 2 to 8.",
                "系列赛需要 2 人，淘汰赛需要 2 至 8 人。",
            )
        )
    if (
        len({p["uid"] for p in roster}) != len(roster)
        or len({p["animal"] for p in roster}) != len(roster)
        or not all(p["uid"] > 0 and p["animal"] in players.ALL_ANIMALS for p in roster)
    ):
        raise Invalid(tr("Проверь состав игроков.", "Check the lineup.", "请检查参赛名单。"))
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
        raise Invalid(
            tr(
                "Продолжить могут только участники.",
                "Only participants can continue.",
                "仅参赛者可继续。",
            )
        )
    if c["winner"] is not None:
        raise Invalid(tr("Победитель уже определён.", "The winner is already known.", "冠军已产生。"))
    if not c["closed"] or "result" not in m["state"]:
        raise Invalid(tr("Сначала доиграйте партию.", "Finish the current game first.", "请先完成本局。"))
    _new_match(m, c, _next_seats(m), c.pop("next"))


def timeout(m, uid):
    """After ten idle minutes the host can confirm a forfeit against the player due to act.

    Persist only the JSON state on first tap, keeping the timestamp and version.
    On confirmation, use the regular scored finish path.
    """
    state = m["state"]
    c = state.get("_contest")
    if not c or c["kind"] != "party" or uid != c["roster"][0]["uid"]:
        raise Invalid(
            tr(
                "Только ведущий может засчитать поражение по тайм-ауту.",
                "Only the tournament host can call a timeout.",
                "只有主办人可判超时。",
            )
        )
    if "result" in state:
        raise Invalid(tr("Партия завершена.", "Game over.", "本局已结束。"))
    now = time.time()
    if now - m["updated"].timestamp() < IDLE_SECONDS:
        raise Invalid(
            tr(
                "Поражение по тайм-ауту можно засчитать через 10 минут без хода.",
                "A timeout requires 10 minutes without a move.",
                "连续 10 分钟没有行动后才可判超时。",
            )
        )
    seat = state.get("turn")
    if seat is None:
        pending = state["pending"]
        if pending.count(None) != 1:
            raise Invalid(
                tr(
                    "Сначала один из игроков должен сделать выбор.",
                    "One player must make a choice first.",
                    "请先让一名玩家做出选择。",
                )
            )
        seat = pending.index(None)
    version, stamp = c.get("timeout", [-1, 0])
    name = players.Players.of(m).label(seat)
    if version != m["version"] or not 0 <= now - stamp <= CONFIRM_SECONDS:
        c["timeout"] = [m["version"], now]
        return tr(
            f"⏱ {name} проиграет партию и вылетит из турнира. Для подтверждения нажми ещё раз за 15 секунд.",
            f"⏱ {name} will forfeit this match and leave the tournament. Tap again within 15 seconds to confirm.",
            f"⏱ {name} 将因超时被淘汰。请在 15 秒内再次点击确认。",
        )
    state.pop("_confirm", None)
    state["_retired"] = seat
    state["result"] = 1 - seat
    c["forfeit"] = True
    return None


def _label(c, seat):
    return contest_art.icon(c, seat) + " " + user_html(c["roster"][seat]["name"])


def event_heading(c):
    if c["kind"] == "series":
        return tr("Серия до 3 побед", "First to three", "先赢三局")
    matches = len(c["roster"]) - 1
    index = c["number"]
    stage = next(
        len(level)
        for level in c["tree"][:-1]
        if all(entrant in level for entrant in c["seats"])
        and level.index(c["seats"][0]) // 2 == level.index(c["seats"][1]) // 2
    )
    return (
        tr("Турнир", "Tournament", "锦标赛")
        + "   ·   "
        + contest_art.stage(stage)
        + f"   {index}/{matches}"
    )


def _observer(c, idx, upcoming):
    if c["winner"] is not None:
        return ""
    if idx in upcoming:
        return tr(
            "Твоя пара следующая. Нажми «Дальше».",
            "Your match is next. Tap Next.",
            "下一组轮到你了。点击「下一局」。",
        )
    eliminated = any(
        idx in entrants and winners[entrants.index(idx) // 2] not in (idx, None)
        for entrants, winners in zip(c["tree"], c["tree"][1:])
    )
    if eliminated:
        return tr(
            "Ты выбыл. Следи за турниром здесь.",
            "You're out. Follow the bracket here.",
            "你已出局，可在这里查看赛况。",
        )
    return tr(
        "Дождись своей пары. Карточка обновится сама.",
        "Wait for your match. This card updates automatically.",
        "等待你的比赛，卡片会自动刷新。",
    )


def series_line(c):
    # The first move alternates. The scoreboard always follows registration order.
    left, right = c["score"]
    return f"{contest_art.icon(c, 0)} {left} : {right} {contest_art.icon(c, 1)}"


def _outcome(m, c, champion, next_seats):
    if champion is not None:
        prize = (
            tr("Победа в серии", "Series winner", "系列赛冠军")
            if c["kind"] == "series"
            else tr("Победа в турнире", "Tournament winner", "锦标赛冠军")
        )
        return f"🏆 <b>{prize}  ·  {_label(c, champion)}</b>"
    if m["state"]["result"] == 2:
        if c["kind"] == "series":
            return tr("Ничья не даёт очков.", "A draw scores no points.", "平局不计分。")
        return tr(
            "Ничья. Эта пара сыграет в другую игру.",
            "A draw. The same pair plays a different game.",
            "平局。原来的两人换个游戏重赛。",
        )
    if c["kind"] == "party":
        return (
            tr("Следующая пара", "Next pair", "下一组")
            + "\n"
            + "   /   ".join(_label(c, i) for i in next_seats)
        )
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
        raise Invalid(tr("Это закрытая комната.", "This room is private.", "这是私人房间。"))
    party = c["kind"] == "party"
    watching = viewer is not None and viewer not in m["users"]
    champion = entrants.index(c["winner"]) if c["winner"] is not None else None
    upcoming = _next_seats(m) if c["closed"] and champion is None else []
    heading = event_heading(c)
    body = [f"🏆 <b>{heading}</b>" + ("" if party else "    " + series_line(c))]
    if viewer is not None:
        idx = entrants.index(viewer)
        identity = tr("Ты", "You", "你") + "  " + _label(c, idx)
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
                body.append(
                    tr("В этой партии победил", "Game winner", "本局获胜者")
                    + "  "
                    + _label(c, c["seats"][result])
                )
        else:
            body.append(
                tr("Сейчас играют", "Now playing", "正在比赛")
                + "\n"
                + "   /   ".join(_label(c, i) for i in c["seats"])
            )
            body.append(GAMES[m["game"]].icon + " " + escape(title(GAMES[m["game"]])))
    else:
        rows = list(page.keyboard.inline_keyboard)
        body.append(page.text)
    if c["closed"]:
        if c.get("forfeit"):
            body.append(tr("⏱ Победа по тайм-ауту.", "⏱ Won on time.", "⏱ 对手超时。"))
        outcome = _outcome(m, c, champion, upcoming)
        if outcome:
            body.append(outcome)
        if champion is None:
            game = GAMES[c["next"]]
            label = tr("Дальше", "Next", "下一局") + "  ·  " + title(game)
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
                        tr("⏱ Тайм-аут · ведущий", "⏱ Timeout · host", "⏱ 超时判负 · 房主"),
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
