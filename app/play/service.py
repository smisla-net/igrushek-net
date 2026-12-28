"""Room authorisation, versioned turns and invitations. All writes run inside an event transaction."""

import asyncio
import random
import re
import time
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import blake2s

from aiogram.types import InlineQueryResultArticle, InputTextMessageContent

from app import db
from app import locales as loc
from app.catalog import GAMES, TRAIN, next_games, search, train
from app.games.duels.puzzles import describe_attempt
from app.games.tactics import fleet, mines
from app.locales import EXAMPLES, msg
from app.locales.resources import read
from app.management import admin, audience
from app.model import Invalid
from app.play import drafts, personal, players, rooms, ui

HANDLE = r"[A-Za-z0-9_-]{12}"
GAME_BUTTON = re.compile(rf"g:({HANDLE}):(\d{{1,8}}):(.{{1,25}})")
_SEARCH = read("shared", "search")
_MOVE_PREFIXES = tuple(word + " " for word in _SEARCH["move"])
_MOVE = "|".join(map(re.escape, _SEARCH["move"]))
ANSWER = re.compile(rf"(?:{_MOVE}) ({HANDLE}) ([0-9]{{1,8}})(?:\s+(.*))?", re.IGNORECASE)


def player_name(user):
    cleaned = re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", user.first_name)
    return cleaned.strip()[:19] or msg("ui.player")


def slot(inline_id):
    return blake2s(inline_id.encode(), digest_size=9).hexdigest()[:12]


async def navigate(conn, user, page, source_message=None):
    p = await conn.fetchrow(
        """INSERT INTO profiles(uid,name) VALUES($1,$2) ON CONFLICT(uid)
        DO UPDATE SET name=excluded.name,updated=now(),can_message=true RETURNING *""",
        user.id,
        player_name(user),
    )
    if source_message and source_message != p["screen"]:
        raise Invalid(msg("ui.open_the_latest_screen_with"))
    if page != "quick" and p["page"] == "quick":
        await conn.execute("DELETE FROM matchmaking WHERE uid=$1", user.id)
    if page.startswith(("room.", "entry.")):
        mid = page.split(".")[1]
        m = await db.game_by_id(conn, mid)
        if m and m.get("direct") and user.id in m["members"]:
            page = "room." + mid
        elif not page.startswith("entry.") or not rooms.allowed(m, user.id):
            page = "unavailable"
    if page.startswith("lang."):
        value = page[5:]
        if value not in (*loc.LANGUAGES, "auto"):
            raise Invalid("Unknown language")
        await conn.execute(
            "UPDATE bot_users SET preference=$2 WHERE uid=$1", user.id, None if value == "auto" else value
        )
        page = "settings"
    if page in ("news.on", "news.off"):
        if p["page"] != "settings" or not source_message:
            raise Invalid(msg("play.open_settings_first"))
        await conn.execute("UPDATE profiles SET news=$2 WHERE uid=$1", user.id, page == "news.on")
        page = "settings"
    if page in ("cards.on", "cards.off"):
        await conn.execute("UPDATE profiles SET auto_cards=$2 WHERE uid=$1", user.id, page == "cards.on")
        page = "cards"
    if page.startswith(("hand.", "resume.")):
        mid = page.partition(".")[2]
        room = await db.game_by_id(conn, mid)
        if (
            page.startswith("resume.")
            and room
            and room["users"] == [user.id, 0]
            and not room["inline_id"]
        ):
            page = "play." + mid
        elif not personal.member(room, user.id):
            # Never disclose whether someone else's match exists.
            page = "unavailable"
        else:
            page = "hand." + mid
    if page.startswith("animal."):
        key = page.removeprefix("animal.")
        from app.club import rewards

        if not await rewards.can_equip(conn, user.id, key):
            raise Invalid(msg("ui.pick_an_animal_from_the"))
        await conn.execute(
            "UPDATE profiles SET animal=$2 WHERE uid=$1", user.id, None if key == "random" else key
        )
        page = "collection" if key in players.RARE_ANIMALS else "animal"
    if page == "random":
        page = "game." + random.choice(list(GAMES))
    if page.startswith("fav."):
        key = page.split(".")[1]
        if key not in GAMES:
            raise Invalid(msg("ui.game_unavailable"))
        fav = list(p["fav"])
        if key in fav:
            fav.remove(key)
        else:
            fav.insert(0, key)
        await conn.execute("UPDATE profiles SET fav=$2 WHERE uid=$1", user.id, fav)
        page = "game." + key
    if page.startswith("train."):
        key = page.split(".")[1]
        if key not in TRAIN:
            raise Invalid(msg("ui.invite_a_second_player_for"))
        mid = db.code()
        state = GAMES[key].new() | {"_step": 0, "_animals": await players.assign(conn, [user.id, 0])}
        await conn.execute(
            """INSERT INTO matches(id,game,users,names,state) VALUES($1,$2,$3,$4,$5)""",
            mid,
            key,
            [user.id, 0],
            [player_name(user), msg("ui.bot")],
            state,
        )
        page = "play." + mid
    await conn.execute("UPDATE profiles SET page=$2, card_notice=NULL WHERE uid=$1", user.id, page)
    await db.enqueue(conn, f"p:{user.id}")


