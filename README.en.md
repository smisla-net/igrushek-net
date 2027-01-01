<p align="center">
  <a href="https://t.me/igrushek_net_bot"><img src="docs/assets/cover.en.svg" width="100%" alt="Igrushek.net · 45 games for two"></a>
</p>

<p align="center">
  <a href="https://smisla.net/"><img src="docs/assets/smisla-mark.svg" width="22" height="22" align="top" alt="">&nbsp;<strong>smisla.net</strong></a><br>
  <a href="README.md">Русский</a> &nbsp;·&nbsp; <strong>English</strong> &nbsp;·&nbsp; <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/smisla-net/igrushek-net/releases"><img src="https://img.shields.io/github/v/release/smisla-net/igrushek-net?style=flat&amp;label=release&amp;labelColor=242423&amp;color=c52f12" alt="GitHub releases"></a>
  <a href="https://t.me/igrushek_net_bot"><img src="https://img.shields.io/badge/Telegram-45%20games-c52f12?style=flat&amp;labelColor=242423" alt="45 two-player games"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/code-GPL--3.0--or--later-c52f12?style=flat&amp;labelColor=242423" alt="Code license GPL-3.0-or-later"></a>
</p>

<p align="center">
  <strong><a href="https://t.me/igrushek_net_bot">🎮&nbsp;Play</a></strong> &nbsp;·&nbsp; <a href="CATALOG.en.md">📚&nbsp;45&nbsp;games</a>
</p>

# Igrushek.net

Play a game with a friend right in your Telegram chat. The board and score update in a single message. Neither of you needs to open the bot first.

