"""The pilot photo layouts, their keyboard fallbacks and actual delivery boundary."""

import asyncio
from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import AnswerInlineQuery, EditMessageText
from aiogram.types import InputRichMessageContent
from PIL import Image

from app import db, locales, studio_emoji
from app.catalog import GAMES
from app.delivery import emoji_delivery, mini_covers, replies, telegram_upload
from app.delivery.telegram import Runtime
from app.graphics import rendering
from app.model import Invalid
from app.play import mini, mini_photo, personal, service, ui


def match(key, layout="rich"):
    state = service.new_round(GAMES[key], 11, vocabulary="ru")
    state.update(_mini=layout, _animals=["bear", "fox"])
    return {
        "id": "abcdefghijkl",
        "version": 23,
        "inline_id": "table",
        "state": state,
        "users": [11, 12],
        "names": ["Alex", "Alex"],
        "game": key,
        "replay": None,
    }


def keys(markup):
    return {
        b.callback_data.rsplit(":", 1)[1]: b for r in markup.inline_keyboard for b in r if b.callback_data
    }


@pytest.mark.parametrize("game", sorted(mini_photo.GAMES))
@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
def test_photo_preview_then_move_then_return(game, lang):
    m = match(game)
    s = m["state"]
    with locales.using(lang):
        before = deepcopy(m)
        screen = mini.render(m, "demo_bot")
        assert before == m
        assert "<table" not in screen.text and "<b></b>" not in screen.text
        assert locales.msg("mini.help") in screen.text
        with Image.open(BytesIO(screen.image)) as im:
            assert im.width == 960 and 450 <= im.height <= 1160
            im.verify()
        assert "!keys" in keys(screen.keyboard)
        rich = mini_covers.message(
            screen.text, "warm", field=True, after_header=game in mini_photo.BELOW_TITLE
        )
        field, title = rich.html.index("<img "), rich.html.index("<p>")
        assert (title < field) == (game in {"fleet", "radio", "wave", "four", "rps"})
        if game == "fleet":
            assert keys(screen.keyboard)["!keys"].text in screen.text
        s["_mini"] = "keys"
        pad = mini.render(m, "demo_bot")
        assert "!rich" in keys(pad.keyboard)
        assert (pad.image == screen.image) == (game in {"chess", "radio", "rps", "four"})
        if game == "chess":
            playable = {a for a in keys(pad.keyboard) if a.startswith("s")}
            assert len(playable) == 10
            assert {b.text for row in pad.keyboard.inline_keyboard for b in row}.isdisjoint(
                {"⚪️", "⚫️", "▪️", "▫️"}
            )
            assert keys(pad.keyboard)["se2"].text == "♙ e2"
        action = {
            "chess": "se2",
            "mines": "c14",
            "cipher": "3",
            "wave": "text:фестиваль",
            "radio": "n",
            "fleet": "c14",
            "rps": "0",
            "four": "4",
        }[game]
        if game == "wave":
            assert {"~ф", "~ok", "~show"} <= keys(pad.keyboard).keys()
        else:
            assert action in keys(pad.keyboard)
        GAMES[game].play(s, 0, action)
        if game == "chess":
            choices = keys(mini.render(m, "demo_bot").keyboard)
            assert {a for a in choices if not a.startswith("!")} == {"me2e3", "me2e4", "cancel"}
            assert choices["me2e4"].text == "e4"
        s["_mini"] = "rich"
        new = mini.render(m, "demo_bot")
        assert new.image and new.image != screen.image
        for uid in m["users"]:
            assert len(personal.tip(m, uid).encode("utf-16-le")) <= 390
        assert len(service.match_rules(m).encode("utf-16-le")) <= 390