async def private_message(conn, m):
    text = (m.text or "").strip()
    cmd = text.split(maxsplit=1)[0].split("@")[0] if text else ""
    page = {
        "/start": "home",
        "/games": "cat.all.0",
        "/club": "club",
        "/daily": "daily",
        "/series": "series",
        "/party": "party",
        "/quick": "quick",
        "/week": "week",
        "/awards": "awards",
        "/rivals": "rivals",
        "/suggestions": "suggestions",
        "/alerts": "alerts",
        "/collection": "collection",
        "/help": "help",
        "/profile": "stats",
        "/settings": "settings",
        "/language": "settings",
        "/admin": "admin.home" if audience.admin(m.from_user.id) else "home",
    }.get(cmd)
    if cmd == "/start" and (link := re.fullmatch(rf"match_({HANDLE})", text.partition(" ")[2].strip())):
        page = "hand." + link[1]
    if cmd in ("/start", "/join"):
        code = text.partition(" ")[2].strip()
        if cmd == "/join" or code.startswith("join_"):
            code = code.removeprefix("join_") if cmd == "/start" else code
            page = "entry." + code if re.fullmatch(HANDLE, code) else "unavailable"
    if not page and not cmd.startswith("/"):
        current = await conn.fetchval("SELECT page FROM profiles WHERE uid=$1", m.from_user.id)
        if current and current.startswith("admin.") and audience.admin(m.from_user.id):
            return await admin.input_text(conn, m.from_user.id, current, text)
        if current and current.startswith("play."):
            match = await db.game_by_id(conn, current[5:], True)
            if match and match["users"] == [m.from_user.id, 0] and match["state"].get("_typing"):
                try:
                    await move(conn, match, m.from_user, match["version"], "text:" + text.strip().lower())
                except Invalid as exc:
                    match["state"]["_input_error"] = str(exc)
                    await db.persist(conn, match)
                return
    if not page and cmd.startswith("/"):
        page = "home"
    if not page:
        keys = search(text)
        page = "game." + keys[0].key if len(keys) == 1 else "find." + text.lower()[:40]
    await navigate(conn, m.from_user, page)


def simultaneous_ok(m, seat, rev):
    pending = m["state"].get("pending")
    return bool(
        rev + 1 == m["version"]
        and isinstance(pending, list)
        and len(pending) == 2
        and pending[seat] is None
        and pending[1 - seat] is not None
    )


def new_round(game, host, practice=False, *, training=False):
    state = game.new() | {"_host": host, "_step": 0, "_started": int(time.time()), "_practice": practice}
    if game.key == "mines" and not (training or practice):
        state["allow_private"] = True
    return state


