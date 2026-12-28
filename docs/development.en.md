[Русский](development.md) · **English** · [简体中文](development.zh-CN.md)

[Igrushek.net](../README.en.md) · [Playing guide](playing.en.md) · [Catalog](../CATALOG.en.md)

# Developer guide

## Local checks

Use Python 3.15, uv, a dedicated test bot and a blank PostgreSQL database with its own role. Follow the [local setup](../README.en.md#run-locally). Keep tokens in a local `.env` with mode 0600. For SQL tests, provide another database via `TEST_DATABASE_URL` and allow the test role to create schemas.

```sh
uv sync --locked
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m pytest -q
```

## Code map

- [Games](../app/games/) implement rules and state transitions. [The registry](../app/catalog.py) connects games, search and training opponents. Update all three catalogs when the registry changes.
- [Play](../app/play/) coordinates turns, private views and rematches. [Club](../app/club/) handles longer sessions. Check both players’ perspectives before shipping changes to hidden information.
- [Graphics](../app/graphics/) renders boards with [bundled artwork](../app/art/). The [delivery layer](../app/delivery/) handles Telegram requests and queues. [PostgreSQL](../app/schema.sql) stores game state and pending jobs.

## Languages

Russian is the source language. English and Simplified Chinese resources live in [en](../app/locales/en/) and [zh](../app/locales/zh/). Edit `games.json` for catalog copy, `ui.json` for shared messages and [Russian examples](../app/locales/ru/examples.json) for move examples. Preserve placeholders and button meaning. The process caches resources, so restart the local test instance after editing.

```sh
uv run --frozen python -m pytest -q tests/test_locale*.py
```

<a id="delivery"></a>

## Delivery and load testing

In webhook mode, the main process accepts moves and updates buttons while a separate process sends boards and private cards. Players can make a move before the image finishes loading. Pending PostgreSQL jobs survive restarts.

Use an isolated test environment for the benchmark.

```sh
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook10/0/1 hookcatalog/250/1
```

The first scenario warms up the handlers. The second plays one move in each game. Compare `buttons_ms` with the delivered board and private card timings in `photo_all_ms` and `private_all_ms`. Check how many versions actually arrived.

## Administration and artwork

Use `/admin` only in a private chat. `BOT_ADMIN_IDS` takes a comma-separated list of numeric Telegram IDs. Keep access settings outside Git. The [administration modules](../app/management/) handle the administrative interface. See the [artwork notes in Russian](../app/art/README.md) for source files and layout checks.

<a id="data"></a>

## Data and privacy

Telegram provides user IDs, names, button presses and inline queries, including partial text while typing. Both players see the shared board and display names. Keep private hands, codes and clues out of shared messages.

Final records include player IDs, the game, time, result and move count. Private drafts, hidden cards and move text are excluded from the result record. Expired games and invitations are cleaned up every 30 minutes. Delivery deduplication IDs expire after 48 hours.

[Telegram inline mode](https://core.telegram.org/bots/inline) · [Project license](../LICENSE) · [Detailed technical notes in Russian](development.md)
