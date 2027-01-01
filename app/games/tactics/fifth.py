"""A two-person letter hunt. Guesses reveal new letters without their positions."""

from itertools import combinations, permutations

from app.games.duels.common import available, numbered, simultaneous, submit
from app.games.duels.wordsets import BANK
from app.locales.resources import compose, read, source
from app.model import Game, State, View

from .field import RNG, SEAT, private

# Five distinct letters per answer. Only show the candidates after the surveys.
_WORDS = read("shared", "words")
_THEMES = read("ru", "tactics")["fifth"]
THEMES = {_THEMES[key]: words for key, words in _WORDS["themes"].items()}
PROBES = set(_WORDS["word_bank"])
PROBES.update(word for group in THEMES.values() for word in group)
EN_THEMES = {_THEMES[key]: words.split() for key, words in BANK["fifth"].items()}
EN_PROBES = set(BANK["probes"].split()) | set().union(*EN_THEMES.values())
ZH_THEMES = {_THEMES[key]: [row[0] for row in cards] for key, cards in BANK["phrases"].items()}
_HAN = frozenset("".join(word for words in ZH_THEMES.values() for word in words))


def _ballots(target: str, final: list[str], probes: set[str] = PROBES) -> list[list[str]]:
    # Reserve a path to all five letters. Three pairs cover the whole answer.
    pool = probes.difference(final)
    pairs = {}
    for word in pool:
        overlap = frozenset(target).intersection(word)
        if len(overlap) == 2:
            pairs.setdefault(overlap, []).append(word)
    paths = [path for path in combinations(pairs, 3) if len(set().union(*path)) == 5]
    path = list(RNG.choice(paths))
    RNG.shuffle(path)
    choices = []
    for letters in path:
        picks = [RNG.choice(pairs[letters])]
        for count in [0, 1]:
            picks.append(RNG.choice([w for w in pool if len(set(w).intersection(target)) == count]))
        pool.difference_update(picks)
        RNG.shuffle(picks)
        choices.append(picks)
    return [*choices, final]


def _character_groups(target: str, final: list[str]) -> list[list[str]]:
    """Test unordered character groups, then choose an actual five-character phrase.

    Like the word decks, each ballot contains one double, one single and one
    miss. The three doubles together include all five characters.
    """
    letters = RNG.sample(target, 5)
    other = sorted(_HAN.difference(target))
    used = set(final)
    ballots = []
    for pair in (letters[:2], letters[2:4], [letters[4], letters[0]]):
        row = []
        for shared in (pair, [RNG.choice(letters)], []):
            group = shared + RNG.sample(other, 5 - len(shared))
            RNG.shuffle(group)
            candidate = "".join(group)
            # At most 11 reserved strings versus 120 distinct permutations.
            if candidate in used:
                candidate = next(w for w in map("".join, permutations(group)) if w not in used)
            row.append(candidate)
            used.add(candidate)
        RNG.shuffle(row)
        ballots.append(row)
    return [*ballots, final]


def new(language: str = "ru") -> State:
    themes = {"en": EN_THEMES, "zh": ZH_THEMES}.get(language, THEMES)
    theme = RNG.choice(list(themes))
    final = RNG.sample(themes[theme], 3)
    target = RNG.choice(final)
    ballots = (
        _character_groups(target, final)
        if language == "zh"
        else _ballots(target, final, EN_PROBES if language == "en" else PROBES)
    )
    return {
        **simultaneous(),
        **({"_lexicon": language} if language in ("en", "zh") else {}),
        "theme": theme,
        "target": target,
        "ballots": ballots,
        "hints": RNG.sample(target, 2),
        "found": "",
        "log": [],
    }


def play(s: State, player: int, action: str) -> None:
    available(s, player)
    index = numbered(action, range(3))
    votes = submit(s, player, index)
    if votes is None:
        return
    turn = s["rounds"] - 1
    words = s["ballots"][turn]
    if turn == 3:
        guesses = [words[v] for v in votes]
        s["last"] = compose("tactics_fifth.play_line").format(
            value1=guesses[0], value2=guesses[1], value3=s["target"]
        )
        s["result"] = 3 if len(s["found"]) >= 3 and guesses == [s["target"]] * 2 else 4
        if guesses[0] != guesses[1]:
            s["last"] += compose("tactics_fifth.play")
        elif guesses[0] != s["target"]:
            s["last"] += compose("tactics_fifth.play_2")
        return
    captain = turn % 2
    word = words[votes[captain]]
    overlap = set(word).intersection(s["target"])
    new_letters = overlap.difference(s["found"])
    s["found"] = "".join(sorted(set(s["found"]) | overlap))
    who = source("tactics.fifth.together") if votes[0] == votes[1] else SEAT[captain]
    s["log"].append(
        f"{who} · {word} → {', '.join(sorted(overlap)) or source('tactics.fifth.no_matches')} (+{len(new_letters)})"
    )
    if s["rounds"] == 3 and len(s["found"]) < 3:
        s.update(result=4, last=compose("tactics_fifth.play_line_2").format(value1=s["target"]))


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?hint")
    letter = s["hints"][player]
    text = source("tactics.fifth.the_answer_contains_your_partner").format(letter=letter)
    choice = s["pending"][player]
    if choice is not None:
        text += compose("tactics_fifth.secret_line").format(value1=s["ballots"][s["rounds"]][choice])
    return text


def view(s: State) -> View:
    done = "result" in s
    final = s["rounds"] == 3
    rows = []
    notes = [
        compose("tactics_fifth.view_line").format(value1=s["theme"], value2=len(s["found"])),
        *s["log"],
    ]
    if done:
        notes.append(s["last"])
        phase = source("tactics.fifth.answer")
        if len(s["found"]) < 3:
            notes.append(source("tactics.fifth.you_needed_at_least_3"))
    else:
        rows = [
            [(w, str(i)) for i, w in enumerate(s["ballots"][s["rounds"]])],
            [(compose("tactics_fifth.view"), "?hint")],
        ]
        phase = (
            source("tactics.fifth.final")
            if final
            else compose("tactics_fifth.view_line_2").format(value1=s["rounds"] + 1)
        )
        task = (
            compose("tactics_fifth.view_2")
            if final
            else compose("tactics_fifth.view_line_3").format(value1=SEAT[s["rounds"] % 2])
        )
        if s["found"]:
            notes.append(source("tactics.fifth.letters_are_in_alphabetical_order"))
        notes.append(task)
    letters = s["target"] if done else s["found"].ljust(5, "?")
    return View(
        "\n".join(notes),
        rows,
        [list(letters)],
        [
            s["theme"],
            phase,
            compose("tactics_fifth.view_line_4").format(value1=len(s["found"])),
            source("tactics.fifth.answer_revealed")
            if done
            else source("tactics.fifth.one_shared_answer")
            if final
            else source("tactics.fifth.need_at_least_3"),
        ],
    )


GAME = Game(
    "fifth",
    source("games.tactics.fifth.title"),
    "🔠",
    "coop",
    source("games.tactics.fifth.summary"),
    source("games.tactics.fifth.rules"),
    new,
    view,
    play,
    secret,
)
