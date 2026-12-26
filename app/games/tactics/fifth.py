"""A two-person letter hunt. Guesses reveal new letters without their positions."""

from itertools import combinations

from app.games.duels.common import available, numbered, prompt, simultaneous, submit
from app.model import Game, State, View

from .field import RNG, SEAT, private

# Five distinct letters per answer. Only show the candidates after the surveys.
THEMES = {
    "В море": ["ШТОРМ", "СУДНО", "ПИРАТ"],
    "На кухне": ["ВИЛКА", "МИСКА", "БОКАЛ"],
    "В школе": ["ПЕНАЛ", "ДОСКА", "МЕЛОК"],
    "В зоопарке": ["ЗЕБРА", "ЛЕМУР", "ТАПИР"],
    "В театре": ["СЦЕНА", "БАЛЕТ", "ТАНЕЦ"],
    "В лесу": ["БЕЛКА", "ДЯТЕЛ", "КОМАР"],
    "В саду": ["СЛИВА", "ВЕТКА", "ЛИМОН"],
    "В горах": ["СКЛОН", "ОБРЫВ", "РУЧЕЙ"],
    "В городе": ["МЕТРО", "РЫНОК", "БАШНЯ"],
    "На небе": ["СТРИЖ", "ВИХРЬ", "ОРЛАН"],
}
_WORD_BANK = """
АРБУЗ БАТОН БЕРЕГ БИРЖА БОЧКА БУКЕТ БУКВА БУРАН ВАГОН ВАЛИК ВЕСЛО
ВЕСНА ВЕЧЕР ВЗЛЁТ ВИШНЯ ВОЛНА ВОЛОС ВЫХОД ГАРАЖ ГЛИНА ГОЛОС ГОНКА
ГОРОД ГОРКА ГОРЛО ГОСТЬ ГРУША ДВЕРЬ ДИВАН ДОЖДЬ ДОМИК ДОСКА ДОСУГ
ДРОЗД ДРУИД ДУБЛЬ ЖЕТОН ЗАКОН ЗАБОР ЗАВОД ЗАМОК ЗВЕНО ЗВУКИ ЗЕМЛЯ
ЗЕРНО ИГРОК ИСКРА КАМЫШ КАНАТ КАРТА КАТОК КЕФИР КУМИР КНИГА КОБРА
КОНУС КОТЁЛ КОШКА КРЫЛО КРЫША КУКЛА КУЛОН КУСОК ЛАМПА ЛЕНТА ЛЕТОК
ЛИДЕР СПЛАВ ЛОДКА ЛОЖКА ЛУЧИК МАРКА МАСЛО МАЧТА МАЯКИ МЕДИК МЕСЯЦ
МЕТКА МЕЧТА МИНУС МОРОЗ МУЗЕЙ НАБОР НИТКА НОМЕР ОБЛИК ОБМЕН ОГОНЬ
ОЗЕРО ОКЕАН ОРДЕН ОСЕНЬ ОТВЕТ ПАКЕТ ПАРУС ПЕВЕЦ ПЕРЕЦ ПЕСОК ПИЛОТ
ПИРОГ ПЛИТА ПЛЯЖИ ПОБЕГ ПОЕЗД ПОИСК ПОЛЮС ПОЧТА ПРАВО ПРУДЫ ПУЛЬТ
ПЯТНО РАДИО РАМКА РЕЧКА РОБОТ РУБИН РУКАВ РЫБАК САЛАТ САПОГ СЕВЕР
СЕТКА СЛОВО СМЕНА СВЕЧА СОКОЛ СОСНА СПОРТ СТЕПЬ СТОЛБ СУМКА СФЕРА
ТАКСИ ТЕАТР ТЕЛЕЦ ТЕПЛО ТОВАР ТРЕНД ТРОПА ТРУБА ТУМАН УГОЛЬ УЗОРЫ
УКРОП ФАКЕЛ ФИЛЬМ ФОКУС ФОРМА ФРУКТ ХВОСТ ХУТОР ЦВЕТЫ ЦИФРА ЧАШКА
ЧЕСТЬ ЧИСЛО ШАРИК ШКОЛА ШЛЯПА ШПАГА ШТАМП ЩЕНОК ЭКРАН ЮНОША ЯКОРЬ ЧАЙКА МОЙКА ЗАЙКА ЛАЙКА СОЙКА РЕЙКА БАЙКА
"""
PROBES = set(_WORD_BANK.split())
PROBES.update(word for group in THEMES.values() for word in group)