@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_wave_keeps_the_word_and_submit_controls_together_after_the_first_pair(language):
    m = match("wave", "keys")
    s = m["state"]
    s.update(used=["море", "лето"], pair=["солнце", "пляж"])
    with locales.using(language):
        pad = mini.render(m, "demo_bot").keyboard
        buttons = keys(pad)
        tools = next(row for row in pad.inline_keyboard if buttons["?past"] in row)
        submit = next(row for row in pad.inline_keyboard if buttons["~ok"] in row)
        assert len(tools) <= 4 and buttons["~clear"] in tools
        assert len(buttons["?past"].text) <= 8
        assert len(submit) == 3 and buttons["~show"] in submit
        assert submit[0].switch_inline_query_current_chat is not None


@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_cipher_seventh_turn_draft_and_dual_log(language):
    m = match("cipher", "keys")
    s = m["state"]
    s["codes"] = ["615", "216"]
    moves = ("451", "142", "123", "135", "124", "532", "452", "523", "632", "456", "612", "541")

    def guess(word):
        for digit in word:
            GAMES["cipher"].play(s, s["turn"], digit)

    with locales.using(language):
        for word in moves:
            guess(word)
        for seat in (0, 1):
            guess(("21", "51")[seat])
            screen = mini.render(m, "demo_bot")
            visible, _, rest = screen.text.partition("<details>")
            for word in moves[seat::2]:
                assert f"<b>{word}</b>" in visible
            assert all(f"<b>{word}</b>" not in visible for word in moves[1 - seat :: 2])
            assert all(f"<b>{word}</b>" in rest for word in moves)
            assert "🔓" not in screen.text
            assert "undo" in keys(screen.keyboard)
            s["_mini"] = "rich"
            with rendering.capture(object()):
                board = mini.render(m, None)
                assert len(board.image.args[1]) == 12 + seat
                assert board.image.args[2] == s["draft"]
            s["_mini"] = "keys"
            guess("6")
        assert s["result"] == 0
        with rendering.capture(object()):
            final = mini.render(m, None)
            assert len(final.image.args[1]) == 14 and final.image.args[2] == ""
        assert locales.msg("mini.reveal", "🐻", "615", "🦊", "216") in final.text
        assert locales.msg("mini.photo.all_guesses", 14) in final.text
        assert final.text.count("🎯") == 1 and "<b>216</b>" in final.text.split("🎯")[1].split("<br>")[0]


@pytest.mark.parametrize("lang", locales.LANGUAGES)
def test_cipher_empty_turn_and_complete_own_log(lang):
    m = match("cipher")
    state = m["state"]
    state["codes"] = ["654", "532"]
    with locales.using(lang):
        for digit in "123":
            GAMES["cipher"].play(state, 0, digit)
        first = mini.render(m, None)
        # No data from the other player's previous attempt should appear on this diagram.
        state["guesses"][0][0] = "321"
        other = mini.render(m, None)
        assert first.image == other.image
        assert "<b>321</b>" in other.text.partition("<details>")[2]
        for layout in ("rich", "keys"):
            state["_mini"] = layout
            for fallback in (True, False):
                screen = mini.render(m, None, fallback=fallback)
                assert "<b>321</b>" not in screen.text.partition("<details>")[0]


