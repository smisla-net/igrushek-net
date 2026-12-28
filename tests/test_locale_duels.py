"""Offline EN/ZH localization checks on the text actually produced by duel engines."""

import random
import re
from copy import deepcopy

import pytest

from app.games.duels import (
    AUCTION,
    BALLOON,
    BLUFF,
    BULLETS,
    CIPHER,
    CLUE_GAME,
    GAMES,
    KEYS,
    LETTERS,
    NIM,
    TUG,
    TWENTY,
    UNIQUE,
    WAVE,
)
from app.games.duels.lexicon import CLUES, TOPICS
from app.games.duels.personal import hint
from app.locales.duels import COPY, translate
from app.model import Invalid

CYR = re.compile("[А-ЯЁа-яё]+")
LANGS = ("en", "zh")


def assert_text(game, source, lang, allowed=()):
    output = translate(game.key, source, lang)
    assert bool(output) == bool(source)
    assert output.count("\n") == source.count("\n")
    assert re.findall("[①②]", source) == re.findall("[①②]", output)
    assert set(CYR.findall(output)) <= set(allowed), (game.key, source, output)
    return output


def check(game, s):
    before = deepcopy(s)
    view = game.view(s)
    public = [view.status, *view.lines, *(c for row in view.grid for c in row)]
    public += [name for row in view.rows for name, _ in row]
    allowed = set()
    if game in (LETTERS, KEYS):
        allowed.update("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ")
        if "result" in s:
            allowed.add(s["word"].upper())
        allowed.update(s.get("attempts", []))
    if game is CLUE_GAME:
        allowed.update(row[0] for row in s["cards"][: len(s["cleared"])])
        allowed.update(s["misses"])
    if game is WAVE:
        allowed.update(s["pair"] + s["used"])
        allowed.update(w.upper() for w in s["pair"])
    for lang in LANGS:
        for text in public:
            assert_text(game, text, lang, allowed)
        if "result" in s:
            continue
        for p in (0, 1):
            personal = allowed.copy()
            if game is WAVE and s["pending"][p] is not None:
                personal.add(s["pending"][p])
            body = assert_text(game, hint(game, s, p), lang, personal)
            assert len(body.encode("utf-16-le")) <= 440, (game.key, body)
            for row in view.rows:
                for _, action in row:
                    if action.startswith("?"):
                        secret = assert_text(game, game.secret(s, p, action), lang, personal)
                        assert len(secret.encode("utf-16-le")) <= 380, (game.key, secret)
    assert before == s


def play(game, s, step, rng):
    p = s["pending"].index(None) if "pending" in s else s["turn"]
    if game is WAVE:
        candidates = ["text:" + chr(1072 + step) * 20]
    elif game is CLUE_GAME:
        w = s["cards"][len(s["cleared"])][0]
        candidates = ["text:" + chr(1072 + step) * len(w)]
    elif game is KEYS:
        candidates = ["text:" + chr(1072 + step) * len(s["word"])]
    else:
        candidates = [
            a
            for row in game.view(s).rows
            for _, a in row
            if not a.startswith("?") and a not in ("-", "input", "back", "undo")
        ]
        rng.shuffle(candidates)
    for a in candidates:
        try:
            game.play(s, p, a)
        except Invalid as exc:
            for lang in LANGS:
                assert_text(game, str(exc), lang)
        else:
            return
    pytest.fail(f"No move in {game.key}")


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_duel_screens_and_both_private_hints_through_final(game):
    s = game.new()
    rng = random.Random(6)
    for step in range(120):
        check(game, s)
        if "result" in s:
            return
        play(game, s, step, rng)
    pytest.fail(game.key)


def test_copy_language_and_unknown_text():
    assert set(COPY) == {g.key for g in GAMES}
    for key, variants in COPY.items():
        assert set(variants) == set(LANGS)
        for lang, parts in variants.items():
            assert len(parts) == 4 and all(x.strip() == x and x for x in parts)
            assert len(parts[1]) <= 70 and len(parts[2]) <= 450
            if lang == "zh":
                assert all(re.search("[一-鿿]", x) for x in parts)
            elif key not in ("clues", "wave", "letters", "keys"):
                assert not CYR.search("".join(parts))
            assert translate(key, "Неизвестный текст", lang) == "Неизвестный текст"
        assert translate(key, "Очки  ① 3", "ru") == "Очки  ① 3"
    assert translate("other", "Патроны", "zh") == "Патроны"


def test_all_riddles_translate_individually_and_only_revealed_clues_appear():
    for answer, *clues in CLUES:
        s = CLUE_GAME.new()
        s["cards"][0] = [answer, *clues]
        for lang in LANGS:
            translated = [assert_text(CLUE_GAME, h, lang) for h in clues]
            for n in (1, 2, 3):
                s["revealed"] = n
                text = assert_text(CLUE_GAME, CLUE_GAME.view(s).status, lang)
                assert all(h in text for h in translated[:n])
                assert all(h not in text for h in translated[n:])
            if 5 <= len(answer) <= 7:
                k = KEYS.new() | {"word": answer, "hints": clues, "positions": list(range(5))}
                for seat in (0, 1):
                    msg = translate("keys", hint(KEYS, k, seat), lang)
                    assert translated[seat] in msg
                    assert translated[1 - seat] not in msg and translated[2] not in msg
                    assert answer not in msg.lower()
    for topic in TOPICS:
        for lang in LANGS:
            assert_text(LETTERS, topic, lang)


