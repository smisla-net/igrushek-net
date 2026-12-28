"""Localize resolved player-facing strings without reading either player's hidden state."""

import re
from functools import cache
from string import Formatter

from app.games.tactics import GAMES, mines

from .tactics_copy import COPY, PRIVATE_RULES
from .tactics_dialog import DIALOG
from .tactics_facts import FACTS
from .tactics_maps import FLEET, MINES, RADIO

_SOURCES = {game.key: game for game in GAMES}
_COMMON = [
    (
        "Играть могут только два участника партии.",
        "Only the two players can play.",
        "只有本局的两名玩家可以操作。",
    ),
    ("Партия завершена.", "The game has ended.", "本局已结束。"),
    ("Партия уже завершена.", "The game has already ended.", "本局已经结束。"),
    (
        "Сейчас ход другого игрока. Дождись своей очереди.",
        "Wait for the other player to finish.",
        "请等对方完成本回合。",
    ),
    ("Сейчас ход другого игрока.", "It's the other player's turn.", "现在轮到对方。"),
    ("Эта подсказка недоступна.", "This hint is unavailable.", "无法查看这条提示。"),
    ("Выберите доступную клетку на поле.", "Choose an available square.", "请选择可以点击的格子。"),
    ("Для этой игры нет личной подсказки.", "This game has no private hints.", "此游戏没有个人提示。"),
    (
        "Сначала нажми «В игру» под приглашением.",
        "Tap Join on the invitation first.",
        "请先点邀请下方的「加入」。",
    ),
    (
        "Твой выбор уже принят. Ждём второго игрока.",
        "Choice saved. Waiting for the other player.",
        "已记录你的选择，请等对方选择。",
    ),
    (
        "Так ходить нельзя. Выбери другую кнопку под полем.",
        "That move isn't available. Choose another button.",
        "这一步不可用，请选另一个按钮。",
    ),
]
_MESSAGES = {**DIALOG, "fleet": FLEET, "mines": MINES, "radio": RADIO}
_FIELDS = {
    "n": r"[+−-]?\d+",
    "m": r"[+−-]?\d+",
    "a": r"[А-Е][1-6]",
    "b": r"[А-Е][1-6]",
    "p": "[①②]",
    "q": "[①②]",
    "token": "[🔵🟠]",
    "letter": "[А-ЯЁ]",
    "word": "[А-ЯЁ]{5}",
    "boat": "[АБВ]",
}
_FERRY_LABELS = dict(zip("АБВ", "ABC", strict=True))
_RUSSIAN = re.compile("[а-яё]")
_FERRIES = re.compile(r"(?<![А-Яа-я])([АБВ])(?![А-Яа-я0-9])")


@cache
def _catalogue(key):
    """Compile bounded numeric, role and coordinate slots once, outside the game loop."""
    fixed = {}
    templates = []
    entries = [*_COMMON, *_MESSAGES[key]]
    if key == "fake":
        entries.extend(FACTS)
    for ru, en, zh in sorted(entries, key=lambda row: len(row[0]), reverse=True):
        if "{" not in ru:
            fixed[ru] = (en, zh)
            continue
        pattern = "".join(
            re.escape(fragment) + (f"(?P<{name}>{_FIELDS[name]})" if name else "")
            for fragment, name, _, _ in Formatter().parse(ru)
        )
        templates.append((re.compile(pattern), (en, zh)))
    return fixed, re.compile("|".join(map(re.escape, fixed))), templates


def translate(key: str, text: str, lang: str) -> str:
    """Translate rendered prose only. Keep coordinates, puzzle letters and anonymous seats intact."""
    if not text or lang not in ("en", "zh") or key not in COPY:
        return text
    if key == "mines" and text == mines.PRIVATE_RULES:
        return PRIVATE_RULES[lang]
    if key == "ferry" and text in _FERRY_LABELS:
        return _FERRY_LABELS[text]
    if not _RUSSIAN.search(text):
        return text
    game = _SOURCES[key]
    for index, original in enumerate((game.title, game.summary, game.rules)):
        if text == original:
            return COPY[key][lang][index]
    slot = int(lang == "zh")
    fixed, pattern, templates = _catalogue(key)
    if text in fixed:
        return fixed[text][slot]
    result = text
    for dynamic, translations in templates:
        result = dynamic.sub(
            lambda match, target=translations[slot]: target.format(**match.groupdict()), result
        )
    result = pattern.sub(lambda match: fixed[match[0]][slot], result)
    if key == "ferry":
        result = _FERRIES.sub(lambda match: _FERRY_LABELS[match[0]], result)
    # Unknown prose is handled by the outer UI. Avoid returning a half-translated sentence.
    if result == text or _RUSSIAN.search(result):
        return text
    return result.replace("«", "“" if lang == "en" else "「").replace("»", "”" if lang == "en" else "」")
