"""Private, read-only reminders for one participant. Never send these to a shared board."""

from collections import Counter

from app.locales.resources import compose, source
from app.model import Game, Invalid, State

from .common import SEAT, check
from .extra import _PRIZES, balloon_value
from .puzzles import _MAX_GUESSES, _nim_example
from .table import _min_face, _value
from .words import _length


def _cipher(game, s, p):
    notes = game.secret(s, p, "?notes").replace("   →   ", " → ")
    total = len(s["guesses"][p])
    observations = s.get("observations", [[], []])[p]
    if observations and observations[-1][1] == 3:
        return compose("duels_personal.cipher_line").format(notes=notes)
    target = compose("duels_personal.cipher_line_2").format(value1=SEAT[1 - p])
    if total == 0:
        notes = notes.splitlines()[0]
        target += compose("duels_personal.cipher")
    if s["turn"] == p:
        step = (
            compose("duels_personal.cipher_2"),
            compose("duels_personal.cipher_3"),
            compose("duels_personal.cipher_4"),
        )[len(s["draft"])]
        if p == 1 and s["guesses"][0] and s["guesses"][0][-1] == s["codes"][p]:
            target = compose("duels_personal.cipher_5")
        target += compose("duels_personal.cipher_line_3").format(step=step)
    elif total == _MAX_GUESSES:
        target = source("duels.cipher.youve_used_all_7_tries")
    return f"{notes}\n{target}"


def _cards(game, s, p):
    hand = game.secret(s, p, "?hand")
    value = _value(s["hands"][p])
    if s["stood"][p]:
        note = source("duels.twenty.your_total_is_locked_in")
    elif value == 21:
        note = (
            source("duels.twenty.maximum_tap_stand")
            if s["turn"] == p
            else source("duels.twenty.maximum_no_more_cards_needed")
        )
    else:
        note = compose("duels_personal.cards_line").format(value1=21 - value, value2=s["scores"][p])
    return f"{hand}\n{note}"


def _dice(game, s, p):
    hand = game.secret(s, p, "?dice")
    counts = Counter(s["dice"][p])
    if s["turn"] == p and s["count"] is not None:
        start = _min_face(s)
        options = (
            compose("duels_personal.dice")
            if start == 6
            else compose("duels_personal.dice_line").format(start=start)
        )
        return compose("duels_personal.dice_line_2").format(hand=hand, value2=s["count"], options=options)
    if s["offer"]:
        amount, face = s["offer"]
        need = amount - counts[face]
        fact = compose("duels_personal.dice_line_3").format(amount=amount, face=face, value3=counts[face])
        if need <= 0:
            proof = source("duels.bluff.your_dice_alone_are_enough")
        elif need > 5:
            proof = source("duels.bluff.even_all_five_of_theirs")
        else:
            proof = compose("duels_personal.dice_line_4").format(need=need)
        if s["turn"] == p and [amount, face] == [10, 6]:
            proof += compose("duels_personal.dice_2")
        return f"{hand}\n{fact} {proof}"
    face, n = counts.most_common(1)[0]
    if n == 1:
        return hand + compose("duels_personal.dice_3")
    example = (
        compose("duels_personal.dice_line_5").format(n=n, face=face)
        if n < 5
        else compose("duels_personal.dice_line_6").format(face=face)
    )
    if s["turn"] == p:
        return compose("duels_personal.dice_line_7").format(hand=hand, example=example, n=n, face=face)
    return compose("duels_personal.dice_line_8").format(hand=hand, example=example)


def _keys(game, s, p):
    clue = game.secret(s, p, "?key")
    used = len(s["attempts"])
    if used >= 2:
        clue += compose("duels_personal.keys_line").format(value1=s["hints"][2])
    return compose("duels_personal.keys_line_2").format(clue=clue, value2=len(s["word"]), value3=4 - used)


def _wave(game, s, p):
    answer = s["pending"][p]
    if answer is not None:
        return compose("duels_personal.wave_line").format(answer=answer)
    left, right = s["pair"]
    if not s["used"]:
        return compose("duels_personal.wave_line_2").format(left=left, right=right)
    history = game.secret(s, p, "?past")
    return compose("duels_personal.wave_line_3").format(left=left, right=right, history=history)