def match_rules(m):
    if m["game"] == "mines" and mines.is_private(m["state"]):
        return loc.translate("mines", mines.PRIVATE_RULES)
    if m["game"] == "nim" and "nim_limit" not in m["state"]:
        return msg("ui.remove_any_number_of_matches")
    return players.Players.of(m).translate(loc.rules(GAMES[m["game"]]))


def restart_pair(m, game):
    host = m["state"].get("_host", m["users"][0])
    animals = players.animal_keys(m)
    m["game"] = game.key
    m["users"].reverse()
    m["names"].reverse()
    m["replay"] = None
    m["state"] = new_round(game, host)
    m["state"]["_animals"] = animals[::-1]


async def choose_next(conn, m, seat, action):
    state = m["state"]
    choice = state.get("_choice", {})
    if not m["inline_id"] or state.get("_practice") or 0 in m["users"] or m["replay"] is not None:
        raise Invalid(msg("ui.pick_a_new_game_from"))
    if action == "!close" and choice:
        state.pop("_choice")
    elif (page := re.fullmatch(r"!pick\.(\d{1,3})", action)) and "game" not in choice:
        number = int(page[1])
        if not next_games(number):
            raise Invalid(msg("ui.page_not_found"))
        state["_choice"] = {"page": number}
    elif action.startswith("!offer.") and "page" in choice:
        key = action.removeprefix("!offer.")
        if key not in {g.key for g in next_games(choice["page"])}:
            raise Invalid(msg("ui.this_page_changed_pick_again"))
        state["_choice"] = {"game": key, "seat": seat, "token": db.code()}
    elif "token" in choice and action == "!accept." + choice["token"]:
        if seat == choice["seat"]:
            raise Invalid(msg("ui.waiting_for_the_other_player"))
        restart_pair(m, GAMES[choice["game"]])
        await db.persist(conn, m, announce=True)
        return players.Players.of(m).personal(m["state"], 1 - seat), False
    else:
        raise Invalid(msg("ui.this_button_expired_use_the"))

    # Only presentation changes here. The completed match must keep its history
    # version, including across restarts. The row is locked by callback().
    await conn.execute("UPDATE matches SET state=$2 WHERE id=$1", m["id"], state)
    await db.enqueue(conn, "m:" + m["id"])
    return "", False