@pytest.mark.parametrize("lang", locales.LANGUAGES)
def test_radio_actor_by_the_controls_even_with_identical_names(lang):
    m = match("radio")
    with locales.using(lang), rendering.capture(object()):
        for turn, icon in enumerate(("🐻", "🦊")):
            for layout in ("rich", "keys"):
                m["state"]["_mini"] = layout
                for fallback in (False, True):
                    screen = mini.render(m, None, fallback=fallback)
                    personal = {b.callback_data for row in screen.keyboard.inline_keyboard for b in row}
                    for action in ("?brief", "?radar"):
                        assert any(value and value.endswith(":" + action) for value in personal)
                    html = screen.text
                    if not fallback:
                        html = mini_covers.message(html, "photo", field=True, after_header=True).html
                        html = html.partition('<img src="tg://photo?id=field"/>')[2]
                    assert (
                        "⏩" in html.partition("<details>")[0]
                        and icon + " Alex" in html.split("⏩", 1)[1].split("</b>", 1)[0]
                    )
            if turn == 0:
                GAMES["radio"].play(m["state"], 0, "n")


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_cipher_resignation_reveals_both_codes_without_an_unfinished_guess(lang):
    m = match("cipher", "keys")
    s = m["state"]
    s.update(codes=["351", "543"])
    for digit in "12345":
        GAMES["cipher"].play(s, s["turn"], digit)
    with locales.using(lang), rendering.capture(object()):
        reveal = locales.msg("mini.reveal", "🐻", "351", "🦊", "543")
        assert reveal not in mini.render(m, None).text
        s.update(result=0, _retired=1)
        for fallback in (True, False):
            page = mini.render(m, None, fallback=fallback)
            assert reveal in page.text and "<b>123</b>" in page.text
            assert "!again" in keys(page.keyboard) and "undo" not in keys(page.keyboard)
            if not fallback:
                assert page.image.args[2] == "" and len(page.image.args[1]) == 1


@pytest.mark.parametrize("game", ["wave", "rps", "radio", "fleet"])
def test_public_jobs_ready_labels_and_drafts_never_use_hidden_values(game):
    m = match(game)
    s = m["state"]
    if game == "wave":
        s.update(pending=["небо", None], _drafts=["", "море"])
        secret = {"pending": ["вода", None], "_drafts": ["", "земля"]}
    elif game == "rps":
        s.update(pending=[0, None])
        secret = {"pending": [2, None]}
    elif game == "radio":
        GAMES[game].play(s, 0, "n")
        secret = {"mines": [1, 2, 3, 4, 6, 7, 24], "drift": [1] * 36}
    else:
        secret = {"ships": [[[1, 2, 3], [12, 13], [17]], [[6, 7, 8], [18, 19], [32]]]}
    for state in (
        s,
        s | {"_mini": "keys"},
        s | {"_retired": 1, "result": 4 if GAMES[game].cooperative else 0},
    ):
        for fallback in (True, False):
            with rendering.capture(object()):
                before = mini.render(m | {"state": state}, None, fallback=fallback)
                after = mini.render(m | {"state": state | secret}, None, fallback=fallback)
            assert before == after


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
async def test_fleet_known_cells_are_legible_read_only_and_bound_to_the_current_map(lang):
    m = match("fleet", "keys")
    s = m["state"]
    s["_axis"] = "ru" if lang == "ru" else "latin"
    s["ships"] = [[[30, 31, 32], [7, 8], [21]]] * 2
    for square in (0, 0, 7, 21):
        GAMES["fleet"].play(s, s["turn"], f"c{square}")
    with locales.using(lang), rendering.capture(object()):
        snapshot = deepcopy(m)
        controls = keys(mini.render(m, None).keyboard)
        actor = SimpleNamespace(id=11)
        for pos, icon, title in [(0, "🔹", "miss"), (7, "💥", "hit"), (21, "☠️", "sunk")]:
            button = controls[f"!shot{pos}"]
            assert button.text == icon and button.disabled is None
            action = button.callback_data.split(":")[-1]
            notice, modal = await service.move(None, m, actor, m["version"], action)
            assert notice.startswith(icon) and not modal
            if title == "hit":
                square = "Б2" if lang == "ru" else "B2"
                assert notice == locales.msg("mini_tactics.shot_hit", square)
        for rev, action in [(22, "!shot7"), (23, "!shot8"), (23, "!shot98")]:
            with pytest.raises(Invalid):
                await service.move(None, m, actor, rev, action)
        assert snapshot == m


