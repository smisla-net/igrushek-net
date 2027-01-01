"""Public Mini actions, secret prompts and natural completions for localized words."""

import random
import re
from collections import Counter
from itertools import combinations
from types import SimpleNamespace as NS

import pytest

from app import db, locales
from app.catalog import GAMES
from app.games.duels import wordsets
from app.games.duels.lexicon import CLUES
from app.games.tactics import fifth
from app.model import Invalid
from app.play import drafts, mini, personal, service

PLAYERS = [NS(id=1, first_name="Alex"), NS(id=2, first_name="Alex")]
WORDS = ["wave", "keys", "letters", "clues", "fifth"]
BOT = "example_bot"


def test_every_english_ballot_has_a_solution_even_without_its_entire_theme():
    # Reserving the whole theme is stricter than excluding any three finalists.
    for words in fifth.EN_THEMES.values():
        pool = fifth.EN_PROBES.difference(words)
        assert len(words) >= 3
        for target in words:
            assert len(target) == len(set(target)) == 5
            sizes = Counter(len(set(w).intersection(target)) for w in pool)
            assert sizes[0] >= 3 and sizes[1] >= 3
            pairs = {frozenset(w).intersection(target) for w in pool}
            assert any(
                len(set().union(*path)) == 5
                for path in combinations([p for p in pairs if len(p) == 2], 3)
            ), target


def test_answer_pools_and_keyboard_sizes(monkeypatch):
    monkeypatch.setattr(wordsets, "RNG", random.Random(45))
    assert wordsets.BANK["answers"].keys() <= {word for word, *_ in CLUES}
    for lang in ("en", "zh"):
        candidates = wordsets._CARDS[lang]
        assert len({r[0] for r in candidates}) == len(candidates) >= 70
        for word, *hints in candidates:
            assert len(hints) == 3 and len(word) >= 2 and wordsets.valid({"_lexicon": lang}, word)
        for key in WORDS[:-1]:
            for _ in range(35):
                state = service.new_round(GAMES[key], 1, vocabulary=lang)
                if key == "wave":
                    assert len(state["pair"]) == 2 and all(
                        wordsets.valid(state, c) for c in state["pair"]
                    )
                elif key == "keys":
                    assert len(set(state["positions"])) == 5
                elif key == "clues":
                    assert len({w for w, *_ in state["cards"]}) == 5
                for i in range(5 if key == "clues" else 1):
                    if i:
                        state["cleared"].append(False)
                    pad = wordsets.pad(state)
                    if key != "wave":
                        answer = state["cards"][i][0] if key == "clues" else state["word"]
                        assert set(answer) <= set(pad)
                        if key == "clues":
                            for spelling in wordsets.clue_answers(answer, lang):
                                assert set(spelling) <= set(pad)
                    assert len(set(pad)) == len(pad) == (24 if lang == "zh" else 26)
                    assert len(drafts.layout(state)) == 4


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
def test_only_curated_equivalents_solve_the_current_clue(lang):
    game = GAMES["clues"]
    bank = CLUES if lang == "ru" else wordsets._CARDS[lang]
    answers = {word: list(card) for word, *card in bank}
    for word, alternatives in wordsets.BANK["clue_alternatives"][lang].items():
        for spelling in alternatives:
            state = service.new_round(game, 1, vocabulary=lang)
            state["cards"][0] = [word, *answers[word]]
            assert wordsets.valid(state, spelling) and len(spelling) == len(word)
            assert spelling not in answers
            drafts.validate_word(game, state, spelling)
            game.play(state, 0, "text:" + spelling.replace("ё", "е").upper())
            assert state["cleared"] == [True] and spelling in state["last"]
            assert state["turn"] == 1 and state["revealed"] == 1


def test_different_valid_length_words_are_still_misses():
    game = GAMES["clues"]
    state = game.new()
    state["cards"][0] = list(next(card for card in CLUES if card[0] == "градусник"))
    game.play(state, 0, "text:будильник")
    assert state["revealed"] == 2 and not state["cleared"]
    for language in ("en", "zh"):
        with locales.using(language):
            translated = locales.translate("clues", state["last"])
            assert "Ответ" not in translated and "будильник" in translated
    game.play(state, 1, "text:термометр")
    assert state["cleared"] == [True]


def test_chinese_groups_have_one_zero_one_single_one_double_and_a_complete_route():
    for words in fifth.ZH_THEMES.values():
        for word in words:
            assert len(word) == len(set(word)) == 5
            final = [word, *[w for w in words if w != word][:2]]
            ballots = fifth._character_groups(word, final)
            assert ballots[-1] == final
            assert len({x for group in ballots for x in group}) == 12
            doubles = []
            for row in ballots[:3]:
                hits = [set(group).intersection(word) for group in row]
                assert sorted(map(len, hits)) == [0, 1, 2]
                doubles.append(max(hits, key=len))
            assert set.union(*doubles) == set(word)


async def tap(pool, seat, data):
    callback = NS(
        from_user=PLAYERS[seat],
        data=mini.callback_data(data),
        inline_message_id="board",
        chat_instance="room",
        message=None,
    )
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(conn, callback)