async def move(conn, m, user, rev, action, *, pending=None):
    if "_lobby" in m["state"] or "_closed" in m["state"]:
        raise rooms.closed()
    if "_contest" in m["state"]:
        if action in ("!advance", "!timeout"):
            return await rooms.compete(conn, m, user.id, rev, action)
        if action == "!again" or action.startswith(("!pick.", "!offer.", "!accept.")):
            raise Invalid(msg("ui.button_expired"))
    if action == "!rules" and len(m["users"]) == 2:
        return match_rules(m), True
    if user.id not in m["users"] or len(m["users"]) != 2:
        raise Invalid(msg("ui.this_game_belongs_to_other"))
    seat = m["users"].index(user.id)
    game = GAMES[m["game"]]
    state = m["state"]
    pair = players.Players.of(m)
    if action == "!who":
        return personal.popup(m, user.id), True
    if action == "!tip" and "result" not in state:
        return personal.tip(m, user.id), True
    if game.key == "mines" and (cell := re.fullmatch(r"!cell(\d{1,2})", action)):
        return loc.translate("mines", mines.explain(state, int(cell[1]), seat)), True
    if action == "!score" and "result" in state:
        score = await conn.fetchrow(
            "SELECT played,wins,draws FROM scores WHERE uid=$1 AND game=$2", user.id, game.key
        )
        if not score:
            return msg("ui.play_a_ranked_game_with"), True
        played, wins, draws = score["played"], score["wins"], score["draws"]
        return (
            msg(
                "ui.your_results_games_wins_draws",
                loc.title(game),
                played,
                wins,
                draws,
                played - wins - draws,
            ),
            True,
        )
    if action in ("!prev", "!next", "!reset"):
        if not state.get("_practice") or rev != m["version"] or not m["inline_id"]:
            raise Invalid(msg("ui.switch_games_during_a_two"))
        choices = search("")
        offset = {"!next": 1, "!prev": -1, "!reset": 0}[action]
        new_game = choices[(choices.index(game) + offset) % len(choices)]
        animals = players.animal_keys(m)
        m["game"] = new_game.key
        m["state"] = new_round(new_game, m["users"][0], True)
        m["state"]["_animals"] = animals
        m["replay"] = None
        await db.persist(conn, m)
        return loc.title(new_game), False
    if action == "!sync":
        await db.notify(conn, m)
        return msg("ui.refreshing_the_board"), False
    if action.startswith("?") and game.secret and "result" not in state:
        hint = pair.translate(loc.translate(game.key, game.secret(state, seat, action)))
        if game.key == "fleet" and action == "?map":
            return ui.PrivateMap(hint, fleet.defense(state, seat), seat, pair), True
        return hint, True
    if (
        action not in ("!give", "!again")
        and "result" not in state
        and (state.get("turn", seat) != seat or state.get("pending", [None, None])[seat] is not None)
    ):
        raise Invalid(pair.personal(state, seat))
    is_replay = action == "!again" and m["replay"] == 1 - seat and rev + 1 == m["version"]
    # Telegram can deliver several digit presses before the first image edit.
    # Accept only presses from this uninterrupted draft, never after undo or a turn change.
    same_entry = (
        game.key == "cipher"
        and action in "123456"
        and len(action) == 1
        and state.get("_entry_version", m["version"]) <= rev < m["version"]
    )
    if rev != m["version"] and not simultaneous_ok(m, seat, rev) and not is_replay and not same_entry:
        raise Invalid(msg("ui.board_updated_tap_again") + pair.personal(state, seat))
    if "result" in state and ("_choice" in state or action.startswith("!pick.")):
        return await choose_next(conn, m, seat, action)
    if (
        action == "!again"
        and "result" in state
        and (m["inline_id"] or m.get("direct"))
        and not state.get("_practice")
    ):
        if m["replay"] == seat:
            raise Invalid(msg("ui.waiting_for_the_other_player"))
        if 0 in m["users"]:
            m["state"] = new_round(game, state.get("_host", m["users"][0]), training=True)
            m["state"]["_animals"] = await players.assign(conn, m["users"])
        elif m["replay"] is None:
            m["replay"] = seat
        else:
            restart_pair(m, game)
        await db.persist(conn, m, announce=m["replay"] is None)
        return "", False
    if "result" in state:
        raise Invalid(msg("ui.game_over_play_again"))
    if action == "!blocked":
        if game.key == "cipher":
            raise Invalid(msg("ui.pick_another_digit_no_duplicate"))
        return msg("ui.unavailable_pick_another_button"), False
    if action.startswith("~"):
        hint, alert = drafts.edit(game, state, seat, action)
        if hint.startswith("text:"):
            action = hint
        elif not hint:
            state.pop("_input_error", None)
            await db.persist(conn, m)
            return "", False
        else:
            if not alert:
                await conn.execute(
                    "UPDATE matches SET state=$2, updated=now() WHERE id=$1", m["id"], state
                )
            return hint, alert
    if action == "!give":
        now = time.time()
        stamp = state.get("_confirm", [])
        if not stamp or stamp[0] != seat or now - stamp[1] > 10:
            state["_confirm"] = [seat, now]
            await conn.execute("UPDATE matches SET state=$2 WHERE id=$1", m["id"], state)
            return msg("ui.resign_tap_again_within_10"), True
        state.pop("_confirm", None)
        state["result"] = 4 if game.cooperative else 1 - seat
        state["_retired"] = seat
        if game.key == "mines" and mines.is_private(state):
            state["private_flags"] = [[], []]
        state.pop("_drafts", None)
    else:
        if not action.startswith("text:") and action not in {
            a for row in game.view(state).rows for _, a in row if a not in ("input", "-")
        }:
            if game.key == "cipher" and len(action) == 1 and action in "123456":
                raise Invalid(msg("ui.digit_already_selected_or_guess"))
            raise Invalid(msg("ui.that_button_is_no_longer"))
        state.pop("_confirm", None)
        if state.get("_typing") and not action.startswith("text:"):
            raise Invalid(msg("ui.close_word_entry_to_choose"))
        if action.startswith("text:"):
            drafts.validate_word(game, state, action[5:])
        marking = game.key == "mines" and (action in ("flag", "private") or state.get("flag_mode"))
        if game.key == "mines" and action == "private" and (0 in m["users"] or not m["inline_id"]):
            raise Invalid(msg("ui.private_flags_require_a_game"))
        try:
            game.play(state, seat, action)
        except Invalid as exc:
            raise Invalid(loc.translate(game.key, str(exc))) from exc
        if marking:
            await db.persist(conn, m)
            if action == "private":
                return msg("ui.private_flags_enabled"), False
            if action == "flag":
                return msg("ui.pick_a_cell_to_mark"), False
            if action == "cancel":
                return msg("ui.you_can_open_cells_now"), False
            if mines.is_private(state):
                return msg("ui.prediction_saved"), False
            placed = int(action[1:]) in state["flags"]
            return (msg("ui.flag_placed") if placed else msg("ui.flag_removed")), False
        if game.key == "cipher":
            if action == "undo" or not state["draft"]:
                state.pop("_entry_version", None)
            else:
                state.setdefault("_entry_version", m["version"])
        drafts.clear(state, seat)
        state.pop("_input_error", None)
        state["_step"] = state.get("_step", 0) + 1
        if 0 in m["users"]:
            await asyncio.to_thread(train, game, state)
    await db.persist(conn, m, "result" in state and not state.get("_practice"), pending=pending)
    if "result" not in state and state.get("pending", [None, None])[seat] is not None:
        return msg("ui.choice_saved_waiting_for_2", pair.label(1 - seat)), False
    if game.key == "cipher" and action != "!give":
        if state["draft"] or action == "undo":
            return f"{pair.icons[seat]}  {' '.join(state['draft'].ljust(3, '□'))}", False
        guess, exact, other = state["observations"][seat][-1]
        return (
            f"{guess}  ·  {msg('play.attempt', explanation=describe_attempt(exact, other), exact=exact, other=other)}",
            False,
        )
    if (m["inline_id"] or m.get("direct")) and action != "!give":
        # Sent directly with answerCallbackQuery after commit. No media fetch
        # needed to know whether a tap succeeded or whose move comes next.
        if "result" in state:
            return ui.result_line(state["result"], list(pair.icons)), False
        if game.key == "twenty" and action == "hit" and len(state["hands"][seat]) > 2:
            # The total is private. After a redeal each hand has only two
            # cards, so never report the next hand as the result of this tap.
            hand = loc.translate(game.key, game.secret(state, seat, "?hand")).splitlines()[0]
            if state["turn"] == seat:
                return hand + " · " + msg("ui.keep_going", pair.icons[seat]), False
            return hand + " · " + msg("ui.move_saved_next_up", pair.label(state["turn"])), False
        if "turn" in state:
            if state["turn"] == seat:
                return msg("ui.keep_going", pair.icons[seat]), False
            return msg("ui.move_saved_next_up", pair.label(state["turn"])), False
        return msg("ui.choice_saved_new_round"), False
    return "", False