@pytest.mark.parametrize("second, rejected", [("right", False), ("right", True), (None, False)])
async def test_fleet_shot_charts_are_one_final_edit_with_a_single_photo_retry(second, rejected):
    m = match("fleet", "keys")
    s = m["state"]
    s.update(ships=[[[1, 2, 3], [12, 13], [17]], [[6, 7, 8], [18, 19], [32]]])
    for cell in (0, 0, 6, 7, 8, 18, 19, 32):
        GAMES["fleet"].play(s, s["turn"], f"c{cell}")
    assert s["result"] == 0
    slides = mini.render(m, None)
    for jpeg in [slides.image, slides.slide]:
        with Image.open(BytesIO(jpeg)) as image:
            # Portrait slides lose their last rank when Web K constrains
            # a 478px-wide carousel to a maximum height of 358px.
            assert image.size == (960, 704)
            assert image.height * 478 <= image.width * 358
    with rendering.capture(object()):
        completed = mini.render(m, None)
        first_grid, second_grid = completed.image.args[1], completed.slide.args[1]
        assert first_grid[1][:3] == ["☠️"] * 3 and first_grid[0][0] == "🔹"
        assert [c for row in second_grid for c in row if c] == ["🔹"]
        assert second_grid[0][1:4] == [""] * 3
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.uploader.prepare = AsyncMock(side_effect=["left", second])
    if rejected:
        bot.edit_message_text.side_effect = [
            TelegramBadRequest(method=None, message="Invalid slideshow"),
            True,
        ]
    await rt.screen("m:" + m["id"], snapshot=m)
    edits = [c.kwargs for c in bot.edit_message_text.await_args_list]
    assert len(edits) == 1 + int(rejected)
    assert all(
        e["inline_message_id"] == "table" and e["reply_markup"] == completed.keyboard for e in edits
    )
    message = edits[0]["rich_message"]
    if second:
        assert "</p><tg-slideshow>" in message.html and message.html.count("<img ") == 2
        assert [(i.id, i.media.media) for i in message.media] == [("field", "left"), ("chart", "right")]
    if not second or rejected:
        retry = edits[-1]["rich_message"]
        assert "<tg-slideshow>" not in retry.html and retry.html.count("<img ") == 1
        assert retry.media[0].media.media == "left"


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
async def test_inline_invitation_ready_cold_rejected_and_classic(sql, lang):
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    user = SimpleNamespace(id=11, first_name="A & B")
    code = mini_photo.band_key("mines", lang)
    with locales.using(lang):

        async def offers(text):
            return await service.inline(sql, SimpleNamespace(query=text, from_user=user), {})

        initial = await offers("mines")
        assert mini_covers.invitations(initial, {}) is initial
        rt.uploader.connected.set()
        await replies.send_results(rt, "cold", initial, 600, 0)
        assert bot.answer_inline_query.await_args.kwargs["cache_time"] == replies.HEADER_RETRY_TTL
        rt.mini_covers[code] = "cached"
        await replies.send_results(rt, "warm", initial, 600, 0)
        assert bot.answer_inline_query.await_args.kwargs["cache_time"] == 600
        await replies.send_results(rt, "partial", await offers(""), 600, 0)
        assert bot.answer_inline_query.await_args.kwargs["cache_time"] == replies.HEADER_RETRY_TTL
        full = mini_covers.invitations(initial, rt.mini_covers)
        assert initial[0].id == full[0].id and initial[0].reply_markup == full[0].reply_markup
        assert isinstance(full[0].input_message_content, InputRichMessageContent)
        method = AnswerInlineQuery(inline_query_id="x", results=full)
        for styled in (False, True):
            response = emoji_delivery._change(method, styled)
            body = response.results[0].input_message_content.rich_message
            assert body.media[0].media.media == "cached" and "<br>" in body.html
            assert "A &amp; B" in body.html
            assert (
                "rich_message"
                in response.model_dump(exclude_none=True)["results"][0]["input_message_content"]
            )
        bot.answer_inline_query.side_effect = [
            TelegramBadRequest(method=method, message="FILE_REFERENCE_EXPIRED"),
            True,
        ]
        await replies.send_results(rt, "x", initial, 30, 0)
        assert rt.mini_refresh.is_set() and code not in rt.mini_covers
        assert bot.answer_inline_query.await_args.args[1] == initial
        assert bot.answer_inline_query.await_args.kwargs["cache_time"] == replies.HEADER_RETRY_TTL
        assert not isinstance(initial[0].input_message_content, InputRichMessageContent)
        await sql.execute("INSERT INTO profiles(uid, name, classic_boards) VALUES (11, 'Mia', true)")
        rt.mini_covers[code] = "fresh"
        for query in ("mines", "practice mines"):
            plain = await offers(query)
            assert mini_covers.invitations(plain, rt.mini_covers) is plain
        forced = await offers("mini mines")
        assert mini_covers.invitations(forced, rt.mini_covers) is forced


