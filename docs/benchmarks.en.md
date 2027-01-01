[Русский](benchmarks.md) · **English** · [简体中文](benchmarks.zh-CN.md)

# Latency measurements

[← README](../README.en.md) · [CSV / JSON](data/)

## What does each test measure?

**Can the next player move?** The [load generator](../tools/load_games.py) times each event from its scheduled tap to a simulated Telegram response. Controls, shared boards and private cards update independently. Board and card timings cover all delivered versions, including deferred frames.

**Has Telegram accepted the edit?** The bot stops its timer at the API response. The URL test recorded 42 successful board updates out of 45 and the direct upload test recorded all 45. Medians were 648 and 493 ms. The first median excludes a failed download that took roughly 8.4 seconds.

**Has the other player seen the move?** We compared two JPEG sizes in Telegram Web. Median click-to-first-frame time was 3,247 ms across 21 moves and 1,930.5 ms across 18 moves. The corresponding full-board medians were 3,459 and 2,151.5 ms. Small browser samples depend on network conditions and cannot predict phone latency.

## Pre-release rerun

Both scenarios use 300 pairs at 100 moves/s. Each pair makes one move in one of five games in the first run, then 20 moves in Gomoku in the second run. The webhook, Pillow renderer and database are real. The app has a 1.5 CPU and 768 MiB limit. PostgreSQL 18.7 has a separate one-CPU limit. Other host workloads were uncontrolled.

| | p95 · 3 s | Within 1 s | p95 · 60 s | Within 1 s |
| :--- | ---: | ---: | ---: | ---: |
| Buttons | 283 ms | 300/300 | 245 ms | 6000/6000 |
| Board | 4220 ms | 4/300 | 1630 ms | 5247/6000 |
| Card | 4816 ms | 68/600 | 1478 ms | 11016/12000 |

The p95 is the time by which 95% of events have finished. Controls stayed responsive in both runs. Rendering sometimes fell behind. These runs do not support a controlled comparison with the [earlier optimizations](../README.en.md#performance). Historical series used different workloads and some survive only as aggregates.

## How to reproduce

The first two commands run without Telegram or a database. They check the catalog, recompute frame medians and verify delivery counts. A fresh load test requires Docker and local images. The runner creates a temporary database and removes it on exit.

```sh
uv run --frozen python -m tools.game_guide --check
uv run --frozen python -m tools.measurements

docker pull postgres:18.7-bookworm
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook600/10/1 hooklong600/10/1
```

## Data index

The [dataset](data/) retains game codes, test-local ordinals, measurements and labels for each series. Times are in milliseconds unless marked otherwise. Blank cells mean unavailable. Different files can cover the same events, so avoid summing across them.

- [release.json](data/release.json) — Both release runs with percentiles, load and delivery counts
- [observations.csv](data/observations.csv) — Independent observation windows. In photo_a and photo_b, with_image is a subset of public
- [actions.csv](data/actions.csv) · [matches.csv](data/matches.csv) — 45 completed games and 922 verified taps. A separate set contains 749 observations across 49 matches including four repeats
- [telegram-web-frames.csv](data/telegram-web-frames.csv) — 39 click-to-image observations across two JPEG sizes
- [warmup.csv](data/warmup.csv) · [web-samples.csv](data/web-samples.csv) — 45-game practice, search and short matches. A flag marks practice waits over 7 s
- [games-load.csv](data/games-load.csv) · [games-catalog.csv](data/games-catalog.csv) · [games-web.csv](data/games-web.csv) — General load, game switching and browser rendering
- [buttons-load.csv](data/buttons-load.csv) · [buttons-catalog.csv](data/buttons-catalog.csv) · [buttons-web.csv](data/buttons-web.csv) — Button and caption delivery
- [render-load.csv](data/render-load.csv) · [render-catalog.csv](data/render-catalog.csv) · [render-web.csv](data/render-web.csv) — Image preparation and rendering
- [queue-load.csv](data/queue-load.csv) · [queue-web.csv](data/queue-web.csv) — Turn queue
- [webhook-load.csv](data/webhook-load.csv) · [webhook-web.csv](data/webhook-web.csv) — Webhook intake