def test_drafts_are_never_translated_as_instructions_or_revealed():
    s = WAVE.new() | {"pair": ["море", "лес"], "_drafts": ["скрыто", "черновик"]}
    WAVE.play(s, 0, "text:огонь")
    check(WAVE, s)
    for lang in LANGS:
        mine = translate("wave", hint(WAVE, s, 0), lang)
        theirs = translate("wave", hint(WAVE, s, 1), lang)
        board = translate("wave", WAVE.view(s).status, lang)
        assert "огонь" in mine and "огонь" not in board + theirs
        assert "скрыто" not in mine + theirs + board and "черновик" not in mine + theirs + board
    WAVE.play(s, 1, "text:огонь")
    check(WAVE, s)
    check(LETTERS, LETTERS.new() | {"_typing": True, "_drafts": ["abc", "xyz"]})


def test_hidden_cards_codes_and_row_names():
    s = TWENTY.new() | {"hands": [["Т♣", "К♠"], ["В♥", "Д♦"]]}
    for lang in LANGS:
        assert "A♣" in translate("twenty", TWENTY.secret(s, 0, "?hand"), lang)
        assert "J♥" not in translate("twenty", TWENTY.secret(s, 0, "?hand"), lang)
        assert "Q♦" in translate("twenty", TWENTY.secret(s, 1, "?hand"), lang)
        assert translate("nim", "Б −2", lang) == "B −2"
        assert translate("nim", "В", lang) == "C"
        assert translate("letters", "В", lang) == "В"
    check(TWENTY, s)
    s = CIPHER.new() | {"codes": ["256", "134"]}
    for c in "134":
        CIPHER.play(s, 0, c)
    check(CIPHER, s)
    for lang in LANGS:
        for p in (0, 1):
            mine = translate("cipher", hint(CIPHER, s, p), lang)
            assert s["codes"][p] in mine
        assert "256" not in translate("cipher", CIPHER.view(s).status, lang)
    check(NIM, {"piles": [0, 0, 2], "turn": 0})
    check(NIM, NIM.new() | {"piles": [0, 0, 1]})


@pytest.mark.parametrize(
    "game,action",
    [
        (BULLETS, "shoot"),
        (BALLOON, "patch"),
        (UNIQUE, "ok"),
        (TUG, "27"),
        (AUCTION, "-20"),
        (BLUFF, "call"),
        (CIPHER, "0"),
        (KEYS, "text:аа"),
        (LETTERS, "text:аа"),
        (WAVE, "text:test"),
    ],
    ids=lambda a: getattr(a, "key", a),
)
def test_invalid_actions_are_localized(game, action):
    s = game.new()
    if game is LETTERS:
        s["word"] = "собака"
    for p in (0, 1, 4):
        with pytest.raises(Invalid) as exc:
            game.play(s, p, action)
        for lang in LANGS:
            assert_text(game, str(exc.value), lang)


def test_final_word_and_seventh_guess_do_not_truncate_private_feedback():
    s = KEYS.new()
    KEYS.play(s, 0, "text:" + s["word"])
    check(KEYS, s)
    s = CLUE_GAME.new()
    for index in range(3):
        CLUE_GAME.play(s, s["turn"], "text:" + s["cards"][index][0])
        check(CLUE_GAME, s)
    assert s["result"] == 3
    s = CIPHER.new() | {"codes": ["654", "123"]}
    for code in ("145", "243", "316", "421", "516", "615"):
        for digit in code + code:
            CIPHER.play(s, s["turn"], digit)
    for digit in "123":
        CIPHER.play(s, 0, digit)
    check(CIPHER, s)
    for lang in LANGS:
        for seat in (0, 1):
            body = translate("cipher", hint(CIPHER, s, seat), lang)
            assert len(body.encode("utf-16-le")) <= 380
    for digit in "654":
        CIPHER.play(s, 1, digit)
    check(CIPHER, s)
    assert s["result"] == 2


def test_longest_wave_history_stays_within_popup_budget():
    s = WAVE.new() | {"pair": ["апельсин", "рассвет"]}
    for step in range(6):
        WAVE.play(s, step % 2, "text:" + chr(1072 + step) * 20)
    for lang in LANGS:
        text = translate("wave", hint(WAVE, s, 1), lang)
        assert all(word in text for word in [*s["used"], *s["pair"]])
        assert len(text.encode("utf-16-le")) <= 380


def test_dynamic_templates_are_well_formed_in_both_languages():
    from app.locales.duels_messages import MESSAGES

    for games, phrases in MESSAGES.items():
        for source, en, zh in phrases:
            count = sum(c in "~@#*" for c in source)
            args = [str(i) for i in range(count)]
            for output in (en, zh):
                assert output.format(*args).strip()
                assert sorted(map(int, re.findall(r"{(\d+)}", output))) == list(range(count)), (
                    games,
                    source,
                    output,
                )