def test_photo_job_never_receives_unrevealed_secrets():
    with rendering.capture(object()):
        for key in ("mines", "cipher"):
            m = match(key)
            s = m["state"]
            if key == "mines":
                s.update(private_flags=[[1], []], mines=[1, 2, 3, 4, 5, 6])
            else:
                s["codes"] = ["654", "123"]
            before = mini.render(m, "demo_bot")
            if key == "mines":
                s.update(private_flags=[[], [7]], mines=[10, 11, 12, 13, 14, 15])
            else:
                s["codes"] = ["543", "321"]
            after = mini.render(m, "demo_bot")
            assert isinstance(before.image, rendering.Artwork)
            assert before == after
            assert not any(isinstance(value, dict) for value in before.image.args)


@pytest.mark.parametrize(("language", "square"), [("ru", "В3"), ("en", "C3"), ("zh", "C3")])
def test_last_opened_tile_keeps_the_same_address_on_both_surfaces(language, square):
    m = match("mines")
    state = m["state"] = service.new_round(GAMES["mines"], 11, vocabulary=language)
    state.update(_mini="rich", _animals=["bear", "fox"])
    GAMES["mines"].play(state, 0, "c14")
    with locales.using(language):
        for layout in ("keys", "rich"):
            state["_mini"] = layout
            assert square + " · " in mini.render(m, "demo_bot").text
        del state["last_open"]["pos"]
        assert mini.render(m, "demo_bot").image


def test_chess_icons_are_opt_in_and_preserve_coordinates_and_callbacks():
    symbols = "♔♕♖♗♘♙♚♛♜♝♞♟"
    rows = [
        [ui.btn(f"{c} a{j + 1}", f"g:m:1:sa{j + 1}") for j, c in enumerate(side)]
        for side in (symbols[:6], symbols[6:])
    ]
    markup = studio_emoji.BoardKeyboard(inline_keyboard=rows, board_game="chess")
    method = EditMessageText(text="Board", inline_message_id="x", reply_markup=markup)
    assert "board_game" not in method.reply_markup.model_dump_json()
    result = emoji_delivery._change(method, True).reply_markup
    assert len({b.icon_custom_emoji_id for r in result.inline_keyboard for b in r}) == 12
    for row, out in zip(rows, result.inline_keyboard, strict=True):
        for a, b in zip(row, out, strict=True):
            assert b.icon_custom_emoji_id == studio_emoji._ICONS[studio_emoji._KEYS[a.text[0]]][0]
            assert b.text == a.text[2:] and b.callback_data == a.callback_data
    assert emoji_delivery._change(method, False).reply_markup == markup


@pytest.mark.parametrize("language", ("ru", "en", "zh"))
def test_dark_theme_pawns_keep_their_coordinates_and_the_right_icon(language):
    m = match("chess", "keys")
    with locales.using(language):
        for action in ("se2", "me2e4"):
            GAMES["chess"].play(m["state"], 0, action)
        page = mini.render(m, "demo_bot")
        assert "black_to_move" not in page.keyboard.model_dump_json()
        assert "♟" not in page.text.split("<details>")[0]
        assert page.text.split("<details>")[0].count("<br>") == 1
        assert locales.msg("mini.photo.last", "e4") in page.text.split("</summary>")[0]
        assert len(page.keyboard.inline_keyboard) == 4
        raw = keys(page.keyboard)
        with_icons = keys(studio_emoji.keyboard(page.keyboard))
        for file in "abcdefgh":
            action = f"s{file}7"
            assert raw[action].text == f"♙ {file}7"
            assert with_icons[action].text == f"{file}7"
            assert with_icons[action].icon_custom_emoji_id == studio_emoji._ICONS["ui.pawn-b"][0]
        assert with_icons["sb8"].icon_custom_emoji_id == studio_emoji._ICONS["ui.knight-b"][0]