def _clues(game, s, p):
    revealed = s["revealed"]
    card = s["cards"][len(s["cleared"])]
    clues = "\n".join(f"• {h}" for h in card[1 : revealed + 1])
    tip = (
        source("duels.clues.check_the_length_a_wrong")
        if p == s["turn"]
        else source("duels.clues.suggest_your_idea_to_your")
    )
    return compose("duels_personal.clues_line").format(
        value1=_length(card[0]), value2=4 - revealed, clues=clues, tip=tip
    )


def _letters(game, s, p):
    remaining = game.view(s).grid[0].count("")
    chances = s["guesses"][p]
    info = compose("duels_personal.letters_line").format(
        value1=s["topic"], value2=s["scores"][p], remaining=remaining
    )
    if not chances:
        return info + compose("duels_personal.letters")
    if s.get("_typing") and p == s["turn"]:
        return compose("duels_personal.letters_line_2").format(info=info, value2=_length(s["word"]))
    return compose("duels_personal.letters_line_3").format(
        info=info, chances=chances, value3=remaining + 1
    )


def _gestures(game, s, p):
    options = {
        int(action): label for row in game.view(s).rows for label, action in row if action.isdigit()
    }
    mine = s["pending"][p]
    score = compose("duels_personal.gestures_line").format(value1=s["scores"][p])
    if mine is not None:
        return compose("duels_personal.gestures_line_2").format(value1=options[mine], score=score)
    history = s["history"]
    if history:
        previous = "  ".join(options[moves[1 - p]].split()[0] for moves in history[-3:])
        score += compose("duels_personal.gestures_line_3").format(previous=previous)
    if game.key == "elements":
        return f"{score}\n{game.secret(s, p, '?beats')}"
    if history:
        return compose("duels_personal.gestures_line_4").format(
            score=score, value2=options[history[-1][p]]
        )
    return compose("duels_personal.gestures_line_5").format(score=score)


def _bullets(game, s, p):
    ammo = s["ammo"][p]
    action = s["pending"][p]
    labels = {
        "load": source("duels.bullets.load"),
        "shoot": source("duels.bullets.fire"),
        "guard": source("duels.bullets.shield"),
    }
    if action is not None:
        left = ammo + {"load": 1, "shoot": -1, "guard": 0}[action]
        return compose("duels_personal.bullets_line").format(value1=labels[action], left=left)
    options = []
    if ammo < 3:
        options.append(labels["load"])
    if ammo:
        options.append(labels["shoot"])
    if not s["shields"][p]:
        options.append(labels["guard"])
    enemy = s["ammo"][1 - p]
    if not enemy:
        tip = source("duels.bullets.your_rival_has_no_ammo")
    elif s["shields"][p]:
        tip = source("duels.bullets.you_shielded_last_round_you")
    else:
        tip = source("duels.bullets.expecting_a_shot_shield_will")
    return compose("duels_personal.bullets_line_2").format(
        ammo=ammo, enemy=enemy, value3="  ·  ".join(options), tip=tip
    )


def _auction(game, s, p):
    cash = s["cash"][p]
    index = s["rounds"]
    bid = s["pending"][p]
    info = compose("duels_personal.auction_line").format(cash=cash, value2=s["scores"][p])
    if bid is not None:
        if bid == 0:
            return compose("duels_personal.auction_line_2").format(info=info)
        return compose("duels_personal.auction_line_3").format(info=info, bid=bid, value3=cash - bid)
    if not cash:
        return info + compose("duels_personal.auction")
    remaining = len(s["lots"]) - index - 1
    after = (
        compose("duels_personal.auction_line_4").format(remaining=remaining)
        if remaining
        else source("duels.auction.last_lot_spare_coins_break")
    )
    return compose("duels_personal.auction_line_5").format(
        info=info, value2=s["lots"][index], value3=s["values"][index], after=after
    )


