"""Pure two-seat engines. State and actions are independent of Telegram."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

State = dict
Rows = list[
    list[tuple[str, str]]
]  # (short text, action) -> callback. '-' = noop, 'input' = open inline input


class Invalid(ValueError):
    """Player-facing Russian message for invalid action; no state committed."""


@dataclass
class View:
    status: str  # short public status, no HTML; refer to sides as ① and ②
    rows: Rows = field(default_factory=list)  # <=8 per row, <= 80 total. No secrets.
    grid: list[list[str]] = field(default_factory=list)  # public banner cells. empty string = empty
    lines: list[str] = field(default_factory=list)  # 1-4 lines public live banner stats or prompts
    coords: Literal["ru", "chess"] | None = None  # optional board axes, А1 at top or a1 at bottom


@dataclass(frozen=True)
class Game:
    key: str  # unique lowercase latin up to 10 letters
    title: str  # Russian no emoji
    icon: str  # emoji
    category: str  # board, duel, coop, word
    summary: str  # one line, <=70 chars
    rules: str  # plain Russian, <=450 chars
    new: Callable[[], State]  # JSON (no tuple or int keys)
    view: Callable[[State], View]  # pure
    play: Callable[[State, int, str], None]  # mutate, player 0/1, Invalid on error
    secret: Callable[[State, int, str], str] | None = (
        None  # non-mutating personal alert for action beginning '?', <=190 chars
    )
    # State reserved: state['result'] only when finished: 0/1 winner, 2 draw, 3 coop win, 4 coop loss.
    # Optional state['turn']=0/1 (UI may display). Engine enforces it. Actions ASCII <=20 bytes.
    # For free text moves: row [('Ввести слово','input')], play(...,'text:'+word).
    # Use plain Cyrillic, digits, common emoji for grid/lines. No Telegram/DB imports.

    @property
    def cooperative(self):
        # The word shelf also contains games where the two players win together.
        return self.category == "coop" or self.key in ("keys", "clues")


@dataclass(frozen=True)
class Record:
    played: int
    wins: int
    draws: int = 0

    @property
    def losses(self):
        return self.played - self.wins - self.draws

    @property
    def rate(self):
        return round(100 * self.wins / self.played) if self.played else 0