@pytest.mark.parametrize("game", ("mines", "cipher", "chess", "four", "rps"))
async def test_permission_denied_restores_all_playable_labels(game):
    m = match(game, "keys")
    if game == "mines":
        m["state"].update(open=[0], mines=[1, 2, 3, 4, 5, 6])
    page = mini.render(m, None)
    data = EditMessageText(text="Test", inline_message_id="table", reply_markup=page.keyboard)
    blocked = TelegramBadRequest(method=data, message="PREMIUM_ACCOUNT_REQUIRED")
    call = AsyncMock(side_effect=[blocked, True])
    await emoji_delivery.StudioDelivery("fragment")(call, None, data)
    rich, plain = [keys(at.args[1].reply_markup) for at in call.await_args_list]
    assert set(rich) == set(plain) and plain == keys(data.reply_markup)
    target = {"chess": "se2", "mines": "!cell0", "cipher": "1", "four": "7", "rps": "0"}[game]
    assert rich[target].icon_custom_emoji_id and not plain[target].icon_custom_emoji_id
    assert plain[target].text.strip("⠀")
    if game in ("mines", "cipher", "four"):
        assert rich[target].icon_custom_emoji_id == studio_emoji._DIGITS[plain[target].text]
    # Auto mode must never require Premium on inline messages.
    direct = AsyncMock(return_value=True)
    await emoji_delivery.StudioDelivery("auto")(direct, None, data)
    assert direct.await_args.args[1].reply_markup == page.keyboard


@pytest.mark.parametrize("game", sorted(mini_photo.GAMES))
async def test_media_handoff_without_a_duplicate_edit_or_a_static_cover(game):
    m = match(game)
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.mini_covers[game] = "stale_banner"
    rt.outbound = lambda *_: None
    rt.uploader.prepare = AsyncMock(return_value="live_field")
    assert await rt.screen("m:" + m["id"], snapshot=m, defer=True)
    bot.edit_message_text.assert_not_called()
    rt.uploader.prepare.assert_not_called()
    rt.outbound = None
    await rt.screen("m:" + m["id"], snapshot=m)
    rt.uploader.prepare.assert_awaited_once()
    assert rt.uploader.prepare.await_args.kwargs == {"field": True}
    bot.edit_message_text.assert_awaited_once()
    edit = bot.edit_message_text.await_args.kwargs
    assert edit["rich_message"].media[0].media.media == "live_field"
    assert edit["rich_message"].html.count("<img ") == 1
    assert not edit["text"] and "cover" not in edit["rich_message"].html
    assert edit["inline_message_id"] == m["inline_id"]
    if game in {"cipher", "mines", "wave", "fleet"}:
        rt.mini_covers[mini_photo.band_key(game, "ru")] = "short_header"
        m["state"]["_mini"] = "keys"
        rt.outbound = lambda *_: None
        assert await rt.screen("m:" + m["id"], snapshot=m, defer=True)
        assert bot.edit_message_text.await_count == 1
        rt.outbound = None
        rt.uploader.prepare.return_value = "live_score"
        await rt.screen("m:" + m["id"], snapshot=m)
        edit = bot.edit_message_text.await_args.kwargs
        assert edit["rich_message"].media[0].media.media == "live_score"
        assert "!rich" in keys(edit["reply_markup"])
        assert bot.edit_message_text.await_count == 2
        assert rt.uploader.prepare.await_count == 2
        with Image.open(BytesIO(rt.uploader.prepare.await_args.args[0])) as im:
            assert im.size == (960, 336)


