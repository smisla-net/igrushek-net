[![Игрушек.нет · smisla.net 工作室的 45 款双人游戏](docs/assets/cover.zh-CN.png)](https://t.me/krestikinolikigamebot)

[Русский](README.md) · [English](README.en.md) · **简体中文**

# Игрушек.нет

[smisla.net](https://smisla.net/) 工作室出品。

在 Telegram 聊天里就能和好友开一局。棋盘和比分会在同一条消息中更新，双方都不用提前打开机器人。

**[打开机器人](https://t.me/krestikinolikigamebot)** · **[全部 45 款游戏](CATALOG.zh-CN.md)** · [玩法指南](docs/playing.zh-CN.md)

## 开始第一局

1. 在和好友的聊天窗口里输入 `@krestikinolikigamebot fleet`。
2. 在搜索结果中选择**海战对决**，好友点击**加入**即可开局。
3. 轮流点击棋盘下方的圆点开火。点击**我的舰队**可以查看自己的舰船位置，只有你能看到。

输入机器人的用户名，再加一个空格，就能浏览全部游戏。想自己练习，可以在 Telegram 的「收藏夹」里输入 `@krestikinolikigamebot bot fleet`。其中 34 款游戏支持与机器人对战。

## 今天玩什么

| 想怎么玩 | 推荐游戏 |
| --- | --- |
| 提前谋划几步 | [国际象棋和其他棋盘游戏](CATALOG.zh-CN.md#boards) |
| 破解对手的秘密 | [三位密码和其他对战游戏](CATALOG.zh-CN.md#duels) |
| 一起解谜 | [双人电台和其他合作游戏](CATALOG.zh-CN.md#coop) |
| 猜词 | [两把钥匙和其他文字游戏](CATALOG.zh-CN.md#words) |

[每日游戏、系列赛和锦标赛](docs/playing.zh-CN.md#club) · [私人卡片](docs/playing.zh-CN.md#cards) · [语言和通知](docs/playing.zh-CN.md#languages)

## 在本地运行

准备好 Python 3.15、uv、PostgreSQL、[Dockerfile 中列出的字体](Dockerfile)和一个单独的 Telegram 测试机器人。

```sh
uv sync --locked
cp -n .env.example .env
chmod 600 .env
```

在 `.env` 中填写测试机器人的令牌 `BOT_TOKEN`、空数据库的连接地址 `DATABASE_URL`，以及 Telegram 可以访问的 HTTPS 地址 `MEDIA_BASE_URL`。保留 `polling` 模式，只对外开放 `/media/` 路径。

```sh
uv run --frozen python -m app
```

### 检查与测试

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m pytest -q
```

运行 SQL 测试时，将环境变量 `TEST_DATABASE_URL` 指向独立的测试数据库。测试账号需要有创建数据库架构的权限。未设置该变量时会跳过 SQL 测试。

## 代码导览

- **游戏逻辑** · [游戏规则](app/games/) · [游戏目录](app/catalog.py) · [回合与私人卡片](app/play/) · [俱乐部](app/club/)
- **视觉与语言** · [图形绘制](app/graphics/) · [插画素材](app/art/) · [翻译](app/locales/)
- **服务** · [Telegram 与消息队列](app/delivery/) · [后台管理](app/management/) · [数据库](app/schema.sql)
- **质量检查** · [测试](tests/) · [工具](tools/) · [负载测试](docs/development.zh-CN.md#delivery)

[开发指南](docs/development.zh-CN.md) · [部署与恢复（俄语）](ops/README.md) · [机器人保存的数据](docs/development.zh-CN.md#data)

## 许可条款

[仅限个人非商业使用](LICENSE)。分发本项目、为他人运营服务或用于商业用途，均需事先获得书面许可。[chess](https://pypi.org/project/chess/1.11.2/) 等第三方组件各自适用其原有许可条款。
