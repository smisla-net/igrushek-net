"""Recompute the client medians and check the recorded delivery counts offline."""

import csv
import json
from pathlib import Path
from statistics import median

DATA = Path(__file__).resolve().parents[1] / "docs" / "data"


def rows(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    actions = rows("actions.csv")
    assert len({row["game"] for row in actions}) == len(actions) == 45
    totals = {key: sum(int(row[key]) for row in actions) for key in actions[0] if key != "game"}
    assert sum(totals.values()) == 922
    print("actions", totals)

    frames = rows("telegram-web-frames.csv")
    for phase in ("base", "compact"):
        samples = [row for row in frames if row["phase"] == phase]
        values = {
            key: median(int(row[key]) for row in samples)
            for key in ("first_visible_ms", "full_visible_ms")
        }
        print(phase, len(samples), values)

    for run in json.loads((DATA / "release.json").read_text(encoding="utf-8")):
        n = run["applied"]
        assert n == (6000 if run["long_game"] else 300)
        assert run["photo_frames"] == n and run["private_frames"] == 2 * n
        for metric, count, total in (
            ("buttons_ms", "within_second", n),
            ("photo_all_ms", "photo_within_second", n),
            ("private_all_ms", "private_within_second", n * 2),
        ):
            assert 0 <= run[count] <= total
            print(metric, "p95", run[metric]["95"], "le_1000", run[count], "/", total)


if __name__ == "__main__":
    main()
