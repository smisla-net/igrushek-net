"""Export the game bot's small lookup table from the studio's published Telegram registry."""

import argparse
import json
from pathlib import Path


def export(source: Path, target: Path) -> None:
    raw = json.loads(source.read_text(encoding="utf-8"))
    games = {name: game["key"] for name, game in raw["games"].items()}
    icons = {}
    # Separate keys retain the provenance of each ID. Do not include service,
    # alphabet or individual mosaic fragments. UI takes precedence for ambiguous glyphs.
    seen = set()
    for pack, role in (("ui", "game"), ("emoji", "reaction")):
        for key, entry in raw["items"].items():
            if entry["pack"] != pack or entry["role"] != role:
                continue
            glyph = entry["glyph"]
            if glyph in seen:
                continue
            seen.add(glyph)
            ident = entry["custom_emoji_id"]
            if not isinstance(ident, str) or not ident.isdecimal():
                raise ValueError(f"Expected a string ID for {key}")
            icons[key] = [ident, glyph, entry["emoji"], *entry["aliases"]]
    if missing := set(games.values()) - icons.keys():
        raise ValueError(f"Missing game icons: {sorted(missing)}")
    # Keep one entry per line to make future ID updates easy to review.
    rows = [
        f'    "{key}": ' + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        for key, data in icons.items()
    ]
    target.write_text(
        '{\n  "games": ' + json.dumps(games) + ',\n  "icons": {\n' + ",\n".join(rows) + "\n  }\n}\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path, help="Path to the published telegram-emoji.json")
    args = parser.parse_args()
    export(args.registry, Path(__file__).resolve().parents[1] / "app" / "studio_emoji.json")
