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

[Runtime](../app/delivery/telegram.py) owns the queues for one bot instance. [Updates](../app/delivery/updates.py) orders and commits actions. [Replies](../app/delivery/replies.py) sends private feedback. [Shared boards](../app/delivery/inline_board.py) and [private cards](../app/delivery/panels.py) update independently. [Outbox](../app/delivery/outbox.py) handles retries and job completion.

## Languages

Use the same keys in [Russian](../app/locales/ru/), [English](../app/locales/en/) and [Simplified Chinese](../app/locales/zh/). Add each message to all three JSON files, preserve placeholders and refer to the key with `msg("ui.host")`. Restart the local test process to reload cached files.

- `games.json` holds titles, summaries, rules and move examples by game code.
- `ui.json`, `play.json` and `pets.json` cover menus and personal cards. Club, command and admin copy lives in `club.json`, `commands.json` and `admin.json`. The admin panel follows the operator’s profile language.
- `boards.json`, `duels.json`, `tactics.json`, `facts.json` and `clues.json` cover game messages and hints.

[Shared data](../app/locales/shared/) contains search terms, decks, words and sentence fragments. The engine assembles canonical Russian lines. The bot matches each visible line to a localized template. Check the matching templates when editing `composition.json`. Puzzle answers and Russian letters stay the same for both players regardless of language.

```sh
uv run --frozen python -m pytest -q tests/test_locale*.py tests/test_admin_locale.py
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
