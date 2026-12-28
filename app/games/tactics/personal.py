"""Private instructions for one authenticated seat. Never render on the shared board."""

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from . import capture, courier, dig, ferry, fleet, mines, radio, stars, trail
from .field import address, grid, require_seat


def _fleet(_game, s, seat):
    hits = set(s["shots"][1 - seat])
    ships = s["ships"][seat]
    afloat = sum(not hits.issuperset(ship) for ship in ships)
    lines = [
        " ".join(address(i, fleet.SIZE) + ("×" if i in hits else "") for i in ship) for ship in ships
    ]
    task = (
        source("tactics.fleet.the_board_shows_your_shots")
        if s["turn"] == seat
        else source("tactics.fleet.the_board_shows_your_rivals")
    )
    legend = compose("tactics_personal.fleet") if any("×" in ship for ship in lines) else ""
    last = fleet.last_shot(s)
    report = compose("tactics_personal.fleet_line").format(last=last) if last else ""
    return compose("tactics_personal.fleet_line_2").format(
        report=report,
        afloat=afloat,
        value3=len(ships),
        legend=legend,
        value5=" / ".join(lines),
        task=task,
    )


def radar_view(s: State, seat: int) -> View:
    """A single operator's chart. The two layers must never be combined."""
    require_seat(seat)
    if seat == 0:
        cells = ["💣" if pos in s["mines"] else "" for pos in range(radio.SIZE**2)]
    else:
        cells = [radio.direction(pos, dest) for pos, dest in enumerate(s["drift"])]
    cells[radio.PORT] = "⚓"
    cells[s["pos"]] = "🚤"
    course = s["course"]
    if course is not None:
        cells[course] = "🟨" + cells[course]
    lines = [radio.course_report(s, seat)] if course is not None else []
    lines.append(compose("tactics_personal.radar_view_line").format(value1=address(s["pos"], radio.SIZE)))
    if seat == 1:
        # The boat covers the current on its own tile. A later move can revisit it.
        dest = address(s["drift"][s["pos"]], radio.SIZE)
        lines.append(compose("tactics_personal.radar_view_line_2").format(dest=dest))
    lines.append(
        compose("tactics_personal.radar_view_line_3").format(value1=s["fuel"], value2=s["power"])
    )
    return View("", grid=grid(cells, radio.SIZE), lines=lines, coords="ru")


def _radio(game, s, seat):
    course = s["course"]
    if seat == 0:
        chart = compose("tactics_personal.radio") + " ".join(
            address(i, radio.SIZE) for i in sorted(s["mines"])
        )
        if course is None:
            task = source("tactics.radio.pick_an_arrow_toward_1")
        elif course == radio.PORT:
            task = source("tactics.radio.ask_to_dock_there_is")
        elif course in s["mines"]:
            task = source("tactics.radio.an_anchor_wont_stop_a")
        else:
            task = source("tactics.radio.check_the_second_square_on")
    else:
        chart = (
            compose("tactics_personal.radio_2") + "\n".join(radio.landings(s)) if course is None else ""
        )
        if course is None:
            task = source("tactics.radio.tell_where_the_boat_will")
            if not s["power"]:
                task += compose("tactics_personal.radio_3")
        elif course == radio.PORT:
            task = source("tactics.radio.tap_dock_there_is_no")
        elif s["power"]:
            task = source("tactics.radio.check_both_squares_with_first")
        else:
            task = source("tactics.radio.check_both_squares_with_danger")
    return "\n".join(filter(None, (radio.course_report(s, seat), task, chart)))


def _capture(game, s, seat):
    info = compose("tactics_personal.capture_line").format(
        value1=capture.TOKENS[seat], value2=s["board"].count(seat)
    )
    if s["turn"] != seat:
        return compose("tactics_personal.capture_line_2").format(info=info)
    options = [int(action[1:]) for row in game.view(s).rows for _, action in row if action != "-"]
    example = max(options, key=lambda cell: len(capture.flips(s["board"], seat, cell)))
    changed = capture.flips(s["board"], seat, example)
    effect = (
        source("tactics.capture.youll_flip")
        + ", ".join(address(cell, capture.SIZE) for cell in changed)
        + "."
        if changed
        else source("tactics.capture.there_are_no_adjacent_pieces")
    )
    return compose("tactics_personal.capture_line_3").format(
        info=info, value2=address(example, capture.SIZE), value3=1 + len(changed), effect=effect
    )


def _courier(game, s, seat):
    route = game.secret(s, seat, "?route")
    task = (
        source("tactics.courier.pick_an_arrow_for_1_2")
        if s["pending"][seat] is None
        else source("tactics.courier.land_together_and_you_swap")
    )
    return compose("tactics_personal.courier_line").format(
        value1=courier.TARGETS[seat], value2=s["scores"][seat], route=route, task=task
    )


def mine_view(s: State, seat: int) -> View:
    """Only the authenticated participant's direct-upload photo may show their guesses."""
    require_seat(seat)
    chart = mines.view(s)
    if mines.is_private(s) and "result" not in s:
        mine = s["private_flags"][seat]
        for pos in mine:
            if pos not in s["open"]:
                y, x = divmod(pos, mines.SIZE)
                chart.grid[y][x] = "🚩"
        chart.lines[0] = compose("tactics_personal.mine_view_line").format(
            value1=len(mine), value2=mines.COUNT
        )
    return chart