async def invite(conn, inline_id, data, user, room=None):
    if not inline_id:
        raise Invalid(msg("ui.send_an_invitation_via_telegrams"))
    _, code, key = data.split(":")
    if key not in GAMES and key not in ("series", "party"):
        raise Invalid(msg("ui.game_unavailable"))
    offer = await conn.fetchrow(
        """SELECT * FROM offers WHERE code=$1 AND $2=ANY(games)
                   AND created>now()-interval '72 hours'""",
        code,
        key,
    )
    if not offer:
        raise Invalid(msg("ui.invitation_expired_send_a_new"))
    owner = offer["owner"]
    if await conn.fetchval("SELECT blocked FROM bot_users WHERE uid=$1", owner) and not audience.admin(
        owner
    ):
        raise Invalid(msg("ui.this_invitation_is_invalid"))
    training = "@trainer" in offer["games"]
    practice = "@practice" in offer["games"]
    if training and (user.id != owner or key not in TRAIN):
        raise Invalid(msg("ui.only_the_host_can_play"))
    if room is None and user.id != owner:
        raise Invalid(msg("ui.invalid_invitation"))
    if room is not None and offer["opponent"] and user.id != offer["opponent"]:
        raise rooms.closed()
    if key in ("series", "party"):
        return await rooms.inline(conn, offer, key, inline_id, user, room)
    mid = slot(inline_id)
    await conn.execute(
        """INSERT INTO matches(id,game,users,names,state,inline_id,locale)
        VALUES($1,$2,$3,$4,$6,$5,$7) ON CONFLICT DO NOTHING""",
        mid,
        key,
        [owner],
        [offer["name"]],
        inline_id,
        {"offer": code, "training": training, "_practice": practice},
        offer["locale"],
    )
    m = await db.game_by_id(conn, mid, True)
    if not m or m["inline_id"] != inline_id or m["game"] != key or owner not in m["users"]:
        raise Invalid(msg("ui.this_invitation_is_invalid"))
    if len(m["users"]) == 1 and m["state"].get("offer") != code:
        raise Invalid(msg("ui.invitation_code_changed"))
    if room is None:
        if len(m["users"]) == 1:
            await db.notify(conn, m)
        return "", False
    if len(m["users"]) != 1:
        raise Invalid(msg("ui.both_seats_are_taken"))
    if user.id == owner and not training:
        return msg("ui.your_friend_needs_to_tap"), True
    m["users"].append(0 if training else user.id)
    m["names"].append(msg("ui.bot") if training else player_name(user))
    m["room"] = room
    m["state"] = new_round(GAMES[key], owner, practice, training=training)
    m["state"]["_animals"] = await players.assign(conn, m["users"])
    await db.persist(conn, m, announce=True)
    return players.Players.of(m).personal(m["state"], 0 if training else 1), False


