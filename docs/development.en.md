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

## Mirrors

Keep the original token in `BOT_TOKEN` so existing messages and invitations continue to work. A single bot needs no additional configuration.

1. Create a file outside Git with permissions `0600`. List only additional tokens, one per line. The first entry sets the public handle on the home screen. Do not repeat the original token.
2. Set `BOT_TOKENS_FILE` to the absolute path. In a container you can mount the file read-only at `/run/game-media/mirrors`. Check that the application can read it.
3. Restart the application once for the whole list. Check `/start` and inline search for each bot. Add a favourite with one bot and open the list with another. Send an invitation through each bot and make a move.

The [router](../app/delivery/mirrors.py) shares the queues. Update numbers are unique per bot. Each webhook has a separate secret on the same path. The bot that created a board edits it. Private messages and reminders come from the bot the player last used in a private chat. Tapping an old button in another bot reopens its home screen.

Mirrors receive and deliver updates in one process regardless of `GAME_SPLIT_MEDIA`. Each bot has its own Telegram file cache and optional media upload session. Let ongoing matches finish before retiring a mirror. Telegram only allows the original bot to edit its boards.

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

[Shared data](../app/locales/shared/) contains search terms, decks, words and sentence fragments. The engine assembles canonical Russian lines. The bot matches each visible line to a localized template. Check the matching templates when editing `composition.json`. In the standard layout, `wave`, `keys`, `clues`, `letters` and `fifth` share a vocabulary in the invitation language. Rematches keep `_lexicon`. Its absence selects the original Russian vocabulary. Changing the private card language leaves the puzzle intact.

```sh
uv run --frozen python -m pytest -q tests/test_locale*.py tests/test_admin_locale.py
```

<a id="delivery"></a>

## Delivery and load testing