@pytest.mark.parametrize("reject", (True, False))
async def test_unavailable_picture_keeps_legal_choices_without_text_grid(reject):
    m = match("chess")
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.uploader.prepare = AsyncMock(return_value="expired" if reject else None)
    if reject:
        rt.uploader.cache[b"x"] = (1, "expired")
        bot.edit_message_text.side_effect = [
            TelegramBadRequest(method=EditMessageText(text="test"), message="file reference expired"),
            True,
        ]
    await rt.screen("m:" + m["id"], snapshot=m)
    assert bot.edit_message_text.await_count == 1 + int(reject)
    data = bot.edit_message_text.await_args.kwargs
    assert data["rich_message"] is None and "<table" not in data["text"]
    assert {"se2", "!sync"} <= keys(data["reply_markup"]).keys()
    assert not rt.uploader.cache and locales.msg("mini.photo.no_image") in data["text"]


async def test_new_move_cancels_old_frame_before_telegram_edit(monkeypatch):
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.uploader.prepare = AsyncMock(return_value="old_square")
    monkeypatch.setattr(db, "frame_match", AsyncMock(return_value=None))
    m = match("chess")
    await rt.screen("m:" + m["id"], snapshot=m, frame={"frame": "photo"})
    rt.uploader.prepare.assert_awaited_once()
    bot.edit_message_text.assert_not_called()
    assert rt.monitor.events["stale"] == 1


async def test_expired_file_reference_is_replaced_before_dropping_the_picture():
    m = match("chess")
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.uploader.prepare = AsyncMock(side_effect=["old", "new"])
    bot.edit_message_text.side_effect = [
        TelegramBadRequest(method=EditMessageText(text="test"), message="FILE_REFERENCE_EXPIRED"),
        True,
    ]
    await rt.screen("m:" + m["id"], snapshot=m)
    calls = bot.edit_message_text.await_args_list
    assert [c.kwargs["rich_message"].media[0].media.media for c in calls] == ["old", "new"]
    assert calls[0].kwargs["reply_markup"] == calls[1].kwargs["reply_markup"]


@pytest.mark.parametrize("game", sorted(mini_photo.GAMES))
def test_final_picture_can_be_retried_after_upload_failure(game):
    m = match(game, layout="keys")
    m["state"].update(result=0, _retired=1)
    plain = mini.render(m, "demo_bot", fallback=True)
    assert {"!sync", "!again", "!score"} <= keys(plain.keyboard).keys()
    assert not plain.image and locales.msg("mini.photo.no_image") in plain.text
    recovered = mini.render(m, "demo_bot")
    assert recovered.image and "!sync" not in keys(recovered.keyboard)


async def test_first_board_upload_can_finish_after_the_ordinary_http_cutoff(monkeypatch):
    m = match("chess")
    rt = Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    rt.uploader.client = object()

    async def stage(*args):
        await asyncio.sleep(0.55)
        return "first-board"

    monkeypatch.setattr(telegram_upload, "stage", stage)
    await rt.screen("m:" + m["id"], snapshot=m)
    rt.bot.edit_message_text.assert_awaited_once()
    data = rt.bot.edit_message_text.await_args.kwargs
    assert data["rich_message"].media[0].media.media == "first-board"
    assert "!keys" in keys(data["reply_markup"])
    assert rt.uploader.inflight == 0