def _ballots(target: str, final: list[str]) -> list[list[str]]:
    # Reserve a path to all five letters. Three pairs cover the whole answer.
    pool = PROBES.difference(final)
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


def new() -> State:
    theme = RNG.choice(list(THEMES))
    final = RNG.sample(THEMES[theme], 3)
    target = RNG.choice(final)
    return {
        **simultaneous(),
        "theme": theme,
        "target": target,
        "ballots": _ballots(target, final),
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
        s["last"] = f"① {guesses[0]} · ② {guesses[1]}\nЗагадано слово {s['target']}."
        s["result"] = 3 if len(s["found"]) >= 3 and guesses == [s["target"]] * 2 else 4
        return
    captain = turn % 2
    word = words[votes[captain]]
    overlap = set(word).intersection(s["target"])
    new_letters = overlap.difference(s["found"])
    s["found"] = "".join(sorted(set(s["found"]) | overlap))
    who = "Вместе" if votes[0] == votes[1] else SEAT[captain]
    s["log"].append(
        f"{who} · {word} → {', '.join(sorted(overlap)) or 'нет совпадений'} (+{len(new_letters)})"
    )
    if s["rounds"] == 3 and len(s["found"]) < 3:
        s.update(result=4, last=f"Загадано слово {s['target']}.")


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?hint")
    letter = s["hints"][player]
    text = f"Буква {letter} точно есть в ответе. У напарника другая подсказка."
    choice = s["pending"][player]
    if choice is not None:
        text += f" Ваш выбор — {s['ballots'][s['rounds']][choice]}."
    return text


def view(s: State) -> View:
    done = "result" in s
    final = s["rounds"] == 3
    rows = []
    notes = [f"Тема «{s['theme']}» · собрано {len(s['found'])} из 5", *s["log"]]
    if done:
        notes.append(s["last"])
        phase = "Разгадка"
        if len(s["found"]) < 3:
            notes.append("Не хватило букв для победы.")
    else:
        rows = [
            [(w, str(i)) for i, w in enumerate(s["ballots"][s["rounds"]])],
            [("🔎 Моя буква", "?hint")],
        ]
        phase = "Финал" if final else f"Поиск {s['rounds'] + 1}/3"
        task = (
            "Вместе выберите правильный ответ."
            if final
            else f"Сверьте тайные буквы и выберите слово. При споре решает {SEAT[s['rounds'] % 2]}."
        )
        notes.append(prompt(s, task))
    letters = s["target"] if done else s["found"].ljust(5, "?")
    return View(
        "\n".join(notes),
        rows,
        [list(letters)],
        [
            s["theme"],
            phase,
            f"Буквы · {len(s['found'])}/5",
            "Ответ открыт" if done else prompt(s, "Нужно хотя бы 3"),
        ],
    )


GAME = Game(
    "fifth",
    "Пятая буква",
    "🔤",
    "coop",
    "Ищите общие буквы и вдвоём угадайте слово по теме.",
    "У каждого есть тайная буква. Обсудите подсказки. Трижды голосуйте за слово из трёх. "
    "При разногласии решает капитан, он меняется каждый ход. Откроются общие буквы выбранного "
    "слова и ответа в алфавитном порядке. За каждую новую букву +1. Для победы соберите минимум "
    "3 очка и в финале оба выберите загаданное слово. Все пять букв в нём разные.",
    new,
    view,
    play,
    secret,
)
