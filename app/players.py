"""Stable public identities. Engines keep anonymous seat markers and private state."""

import random
from dataclasses import dataclass

from app import locales as loc
from app.locales import t, tr
from app.model import View

ANIMALS = {
    "bear": ("🐻", "Медведь"),
    "fox": ("🦊", "Лиса"),
    "frog": ("🐸", "Лягушка"),
    "cat": ("🐱", "Кот"),
    "panda": ("🐼", "Панда"),
    "bird": ("🐥", "Цыплёнок"),
    "tiger": ("🐯", "Тигр"),
    "bunny": ("🐰", "Заяц"),
    "koala": ("🐨", "Коала"),
    "dog": ("🐶", "Пёс"),
    "lion": ("🦁", "Лев"),
    "mouse": ("🐭", "Мышка"),
}

# Only explicitly selected prizes can be used as a player's identity. Keep the
# ordinary pool separate so a random draw cannot bypass a collection lock.
_PRIZES = {
    "owl": ("🦉", "Сова", "Owl", "猫头鹰"),
    "wolf": ("🐺", "Волк", "Wolf", "狼"),
    "dolphin": ("🐬", "Дельфин", "Dolphin", "海豚"),
    "dino": ("🦖", "Динозавр", "Dinosaur", "恐龙"),
    "octopus": ("🐙", "Осьминог", "Octopus", "章鱼"),
    "unicorn": ("🦄", "Единорог", "Unicorn", "独角兽"),
}
RARE_ANIMALS = {key: item[:2] for key, item in _PRIZES.items()}
ALL_ANIMALS = ANIMALS | RARE_ANIMALS


def animal_label(key):
    if key in _PRIZES:
        icon, ru, en, zh = _PRIZES[key]
        return f"{icon} {tr(ru, en, zh)}"
    if key in ANIMALS:
        icon, name = ANIMALS[key]
        return f"{icon} {t(name)}"
    return t("🎲 Случайный зверёк")


async def assign(conn, users):
    """Reserve both preferences before drawing. The inviter wins a tie."""
    prefs = dict(
        await conn.fetch(
            "SELECT uid,animal FROM profiles WHERE uid=ANY($1::bigint[]) AND animal IS NOT NULL", users
        )
    )
    chosen = [prefs.get(uid) for uid in users]
    if chosen[0] == chosen[1]:
        chosen[1] = None
    options = [key for key in ANIMALS if key not in chosen]
    random.shuffle(options)
    return [key if key in ALL_ANIMALS else options.pop() for key in chosen]


def animal_keys(m):
    keys = m["state"].get("_animals")
    if keys and len(keys) == 2 and keys[0] != keys[1] and all(k in ALL_ANIMALS for k in keys):
        return keys
    # Old cards have no snapshot. Use a frozen pool and the card ID, never its version.
    pool = ("bear", "fox", "frog", "cat", "panda", "bird", "tiger", "bunny")
    return random.Random(m["id"]).sample(pool, 2)


def public_rules(rules):
    # The catalogue and invitation precede the draw.
    if loc.language() != "ru":
        return rules.replace("①", tr("первый", "Player A", "甲方")).replace(
            "②", tr("второй", "Player B", "乙方")
        )
    if rules.startswith("①"):
        rules = "Первый" + rules[1:]
    return (
        rules.replace("у ①", "у первого")
        .replace("У ①", "У первого")
        .replace("у ②", "у второго")
        .replace("курса ①", "курса первому")
        .replace("①", "первый")
        .replace("②", "второй")
        .replace(". первый", ". Первый")
        .replace(". второй", ". Второй")
    )


@dataclass(frozen=True)
class Players:
    names: list[str]
    icons: tuple[str, str]

    @classmethod
    def of(cls, m):
        names = m["names"]
        users = m.get("users", [1, 2])
        if 0 in users:
            names = [t("Бот") if uid == 0 else name for uid, name in zip(users, names)]
        host = m["state"].get("_host", users[0])
        party = m["state"].get("_contest", {}).get("kind") == "party"
        if not party and host in users and names[0].casefold() == names[1].casefold():
            names = [
                name + (t(" · автор") if users[i] == host else t(" · гость"))
                for i, name in enumerate(names)
            ]
        a, b = animal_keys(m)
        return cls(names, (ALL_ANIMALS[a][0], ALL_ANIMALS[b][0]))

    def label(self, i):
        return f"{self.icons[i]} {self.names[i]}"

    def translate(self, text):
        return str(text).replace("①", self.icons[0]).replace("②", self.icons[1]).replace(" — ", " · ")

    def decorate(self, view):
        # Never substitute user names or callback data, only text from a public View.
        return View(
            self.translate(view.status),
            [[(self.translate(title), action) for title, action in row] for row in view.rows],
            [[self.translate(token) for token in row] for row in view.grid],
            [self.translate(line) for line in view.lines],
            view.coords,
        )

    def headline(self, state, private=False):
        if "turn" in state:
            turn = state["turn"]
            if private and turn == 0:
                return t("{} Ваш ход", self.icons[0])
            return t("Сейчас ходит {}", self.label(turn))
        ready = state["pending"]
        if any(v is not None for v in ready):
            return t("Сейчас выбирает {}", self.label(ready.index(None)))
        if private:
            return t("{} Ваш выбор", self.icons[0])
        return t("🔒 Оба выбирают тайно")

    def personal(self, state, seat):
        identity = t("Вы ") + self.label(seat)
        if "result" in state:
            now = t("Партия завершена.")
        elif "turn" in state:
            if state["turn"] == seat:
                now = t("Сейчас ваш ход.")
            else:
                now = self.headline(state) + "."
        elif state["pending"][seat] is not None:
            now = t("Ваш выбор принят. Выбирает {}.", self.label(1 - seat))
        else:
            now = t("Сделайте свой выбор.")
        return f"{identity}\n{now}"