async def callback(conn, c):
    u = c.from_user
    data = c.data or ""
    if data == "-":
        return "", False
    if data.startswith("ex:") and data[3:] in EXAMPLES:
        return msg("ui.example_move") + loc.example(data[3:]), True
    if data.startswith("r:") and data[2:] in GAMES:
        return players.public_rules(loc.rules(GAMES[data[2:]])), True
    if data.startswith("j:") and re.fullmatch(rf"j:{HANDLE}:[a-z0-9]{{1,12}}", data):
        return await invite(conn, c.inline_message_id, data, u, c.chat_instance)
    private = c.message and c.message.chat.type == "private" and c.message.chat.id == u.id
    if data.startswith("l:"):
        return await rooms.lobby_action(conn, c)
    if private and data.startswith("c:"):
        return await rooms.controls(conn, c)
    if private and data.startswith("n:"):
        from app.club import reminders

        return await reminders.handle(conn, c)
    if private and data == "news:stop":
        await conn.execute("UPDATE profiles SET news=false WHERE uid=$1", u.id)
        return msg("play.unsubscribed"), True
    if data.startswith("a:"):
        return await admin.handle(conn, c, data[2:])
    if private and (rule := re.fullmatch(rf"hr:({HANDLE})", data)):
        mid = rule[1]
        if not await conn.fetchval(
            "SELECT true FROM profiles WHERE uid=$1 AND screen=$2 AND page=$3",
            u.id,
            c.message.message_id,
            "hand." + mid,
        ):
            raise Invalid(msg("ui.open_the_card_from_my"))
        room = await db.game_by_id(conn, mid)
        if not personal.member(room, u.id):
            raise Invalid(msg("ui.game_unavailable_2"))
        return match_rules(room), True
    if private and data.startswith("p:"):
        page = data[2:]
        if not re.fullmatch(
            rf"(?:(?:hand|resume)\.{HANDLE}|cards(?:\.(?:on|off|[0-9]{{1,4}}))?)|"
            rf"(?:club|daily|awards|collection|week(?:\.prev)?|suggestions|rivals(?:\.\d{{1,4}})?|challenge\.{rooms.TOKEN}|room\.{HANDLE}|series|party|quick|alerts)|"
            r"(?:home|settings|lang\.(?:ru|en|zh|auto)|news\.(?:on|off)|random|animal(?:\.[a-z]+)?|stats(?:\.[a-z0-9.]{1,40})?|help|fav|(?:fav|train)\.[a-z0-9]+|cat\.[a-z]+\.[0-9]{1,3}|game\.[a-z0-9]+(?:/(?:daily|suggestions|fav|cat\.[a-z]+\.[0-9]{1,3}))?)",
            page,
        ):
            raise Invalid(msg("ui.open_games_with_games"))
        await navigate(conn, u, page, c.message.message_id)
        if page in ("cards.on", "cards.off"):
            return (
                msg("ui.automatic_cards_on_2") if page == "cards.on" else msg("ui.automatic_cards_off")
            ), False
        if page.startswith("animal."):
            key = page.removeprefix("animal.")
            return players.animal_label(key), False
        return "", False
    match = GAME_BUTTON.fullmatch(data)
    if not match or match[3].startswith("text:"):
        raise Invalid(msg("ui.button_expired"))
    m = await db.game_by_id(conn, match[1], True)
    return await game_button(conn, c, match, m, private=private)


