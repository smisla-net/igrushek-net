"""Generate localized, linkable rules from the same functions used by Telegram."""

import argparse
import re
from pathlib import Path

from app import locales
from app.catalog import GAMES, TRAIN

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = {"ru": ("", "Русский"), "en": (".en", "English"), "zh": (".zh-CN", "简体中文")}
COPY = {
    "ru": ("Правила и примеры ходов", "Каталог", "Пример", "Код игры", "Да", "Нет"),
    "en": ("Rules and example moves", "Catalog", "Example", "Implementation", "Yes", "No"),
    "zh": ("游戏规则与操作示例", "游戏目录", "示例", "实现代码", "是", "否"),
}


def pages(lang):
    suffix, _ = LANGUAGES[lang]
    heading, back, example, source, yes, no = COPY[lang]
    nav = " · ".join(
        f"**{label}**" if code == lang else f"[{label}](games{ext}.md)"
        for code, (ext, label) in LANGUAGES.items()
    )
    catalog = ROOT / f"CATALOG{suffix}.md"
    guide = ROOT / f"docs/games{suffix}.md"
    sections = [nav, f"# {heading}", f"[← {back}](../{catalog.name})"]
    rows = []
    seen = set()
    with locales.using(lang):
        for line in catalog.read_text(encoding="utf-8").splitlines():
            match = re.search(r"\| `(\w+)` \|", line)
            if not match:
                rows.append(line)
                continue
            key = match[1]
            if key in seen:
                raise ValueError(key)
            seen.add(key)
            game = GAMES[key]
            title = locales.title(game)
            module = game.play.__module__.replace(".", "/") + ".py"
            label = f"{game.icon} [**{title}**](docs/{guide.name}#{key})"
            rows.append(f"{label} | `{key}` | {locales.summary(game)} | {yes if key in TRAIN else no}")
            sections.extend(
                [
                    f'<a id="{key}"></a>',
                    f"## {game.icon} {title}",
                    locales.rules(game),
                    f"> **{example}** · " + locales.example(key).replace("\n", "\n> "),
                    f"`@krestikinolikigamebot {key}` · [{source}](../{module}) · [↑ {back}](../{catalog.name})",
                ]
            )
    if seen != GAMES.keys():
        raise ValueError(seen ^ GAMES.keys())
    return {catalog: "\n".join(rows) + "\n", guide: "\n\n".join(sections) + "\n"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for code in LANGUAGES:
        for path, content in pages(code).items():
            if args.check:
                if not path.exists() or path.read_text(encoding="utf-8") != content:
                    raise SystemExit(path.name)
            else:
                path.write_text(content, encoding="utf-8")