async def setup(pool, key, lang):
    with locales.using(lang):
        (offer,) = await service.inline(pool, NS(query=key, from_user=PLAYERS[0]), {})
    # Joining from a client in a different language never changes the puzzle.
    with locales.using("ru"):
        await tap(pool, 1, offer.id)
    match = await db.game_by_id(pool, service.slot("board"))
    assert match["locale"] == lang and match["state"]["_lexicon"] == lang
    return match


def buttons(match, lang):
    with locales.using(lang):
        page = mini.render(match, BOT)
        native = mini.render(match, BOT, fallback=True)
        assert not re.search("[а-яА-ЯЁё]|Russian|俄语|俄文", page.text)
        controls = re.findall(r' data="([^"]+)"', page.text)
        assert all(x.isascii() and len(x) <= 64 for x in controls)
        controls.extend(
            b.callback_data for row in page.keyboard.inline_keyboard for b in row if b.callback_data
        )
        actions = {mini.callback_data(x).split(":", 3)[3]: x for x in controls if x.startswith("g:")}
        alternate = {
            b.callback_data.split(":", 3)[3]
            for row in native.keyboard.inline_keyboard
            for b in row
            if b.callback_data and b.callback_data.startswith("g:")
        }
        if match["game"] == "wave" and "result" in match["state"]:
            assert actions.keys() | {"!sync"} == alternate
        elif match["state"]["_mini"] == "keys":
            assert actions.keys() == alternate
        else:
            assert actions.keys() - {"!keys"} == alternate - {"!rich"}
        return actions


def choose(key, state, seat):
    if key == "fifth":
        options = state["ballots"][state["rounds"]]
        return str(max(range(3), key=lambda i: len(set(options[i]).intersection(state["target"]))))
    if key == "letters" and not state.get("_typing"):
        return "~open" if state["tried"] else "l0"
    pad = wordsets.pad(state)
    if key == "wave":
        word = pad[:4]
    elif key == "clues":
        word = state["cards"][len(state["cleared"])][0]
    elif key == "keys" and not state["attempts"]:
        word = pad[0] * len(state["word"])
    else:
        word = state["word"]
    draft = state.get("_drafts", ["", ""])[seat]
    return "~" + word[len(draft)] if len(draft) < len(word) else "~ok"


@pytest.mark.parametrize("lang", ("en", "zh"))
@pytest.mark.parametrize("key", WORDS)
async def test_deal_play_and_rematch_with_two_client_locales(sql, lang, key):
    m = await setup(sql, key, lang)
    with locales.using("ru"):
        assert locales.msg("mini_words.deck." + lang) in personal.tip(m, 2)
    with locales.using(lang):
        for uid in (1, 2):
            card = personal.screen(m, uid)
            assert card.image.startswith(b"\xff\xd8")
            assert not re.search("[а-яА-ЯЁё]|Russian|俄语|俄文", card.text)
        assert not re.search("[а-яА-ЯЁё]|Russian|俄语|俄文", service.match_rules(m))
    if key == "wave":
        overview = mini.render(m, BOT)
        assert overview.image
        await tap(sql, 0, overview.keyboard.inline_keyboard[0][0].callback_data)
        m = await db.game_by_id(sql, m["id"])
        assert m["state"]["_mini"] == "keys"
    for _ in range(90):
        s = m["state"]
        if "result" in s:
            break
        seat = s["turn"] if "turn" in s else s["pending"].index(None)
        action = choose(key, s, seat)
        before = buttons(m, lang)
        with locales.using(lang):
            assert not re.search("[а-яА-ЯЁё]|Russian|俄语|俄文", personal.tip(m, seat + 1))
            await tap(sql, seat, before[action])
        after = await db.game_by_id(sql, m["id"])
        if action.startswith("~") and action not in ("~open", "~ok"):
            assert mini.render(after, BOT) == mini.render(m, BOT)
        m = after
    assert "result" in m["state"] and "_retired" not in m["state"]
    if GAMES[key].cooperative:
        assert m["state"]["result"] == 3
    assert await sql.fetchval("SELECT sum(played) FROM scores WHERE game=$1", key) == 2
    for seat in (0, 1):
        await tap(sql, seat, buttons(m, lang)["!again"])
        m = await db.game_by_id(sql, m["id"])
    assert m["users"] == [2, 1] and m["state"]["_lexicon"] == lang
    assert "result" not in m["state"]


@pytest.mark.parametrize(("lang", "word"), [("en", "invention"), ("zh", "银河系")])
async def test_native_inline_entry_outside_the_pad_and_stale_input(sql, lang, word):
    m = await setup(sql, "wave", lang)
    query = f"move {m['id']} {m['version']} {word}"
    match = service.ANSWER.fullmatch(query)
    assert match
    with locales.using(lang):
        async with sql.acquire() as conn, conn.transaction():
            offer = await service.text_result(conn, PLAYERS[0], match)
            assert (
                word.upper() in offer.title
                and word.upper() not in offer.input_message_content.message_text
            )
            await service.text_result(conn, PLAYERS[0], match, True)
            await service.text_result(conn, PLAYERS[1], match, True)
            with pytest.raises(Invalid):
                await service.text_result(conn, PLAYERS[0], match, True)
    assert (await db.game_by_id(sql, m["id"]))["state"]["result"] == 3
