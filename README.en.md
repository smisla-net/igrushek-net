[![Igrushek.net · 45 games for two by smisla.net](docs/assets/cover.en.png)](https://t.me/krestikinolikigamebot)

[Русский](README.md) · **English** · [简体中文](README.zh-CN.md)

# Igrushek.net

A project by [smisla.net](https://smisla.net/) studio.

Play a game with a friend right in your Telegram chat. The board and score update in a single message. Neither of you needs to open the bot first.

**[Open the bot](https://t.me/krestikinolikigamebot)** · **[All 45 games](CATALOG.en.md)** · [How to play](docs/playing.en.md)

## Your first game

1. In a chat with a friend, type `@krestikinolikigamebot fleet`.
2. Pick **Fleet Duel** from the results. Your friend taps **Join**.
3. Take turns tapping the dots below the board to fire. Tap **My fleet** to see your own ships in private.

For the full list, type the bot’s username followed by a space. To practise on your own, try `@krestikinolikigamebot bot fleet` in Saved Messages. You can play against the bot in 34 games.

## Pick a game

| In the mood for | Try |
| --- | --- |
| Planning a few moves ahead | [Chess and other board games](CATALOG.en.md#boards) |
| Cracking your opponent’s code | [Three Digits and other duels](CATALOG.en.md#duels) |
| Solving a puzzle together | [Two Radio Operators and other co-op games](CATALOG.en.md#coop) |
| Guessing a word | [Two Keys and other word games](CATALOG.en.md#words) |

[Daily game, series and tournaments](docs/playing.en.md#club) · [Private cards](docs/playing.en.md#cards) · [Languages and notifications](docs/playing.en.md#languages)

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

### Checks

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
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

[Personal noncommercial use](LICENSE). Distribution, operating the service for other people and commercial use require written permission. Third-party components, including [chess](https://pypi.org/project/chess/1.11.2/), have their own licenses.