def _mines(game, s, seat):
    if mines.is_private(s):
        info = mines.secret(s, seat, "?flags")
        if s["turn"] != seat:
            task = source("tactics.mines.tap_numbers_for_hints_while")
        elif s.get("flag_mode"):
            task = source("tactics.mines.pick_a_mine_on_the")
        elif not s["open"]:
            task = source("tactics.mines.open_any_dot_first_move")
        elif s.get("flag_used") or len(s["private_flags"][seat]) >= mines.COUNT:
            task = source("tactics.mines.open_a_dot_now_tap")
        else:
            task = source("tactics.mines.tap_predict_then_a_dot")
        return f"{info}\n{task}"
    count = len(s.get("flags", ()))
    info = compose("tactics_personal.mines_line").format(value1=s["scores"][seat], count=count)
    if s.get("flag_mode"):
        if s["turn"] != seat:
            return info + compose("tactics_personal.mines")
        return info + "\n" + game.view(s).status
    if s["turn"] != seat:
        task = (
            source("tactics.mines.use_the_numbers_to_find")
            if s["open"]
            else source("tactics.mines.your_rival_opens_the_first")
        )
        return compose("tactics_personal.mines_line_2").format(info=info, task=task)
    task = (
        source("tactics.mines.pick_a_safe_dot_tap")
        if s["open"]
        else source("tactics.mines.tap_first_move_safe_opening")
    )
    flag = (
        source("tactics.mines.flag_limit_reached_tap_flag")
        if count >= mines.flag_limit(len(s["open"]))
        else source("tactics.mines.tap_flag_then_a_square")
    )
    return f"{info}\n🔎 {task}\n🚩 {flag}"


def _trail(game, s, seat):
    owner = s["owner"] == seat
    if s["phase"] == "hide":
        if owner:
            return compose("tactics_personal.trail")
        return compose("tactics_personal.trail_2")
    diary = game.secret(s, seat, "?clue")
    if owner:
        if s["phase"] == "hint":
            task = (
                source("tactics.trail.tap_tell_the_truth")
                if s["lied"]
                else source("tactics.trail.choose_tell_the_truth_or_2")
            )
        elif len(s["path"]) == trail.BUDGET:
            task = source("tactics.trail.the_seeker_is_on_the")
        else:
            task = source("tactics.trail.give_a_clue_after_the")
    elif s["phase"] == "walk":
        pos = address(s["path"][-1], trail.SIZE)
        left = trail.BUDGET + 1 - len(s["path"])
        task = compose("tactics_personal.trail_line").format(pos=pos, left=left)
    else:
        task = source("tactics.trail.wait_for_a_clue_closer")
    return f"📒 {diary}\n{task}"


def _dig(game, s, seat):
    if s["pending"][seat] is not None:
        return game.secret(s, seat, "?pick")
    return compose("tactics_personal.dig_line").format(
        value1=len(s["opened"]), value2=s["rounds"] + 1, value3=dig.DAYS, value4=dig.task(s)
    )


def _ferry(game, s, seat):
    if s["pending"][seat] is not None:
        return "🎫 " + game.secret(s, seat, "?ticket")
    places = "   ".join(
        f"{name} {space} × {price}"
        for name, space, price in zip(ferry.NAMES, s["space"], ferry.FARES, strict=True)
    )
    return compose("tactics_personal.ferry_line").format(value1=s["scores"][seat], places=places)


def _stars(_game, s, seat):
    direction = compose("tactics_personal.stars") if seat == 0 else compose("tactics_personal.stars_2")
    task = (
        source("tactics.stars.tap_a_star_or_dot_2")
        if s["turn"] == seat
        else source("tactics.stars.plan_with_your_partner_which")
    )
    return compose("tactics_personal.stars_line").format(
        value1=s["board"].bit_count(),
        value2=stars.N,
        value3=stars.LIMIT - s["moves"],
        direction=direction,
        task=task,
    )


def _fifth(game, s, seat):
    letter = game.secret(s, seat, "?hint")
    if s["pending"][seat] is not None:
        task = source("tactics.fifth.compare_clues_while_your_partner")
    elif s["rounds"] == 3:
        task = source("tactics.fifth.you_both_need_the_right")
    else:
        priority = (
            source("tactics.fifth.you_break_ties")
            if seat == s["rounds"] % 2
            else source("tactics.fifth.your_partner_breaks_ties")
        )
        task = compose("tactics_personal.fifth_line").format(priority=priority)
    return f"🔎 {letter}\n{task}"


def _fake(game, s, seat):
    if s["claim"] is None:
        if s["turn"] != seat:
            return compose("tactics_personal.fake")
        options = game.secret(s, seat, "?cards")
        task = (
            compose("tactics_personal.fake_line").format(value1=s["lies"][seat])
            if s["lies"][seat]
            else source("tactics.fake.tap_fact_no_fakes_left")
        )
        return compose("tactics_personal.fake_line_2").format(task=task, options=options)
    if s["turn"] != seat:
        return compose("tactics_personal.fake_2")
    task = compose("tactics_personal.fake_3")
    if s["boost"][seat]:
        task += compose("tactics_personal.fake_4")
    return task


_HINTS = {
    "fleet": _fleet,
    "radio": _radio,
    "capture": _capture,
    "courier": _courier,
    "mines": _mines,
    "trail": _trail,
    "dig": _dig,
    "ferry": _ferry,
    "stars": _stars,
    "fifth": _fifth,
    "fake": _fake,
}
KEYS: frozenset[str] = frozenset(_HINTS)


def hint(game: Game, state: State, seat: int) -> str:
    """Return plain text for the recipient only. The caller authenticates the seat."""
    require_seat(seat)
    if "result" in state:
        raise Invalid(source("tactics.common.the_game_has_ended"))
    if game.key not in KEYS:
        raise Invalid(source("tactics.common.this_game_has_no_private"))
    return _HINTS[game.key](game, state, seat)