[How to play](docs/playing.en.md) · [Game layout](docs/playing.en.md#game-layout)

[Project page](https://smisla.net/en/projects/igrushek/) · [Rules and examples for all 45 games](docs/games.en.md) · [All measurements](docs/benchmarks.en.md)

> **600 simulated players · 100 moves/s**<br>
> In a one-minute run, 95% of button updates took **245 ms** or less. Images took longer. [Why we time them separately](#performance).

## Three ways into the code

Built by [paracosm17](https://github.com/paracosm17) at [smisla.net](https://smisla.net/).

- **Two maps, one boat.** In [Two Radio Operators](docs/games.en.md#radio) one player sees mines and the other sees currents. The [generator](app/games/tactics/radio.py) rejects unsolvable maps. At each step it keeps only the best battery level for each reachable cell. An [independent solver](tests/test_full_matches.py) finds a route and plays it through the actual game buttons.
- **What happens when a move arrives twice?** Telegram can retry an event if a response gets lost. The [handler](app/delivery/updates.py) acknowledges a move after the transaction commits. [PostgreSQL tests](tests/test_webhook.py) exercise retries, failed writes and concurrent turns.
- **Private clues in a shared chat.** A [personal card](app/play/personal.py) shows a player their own fleet or code. [Tests](tests/test_personal.py) change the opponent’s secrets and verify that the player’s card stays identical.

📖 [Why is my friend still seeing the old board?](https://smisla.net/en/blog/igrushek-45/) · [Two radios, one boat and a reason to talk](https://smisla.net/en/blog/two-radios/)

## Your first game

1. In a chat with a friend, type `@igrushek_net_bot fleet`.
2. Pick **Fleet Duel** from the results. Your friend taps **Join**.
3. Tap **Fire a shot** and pick a dot. A hit earns another shot. Tap **⚓ Fleet** to see your own ships in private.

Copy `@igrushek_net_bot` from the start screen and paste it in a chat. Three red icons mark the daily game, series and tournament. Tap the dark **Choose a category** card to post filters in the chat. **All games** opens just the 45 games with descriptions.

🤖 Tap **Play a bot** in the [bot chat](https://t.me/igrushek_net_bot). Choose a category or **All games**, then select one of the 34 games in Telegram search. Practice does not affect your stats.

👀 Open **Games**, pick any of the 45 games and tap **Preview game**. Play either side and switch between **Standard** and **Classic** without losing the position. Previews never affect your stats.

🎛️ Save a layout for each game under **Settings → Game layout → Choose a game → Compare layouts**.

## Pick a game

| In the mood for | Try |
| --- | --- |
| Planning a few moves ahead | [Chess and other board games](CATALOG.en.md#boards) |
| Cracking your opponent’s code | [Three Digits and other duels](CATALOG.en.md#duels) |
| Solving a puzzle together | [Two Radio Operators and other co-op games](CATALOG.en.md#coop) |
| Guessing a word | [Two Keys and other word games](CATALOG.en.md#words) |

[Daily game, series and tournaments](docs/playing.en.md#club) · [Private cards](docs/playing.en.md#cards) · [Languages and notifications](docs/playing.en.md#languages)

<a id="performance"></a>

## How we sped up play

Players sometimes had to wait for a board image before making their next move. The [webhook handler](app/delivery/updates.py) now commits the move and its delivery job in one PostgreSQL transaction. [Buttons](app/delivery/turn_queue.py) update immediately while a [separate process](app/delivery/media_worker.py) sends the board and private cards.

### Pre-release rerun

We ran both scenarios again. In the minute-long run all 6,000 button updates arrived within one second. Only 5,247 of 6,000 boards did. That gap is why players can act while a picture is still in flight.

| p95, ms | 3 seconds | 60 seconds |
| :--- | ---: | ---: |
| Buttons | 283 | 245 |
| Shared board | 4,220 | 1,630 |
| Private card | 4,816 | 1,478 |

[Run data](docs/data/release.json) · [Setup, limits and all measurement series](docs/benchmarks.en.md)

### Earlier benchmark with 600 players


300 pairs made one move each across five games. In both runs we capped the app at 1.5 CPU cores and sent 100 moves/s for 3 seconds. The benchmark ran the real webhook, PostgreSQL and Pillow. A [test client](tools/load_games.py) simulated Telegram responses.

| p95, ms | Before | After | Δ |
| :--- | ---: | ---: | ---: |
| Buttons | 231 | **208** | −10% |
| Shared board | 3,243 | **785** | −76% |
| Private card | 3,890 | **846** | −78% |

p95 is the time by which 95% of updates finished.

Between runs we [cached rendered glyphs](app/graphics/brand.py) and [batched recipient checks](app/db.py) in PostgreSQL. Boards delivered within one second went from **22 of 300** to **300 of 300**.

**One-minute run.** In a separate test, 300 pairs played 20 moves each in Gomoku. At 100 moves/s, all 6,000 button updates, 6,000 boards and 12,000 private cards arrived within one second. The p95 was **246 ms** for buttons, **626 ms** for boards and **462 ms** for cards.

### When the player sees the board

The bot [uploads the board via MTProto](app/delivery/telegram_upload.py) and replaces the photo using its `file_id`. Telegram can acknowledge the edit well before the photo appears. We used two Telegram Web accounts to measure the time from a click to the opponent seeing the new board. We then [reduced the JPEG size](app/graphics/brand.py) and repeated the test.

| Median, ms | Before | After |
| :--- | ---: | ---: |
| First frame | 3,247 | **1,930.5** |
| Full board | 3,459 | **2,151.5** |

We measured 21 moves before the change and 18 after. The first frame appeared **1.32 seconds earlier** at the median. Players can use the buttons while the image loads.

<details>
<summary><b>Telegram measurements across all 45 games and how to run the benchmark</b></summary>

Two accounts played each game once, in sequence. [Bot monitoring](app/delivery/latency.py) included queue time and the wait for the Telegram API to acknowledge each update. Device download time is excluded.

| Channel, ms | p50 | p95 | Within 1 s |
| :--- | ---: | ---: | ---: |
| Buttons | 130 | 230 | 770 / 771 |
| Shared board | 460 | 700 | 763 / 769 |
| Private card | 270 | 520 | 1,429 / 1,433 |

**Reproduce the load.** The first scenario sends one move per pair. The second runs Gomoku for one minute. Timings run from the scheduled click to the simulated response. The benchmark excludes client networks and Telegram rate limits.

```sh
docker pull postgres:18.7-bookworm
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook600/10/1 hooklong600/10/1
```

Compare `buttons_ms`, `photo_all_ms` and `private_all_ms` alongside the number of versions delivered. These measurements span several development builds. CPU contention affects the results. [Benchmark setup](docs/development.en.md#delivery).

</details>

## Run locally

You’ll need Python 3.15, uv, PostgreSQL, the [fonts listed in the Dockerfile](Dockerfile) and a separate Telegram bot for testing.

```sh
uv sync --locked
cp -n .env.example .env
chmod 600 .env
```

Set `BOT_TOKEN` to the test bot’s token, `DATABASE_URL` to an empty database and `MEDIA_BASE_URL` to an HTTPS address Telegram can reach. Keep the bot in `polling` mode and expose only the `/media/` path.

```sh
uv run --frozen python -m app
```

One process can serve multiple bots. Players keep their settings, matches and scores across them. For a second bot, set `BOT_TOKENS_FILE` to a private token file. [Connect mirrors](docs/development.en.md#mirrors).

### Checks

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m tools.game_guide --check
uv run --frozen python -m tools.measurements
uv run --frozen python -m pytest -q
```

For SQL tests, set the environment variable `TEST_DATABASE_URL` to a separate test database. The test role must be able to create schemas. Without this variable, SQL tests are skipped.

## Code map

- **Gameplay** · [Rules](app/games/) · [Catalog](app/catalog.py) · [Turns and private cards](app/play/) · [Club](app/club/)
- **Presentation** · [Rendering](app/graphics/) · [Artwork](app/art/) · [Translations](app/locales/)
- **Service** · [Telegram and queues](app/delivery/) · [Administration](app/management/) · [Database](app/schema.sql)
- **Checks** · [Tests](tests/) · [Tools](tools/) · [Load testing](docs/development.en.md#delivery)

[Developer guide](docs/development.en.md) · [Deployment and recovery in Russian](ops/README.md) · [Data the bot stores](docs/development.en.md#data)

## License

The original bot code is licensed under the [GNU GPL version 3 or any later version](LICENSE) (GPL-3.0-or-later). You may modify, distribute and use the code commercially under the GPL.

[Brand assets, illustrations and separate game content](ASSETS.txt) retain their previous terms. Replace these materials or obtain permission before using them in a public bot. [Rights and third-party notices](NOTICE.md#en) · [Terms for release 0.1.0](https://github.com/smisla-net/igrushek-net/blob/v0.1.0/LICENSE)