def _tug(game, s, p):
    energy = s["energy"][p]
    distance = 3 + s["position"] * (1 if p == 0 else -1)
    power = s["pending"][p]
    side = (compose("duels_personal.tug"), compose("duels_personal.tug_2"))[p]
    info = compose("duels_personal.tug_line").format(side=side, distance=distance)
    if power is not None:
        return compose("duels_personal.tug_line_2").format(info=info, power=power, value3=energy - power)
    if not energy:
        return compose("duels_personal.tug_line_3").format(info=info)
    return compose("duels_personal.tug_line_4").format(info=info, energy=energy, value3=min(5, energy))


def _pairs(game, s, p):
    total = s["scores"][p]
    info = compose("duels_personal.pairs_line").format(total=total, value2=8 - sum(s["scores"]))
    if s["open"]:
        positions = "  ·  ".join(f"№ {i + 1}" for i in s["open"])
        task = source("duels.pairs.remember_the_picture_and_number")
        if p == s["turn"]:
            task = (
                source("duels.pairs.find_its_match")
                if len(s["open"]) == 1
                else source("duels.pairs.you_can_reopen_either_card")
            )
        return f"{info}\n{positions}\n{task}"
    if p == s["turn"]:
        return compose("duels_personal.pairs_line_2").format(info=info)
    return compose("duels_personal.pairs_line_3").format(info=info)


def _nim(game, s, p):
    remaining = sum(s["piles"])
    if remaining == 1:
        return (
            source("duels.nim.only_one_match_left_you")
            if s["turn"] == p
            else source("duels.nim.you_left_the_last_match")
        )
    piles = "  ·  ".join(f"{letter} {n}" for letter, n in zip("АБВ", s["piles"], strict=True) if n)
    if "nim_limit" not in s:
        task = source("duels.nim.in_this_game_you_may")
    elif s["turn"] == p:
        task = _nim_example(s)
    else:
        task = source("duels.nim.your_rival_may_take_up")
    return compose("duels_personal.nim_line").format(piles=piles, task=task)


def _unique(game, s, p):
    info = game.secret(s, p, "?mine")
    mine = s["picks"][p]
    if len(mine) == 3:
        action = (
            source("duels.unique.check_your_numbers_and_lock")
            if p == s["turn"]
            else source("duels.unique.your_three_picks_are_locked")
        )
        return f"{info}\n{action}"
    available = [str(i) for i in range(1, 10) if i not in mine and i not in s["blocked"][p]]
    info += compose("duels_personal.unique_line").format(
        value1=" ".join(available), value2=_PRIZES[s["rounds"]]
    )
    if not mine:
        info += (
            compose("duels_personal.unique") if s["rounds"] < 4 else compose("duels_personal.unique_2")
        )
    return info


def _balloon(game, s, p):
    count = len(s["history"][p])
    score = compose("duels_personal.balloon_line").format(value1=s["scores"][p], count=count)
    if count == 3:
        return score + compose("duels_personal.balloon")
    shield = (
        source("duels.balloon.valve_ready_2") if s["saved"][p] else source("duels.balloon.valve_used_2")
    )
    if s["turn"] != p:
        return f"{score}\n{shield}"
    size = s["size"]
    if size == 8:
        return compose("duels_personal.balloon_line_2").format(score=score)
    action = (
        compose("duels_personal.balloon_line_3").format(
            value1=balloon_value(size), value2=balloon_value(size + 1)
        )
        if size
        else source("duels.balloon.the_first_two_pumps_are")
    )
    return f"{score}\n{shield} {action}"


_HINTS = {
    "cipher": _cipher,
    "twenty": _cards,
    "bluff": _dice,
    "keys": _keys,
    "wave": _wave,
    "clues": _clues,
    "letters": _letters,
    "rps": _gestures,
    "elements": _gestures,
    "bullets": _bullets,
    "auction": _auction,
    "tug": _tug,
    "pairs": _pairs,
    "nim": _nim,
    "unique": _unique,
    "balloon": _balloon,
}
KEYS: frozenset[str] = frozenset(_HINTS)


def hint(game: Game, state: State, seat: int) -> str:
    """Build only the private body for an active seat. The parent renders names and status."""
    check(state, seat, on_turn=False)
    if game.key not in KEYS:
        raise Invalid(source("duels.all.no_private_hint_for_this"))
    return _HINTS[game.key](game, state, seat)