async def test_field_waits_for_one_upload_slot_and_honors_flood_control(monkeypatch):
    uploader = telegram_upload.BoardUploader(max_inflight=1)
    uploader.client = object()
    busy = asyncio.Event()
    release = asyncio.Event()

    async def stage(client, image):
        busy.set()
        await release.wait()
        return image.decode()

    monkeypatch.setattr(telegram_upload, "stage", stage)
    async with asyncio.timeout(3), asyncio.TaskGroup() as group:
        first = group.create_task(uploader.prepare(b"first"))
        await busy.wait()
        assert await uploader.prepare(b"ordinary") is None
        field = group.create_task(uploader.prepare(b"field", field=True))
        await asyncio.sleep(0)
        assert not field.done() and uploader.inflight == 1
        release.set()
    assert first.result() == "first" and field.result() == "field"
    uploader.paused_until = float("inf")
    assert await uploader.prepare(b"new", field=True) is None
    assert await uploader.prepare(b"field", field=True) == "field"
    assert uploader.inflight == 0


async def test_slow_rich_fields_do_not_pause_other_games(monkeypatch):
    uploader = telegram_upload.BoardUploader()
    uploader.client = object()
    stage = AsyncMock(side_effect=[TimeoutError(), TimeoutError(), "normal"])
    monkeypatch.setattr(telegram_upload, "stage", stage)
    for _ in range(2):
        assert await uploader.prepare(b"field", field=True) is None
    assert not uploader.paused_until and not uploader.inflight
    assert await uploader.prepare(b"normal") == "normal"


async def test_lost_first_edit_releases_the_lease_and_only_replays_the_latest_ui(sql):
    rt = Runtime(AsyncMock(), sql, "https://example.invalid", webhook=True)
    rt.uploader.prepare = AsyncMock(return_value="score")
    m = match("mines", "keys")
    await sql.execute(
        """INSERT INTO matches(id,game,users,names,inline_id,room,state,version)
           VALUES($1,'mines',$2,$3,'deck','two',$4,23)""",
        m["id"],
        m["users"],
        m["names"],
        m["state"],
    )
    target = "m:" + m["id"]
    await sql.execute("INSERT INTO delivery(target,frame) VALUES($1,'turn')", target)
    (lease,) = await db.claim_turns(sql, 1)
    edit = rt.bot.edit_message_text
    edit.side_effect = [TelegramNetworkError(method=EditMessageText(text="test"), message="lost"), True]
    await rt.deliver(lease, interactive=True)
    assert rt.signal.is_set()
    rt.uploader.prepare.assert_awaited_once()
    assert edit.await_count == 1 and edit.await_args.kwargs["request_timeout"] == 1.5
    assert not await db.claim_turns(sql, 1)
    # A later move must replace the old revision, including its keyboard.
    GAMES["mines"].play(m["state"], 0, "c14")
    await sql.execute("UPDATE matches SET state=$1, version=24 WHERE id=$2", m["state"], m["id"])
    retry = await db.claim(sql, background=True)
    assert retry["pending_repair"] and retry["tries"] == 1
    rt.outbound = None
    await rt.deliver(retry)
    assert edit.await_count == 2 and edit.await_args.kwargs["request_timeout"] == 4
    assert keys(edit.await_args.kwargs["reply_markup"])["!cell14"].callback_data.endswith(":24:!cell14")
    assert not await db.claim(sql)
    assert await sql.fetchval("SELECT repair_at > now() FROM delivery WHERE target=$1", target)
    assert (await db.game_by_id(sql, m["id"]))["version"] == 24


async def test_quick_recovery_does_not_repeat_rate_limited_edits(monkeypatch):
    rt = Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    queued = AsyncMock(return_value=False)
    monkeypatch.setattr(db, "finish", queued)
    m = match("cipher", "keys")
    rt.uploader.prepare = AsyncMock(return_value="score")
    monkeypatch.setattr(db, "frame_match", AsyncMock(return_value=m))
    job = dict(m, frame="turn", seq=1, tries=0, target="m:" + m["id"])
    rt.bot.edit_message_text.side_effect = TelegramRetryAfter(
        method=EditMessageText(text="test"), message="rate limit", retry_after=2
    )
    await rt.deliver(job, interactive=True)
    queued.assert_awaited_once_with(None, job, 3)
    assert rt.monitor.events["limited"] == 1 and not rt.monitor.events["timeout"]
