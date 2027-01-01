"""Stable public identities. Engines keep anonymous seat markers and private state."""

import random
from dataclasses import dataclass

from app import locales as loc
from app.locales import msg, t
from app.locales.resources import read, source
from app.model import View

ANIMALS = {
    "bear": ("🐻", source("ui.bear")),
    "fox": ("🦊", source("ui.fox")),
    "frog": ("🐸", source("ui.frog")),
    "cat": ("🐱", source("ui.cat")),
    "panda": ("🐼", source("ui.panda")),
    "bird": ("🐥", source("ui.chick")),
    "tiger": ("🐯", source("ui.tiger")),
    "bunny": ("🐰", source("ui.rabbit")),
    "koala": ("🐨", source("ui.koala")),
    "dog": ("🐶", source("ui.dog")),
    "lion": ("🦁", source("ui.lion")),
    "mouse": ("🐭", source("ui.mouse")),
}

# Only explicitly selected prizes can be used as a player's identity. Keep the
# ordinary pool separate so a random draw cannot bypass a collection lock.
_PRIZES = {
    "owl": ("🦉", source("pets.owl")),
    "wolf": ("🐺", source("pets.wolf")),
    "dolphin": ("🐬", source("pets.dolphin")),
    "dino": ("🦖", source("pets.dino")),
    "octopus": ("🐙", source("pets.octopus")),
    "unicorn": ("🦄", source("pets.unicorn")),
}
RARE_ANIMALS = {key: item[:2] for key, item in _PRIZES.items()}
ALL_ANIMALS = ANIMALS | RARE_ANIMALS


def animal_label(key):
    if key in _PRIZES:
        icon, _ = _PRIZES[key]
        return f"{icon} {msg('pets.' + key)}"
    if key in ANIMALS:
        icon, name = ANIMALS[key]
        return f"{icon} {t(name)}"
    return msg("ui.random_animal")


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
        return rules.replace("①", msg("play.player_a")).replace("②", msg("play.player_b"))
    grammar = read("shared", "rules")
    if rules.startswith("①"):
        rules = grammar["initial"] + rules[1:]
    for pattern, replacement in grammar["replacements"]:
        rules = rules.replace(pattern, replacement)
    return rules


@dataclass(frozen=True)
class Players:
    names: list[str]
    icons: tuple[str, str]

    @classmethod
    def of(cls, m):
        names = m["names"]
        users = m.get("users", [1, 2])
        if 0 in users:
            names = [msg("ui.bot") if uid == 0 else name for uid, name in zip(users, names)]
        host = m["state"].get("_host", users[0])
        party = m["state"].get("_contest", {}).get("kind") == "party"
        if not party and host in users and names[0].casefold() == names[1].casefold():
            names = [
                name + (msg("ui.host") if users[i] == host else msg("ui.guest"))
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
                return msg("ui.your_turn_2", self.icons[0])
            return msg("ui.next_up", self.label(turn))
        ready = state["pending"]
        if any(v is not None for v in ready):
            return msg("ui.choosing_2", self.label(ready.index(None)))
        if private:
            return msg("ui.your_choice_2", self.icons[0])
        return msg("ui.both_choose_in_secret")

    def personal(self, state, seat):
        identity = msg("ui.you_4") + self.label(seat)
        if "result" in state:
            now = msg("ui.game_over_2")
        elif "turn" in state:
            if state["turn"] == seat:
                now = msg("ui.your_turn_now")
            else:
                now = msg("ui.opponent_turn_now", self.label(state["turn"]))
        elif state["pending"][seat] is not None:
            now = msg("ui.choice_saved_waiting_for", self.label(1 - seat))
        else:
            now = msg("ui.make_your_choice_2")
        return f"{identity}\n{now}"