async def game_button(conn, c, match, m, *, private=False, pending=None):
    u = c.from_user
    if not m:
        raise Invalid(msg("ui.game_expired_start_another"))
    if m["inline_id"]:
        if m["inline_id"] != c.inline_message_id or m["room"] != c.chat_instance:
            raise Invalid(msg("ui.use_the_original_game_card"))
    elif m.get("direct"):
        if not private or u.id not in m["members"]:
            raise rooms.closed()
        await rooms.verify(conn, c, "room." + m["id"])
    elif not private or not await conn.fetchval(
        """SELECT true FROM profiles
        WHERE uid=$1 AND screen=$2 AND page=$3""",
        u.id,
        c.message.message_id,
        "play." + m["id"],
    ):
        raise Invalid(msg("ui.practice_closed"))
    try:
        return await move(conn, m, u, int(match[2]), match[3], pending=pending)
    except Invalid as exc:
        raise Invalid(loc.translate(m["game"], str(exc))) from exc


def note(title, detail=""):
    return InlineQueryResultArticle(
        id="tip",
        title=title,
        description=detail or None,
        input_message_content=InputTextMessageContent(message_text=title),
    )


async def text_result(conn, u, match, commit=False):
    mid = match[1]
    rev = int(match[2])
    m = await db.game_by_id(conn, mid, commit)
    if not m or not m["inline_id"] or u.id not in m["users"] or len(m["users"]) != 2:
        raise Invalid(msg("ui.open_your_own_game"))
    seat = m["users"].index(u.id)
    if rev != m["version"] and not simultaneous_ok(m, seat, rev):
        raise Invalid(msg("ui.tap_the_input_button_on"))
    g = GAMES[m["game"]]
    if "result" in m["state"] or not drafts.enabled(g.view(m["state"])):
        raise Invalid(msg("ui.you_cannot_type_right_now"))
    word = (match[3] or "").strip().lower()
    if not re.fullmatch("[а-яё]{1,22}", word):
        raise Invalid(msg("ui.type_one_russian_word_after"))
    drafts.validate_word(g, m["state"], word)
    if commit:
        await move(conn, m, u, rev, "text:" + word)
        return
    try:
        g.play(deepcopy(m["state"]), seat, "text:" + word)
    except Invalid as exc:
        raise Invalid(loc.translate(g.key, str(exc))) from exc
    return InlineQueryResultArticle(
        id=f"t:{mid}:{rev}",
        title=msg("ui.pick", word.upper()),
        description=msg("ui.send_move_and_update_the"),
        input_message_content=InputTextMessageContent(
            message_text=msg("ui.move_by", g.icon, loc.title(g), players.Players.of(m).icons[seat])
        ),
    )