In the [standard layout](playing.en.md#game-layout), one [editMessageText](https://core.telegram.org/bots/api#editmessagetext) call updates the board and controls. The [renderer](../app/play/mini.py) builds [Rich HTML](https://core.telegram.org/bots/api#rich-html-style). With MTProto enabled, the [uploader](../app/delivery/mini_covers.py) preloads 135 slim headers, one for each of the 45 games in each of the three languages. At startup the bot stages headers in pairs at least a second apart. Board updates run separately. Subsequent edits reuse a `file_id` keyed by `strip:<game>:<lang>`.

Invitations use slim covers. The 960 × 196 [panel](../app/play/mini_photo.py) shows both players and whose turn it is or who is ready. The 960 × 336 version adds useful details such as the position in Tic-Tac-Toe or surviving ships in Fleet Duel. On the second player’s turn the [board projection](../app/play/live.py) rotates the chess or checkers board along with its buttons. The engine and move log keep the original coordinates.

In eight games with live boards, the [board renderer](../app/graphics/mini_art.py) draws an overview from the public state of the match. At the end of Fleet Duel, the two shot maps form a [slideshow](https://core.telegram.org/bots/api#inputrichblockslideshow). If Telegram rejects it, the bot retries with a single map. Players can still use the buttons when images are unavailable. If Telegram also rejects rich formatting, the bot keeps the turn version and shows plain text with a keyboard.

Once connected to Telegram, the worker uploads at most two illustrations at a time, allowing 3 seconds per file. It retries missing files after 2 seconds and increases the delay on repeated failures. When Telegram rejects a cached file ID, the worker refreshes that illustration immediately. Classic turns retain their 500 ms upload limit.

An empty query returns the daily game, series, tournament, category picker and 45 unique games. The [buttons](../app/play/ui.py) pass a category tag in `switch_inline_query_current_chat`. [Search](../app/catalog.py) lists the same games as the corresponding private category. The full response uses 49 of [50 available slots](https://core.telegram.org/bots/api#answerinlinequery). Verify the four [icons](../app/art/modes/) with `node tools/inline_modes.cjs --check`. The [script](../tools/inline_modes.cjs) lists the dependencies.

[layouts.py](../app/play/layouts.py) applies the individual game choice in `profiles.layout_games` before the account default in `layout_mode`. The default is Auto, which consults `game_layout_defaults`. The built-in recommendations are Classic for chess and Standard for the other games. If `layout_mode` is unset, an earlier `classic_boards=true` choice is preserved.

The bot checks the host’s current settings when creating the invitation. Cached results and the old `mini` prefix cannot override the choice. Active games keep their layout. Classic games have no `_mini` field. New bot games and warm-ups also use the player’s preferences.

The [settings preview](../app/play/layout_preview.py) uses a separate position in `profiles.layout_preview`. Buttons are bound to the owner, message, preview ID and revision. They never create matches or record results. To change a recommendation, an admin opens **Settings → Game layout → Choose a game → Configure Auto for everyone**, selects a layout and confirms. The catalogue opens the same preview a few moves into the game. Saving a personal layout is only available from Settings.

Register one layout per game in [mini.py](../app/play/mini.py). [Page](../app/play/mini_page.py) builds both the embedded board and keyboard from the same actions. Show the turn, goal and result without requiring players to open the guide. Keep private details in personal replies. Check both layouts in all three languages with the [standard layout tests](../tests/test_mini.py) and [full matches](../tests/test_full_matches.py).

With automatic language selection, `profiles.settings_locale` keeps an open settings screen in the same language across devices. A new `/settings` command reads the client language again. All three languages share the [layout illustration](../app/art/mini/layout.jpg). Both examples fit in the middle half of the image, which stays visible on narrow screens in Telegram Web.

The invitation sets the shared board language. In either layout, at the start of a duel, `_card_locales` stores the language of each player’s private card. On a rematch, these languages follow the players as they switch seats. A manual language choice always takes priority.

Utility actions inside `tg-button` use the `m.` prefix. In a live test Telegram returned `!` as the literal string `&#33;` in the button data. The [update handler](../app/delivery/updates.py) recognizes both forms before processing the move. When adding buttons, compare the submitted `callback_data` with the Telegram response and test taps from both accounts.

In webhook mode, the main process accepts moves and updates buttons while a separate process sends boards and private cards. Players can make a move before the image finishes loading. Pending PostgreSQL jobs survive restarts.

Use an isolated test environment for the benchmark.

```sh
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook10/0/1 hookcatalog/250/1
```

The first scenario warms up the handlers. The second plays one move in each game. Compare `buttons_ms` with the delivered board and private card timings in `photo_all_ms` and `private_all_ms`. Check how many versions actually arrived.

## Administration and artwork

Use `/admin` only in a private chat. `BOT_ADMIN_IDS` takes a comma-separated list of numeric Telegram IDs. Keep access settings outside Git. The [administration modules](../app/management/) handle the administrative interface. See the [artwork notes in Russian](../app/art/README.md) for source files and layout checks.

Use **Players** to look up a name, @username, ID, language, date, game record or setting. After the tag, try `news on`, `blocked=true` or several words. The dashboard, daily reset and week boundaries use Moscow time. Two admins can use **Test matching** to join a separate tic-tac-toe queue.

`bot_users.username` stores the latest username supplied by Telegram. The next interaction with any mirror updates or clears it. Admins can search by part of a username with or without @, ignoring case. Shared boards omit usernames. Account actions use the Telegram ID.

[Private search](../app/play/picker.py) is limited to the conversation with the bot itself. Results are personal and uncached. `panel_picks` stores one-use routes for ten minutes, bound to the requesting user and dashboard revision. This table excludes search text. `profiles.trail` keeps up to 12 steps for Back. Panels use Rich Messages and fall back to photos with captions.

<a id="data"></a>

## Data and privacy

Telegram provides user IDs, names, button presses and inline queries, including partial text while typing. Both players see the shared board and display names. Keep private hands, codes and clues out of shared messages.

Final records include player IDs, the game, time, result and move count. Private drafts, hidden cards and move text are excluded from the result record. Expired games and invitations are cleaned up every 30 minutes. Delivery deduplication IDs expire after 48 hours.

[Telegram inline mode](https://core.telegram.org/bots/inline) · [Project license](../LICENSE) · [Detailed technical notes in Russian](development.md)