async def chosen(conn, c):
    if c.result_id.startswith("j:") and c.inline_message_id:
        await invite(conn, c.inline_message_id, c.result_id, c.from_user)
    elif c.result_id.startswith("t:"):
        m = ANSWER.fullmatch(c.query.strip())
        if m and c.result_id == f"t:{m[1]}:{int(m[2])}":
            await text_result(conn, c.from_user, m, True)


SPECIAL = _SEARCH["special"]


def special(phrase):
    for key, words in SPECIAL.items():
        if phrase in words or (len(phrase) >= 3 and any(word.startswith(phrase) for word in words)):
            return key
    return None


async def inline(pool, q, thumbs):
    from app.club import discovery

    phrase = q.query.strip()
    u = q.from_user
    if phrase.lower().startswith(_MOVE_PREFIXES):
        match = ANSWER.fullmatch(phrase)
        if not match:
            return [note(msg("ui.type_a_word_after_the"))]
        try:
            async with pool.acquire() as conn:
                return [await text_result(conn, u, match)]
        except Invalid as e:
            return [note(str(e), msg("ui.return_to_the_board_or"))]
    phrase = " ".join(re.sub(r"[\u200b-\u200f\ufeff`]", "", phrase).lower().split())
    if phrase in _SEARCH["all"]:
        phrase = ""
    opponent = None
    if targeted := re.fullmatch(rf"vs ({rooms.TOKEN})(?:\s+(.+))?", phrase):
        async with pool.acquire() as conn:
            opponent = await discovery.opponent(conn, u.id, targeted[1])
        if not opponent:
            return [note(str(rooms.closed()))]
        phrase = targeted[2] or ""
    mode = special(phrase)
    catalog = not phrase and not opponent
    if opponent and mode == "party":
        return [note(str(rooms.closed()))]
    daily = discovery.daily(datetime.now(UTC).date()) if catalog or mode == "daily" else None
    if mode == "daily":
        phrase = daily.key
    prefix, _, query = phrase.partition(" ")
    practice = prefix in _SEARCH["practice"]
    training = prefix in _SEARCH["training"]
    if practice or training:
        phrase = query.strip()
    if opponent and (training or practice):
        return [note(str(rooms.closed()))]
    modes = ["series", "party"] if catalog else [mode] if mode in ("series", "party") else []
    games = [] if mode in modes else [g for g in search(phrase) if not training or g.key in TRAIN]
    if daily:
        games = [daily] + [g for g in games if g.key != daily.key]
    games = games[: 50 - len(modes)]
    if not games and not modes:
        return [note(msg("ui.game_not_found"), msg("ui.type_a_game_name_or"))]
    code = db.code()
    name = player_name(u)
    await pool.execute(
        "INSERT INTO offers(code,owner,name,games,locale,opponent) VALUES ($1,$2,$3,$4,$5,$6)",
        code,
        u.id,
        name,
        modes
        + [g.key for g in games]
        + (["@trainer"] if training else ["@practice"] if practice else []),
        loc.language(),
        opponent,
    )
    results = ui.offers(games, name, code, thumbs, training, practice)
    if daily:
        label = msg("play.game_of_the_day")
        results[0] = results[0].model_copy(update={"title": f"📅 {label} · {results[0].title}"})
    results[1:1] = [rooms.inline_offer(k, name, code, thumbs.get(k)) for k in modes]
    return results
