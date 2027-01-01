<p align="center">
  <a href="https://t.me/igrushek_net_bot"><img src="docs/assets/cover.zh-CN.svg" width="100%" alt="Igrushek.net · 45 款双人游戏"></a>
</p>

<p align="center">
  <a href="https://smisla.net/"><img src="docs/assets/smisla-mark.svg" width="22" height="22" align="top" alt="">&nbsp;<strong>smisla.net</strong></a><br>
  <a href="README.md">Русский</a> &nbsp;·&nbsp; <a href="README.en.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong>
</p>

<p align="center">
  <a href="https://github.com/smisla-net/igrushek-net/releases"><img src="https://img.shields.io/github/v/release/smisla-net/igrushek-net?style=flat&amp;label=%E7%89%88%E6%9C%AC&amp;labelColor=242423&amp;color=c52f12" alt="GitHub 版本"></a>
  <a href="https://t.me/igrushek_net_bot"><img src="https://img.shields.io/badge/Telegram-45%20%E6%AC%BE%E6%B8%B8%E6%88%8F-c52f12?style=flat&amp;labelColor=242423" alt="45 款双人游戏"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/%E4%BB%A3%E7%A0%81-GPL--3.0--or--later-c52f12?style=flat&amp;labelColor=242423" alt="代码许可 GPL-3.0-or-later"></a>
</p>

<p align="center">
  <strong><a href="https://t.me/igrushek_net_bot">🎮&nbsp;开始游戏</a></strong> &nbsp;·&nbsp; <a href="CATALOG.zh-CN.md">📚&nbsp;45&nbsp;款游戏</a>
</p>

# Igrushek.net · Telegram 双人游戏

在 Telegram 聊天里就能和好友开一局。棋盘和比分会在同一条消息中更新，双方都不用提前打开机器人。

[玩法指南](docs/playing.zh-CN.md) · [游戏界面](docs/playing.zh-CN.md#游戏界面)

[项目主页](https://smisla.net/zh/projects/igrushek/) · [45 款游戏的规则和示例](docs/games.zh-CN.md) · [全部测量数据](docs/benchmarks.zh-CN.md)

> **600 名模拟玩家 · 每秒 100 步**<br>
> 在一分钟的测试中，95% 的按钮更新在 **245 毫秒**内完成。图片需要更长时间。[为什么要分别计时？](#performance)

## 从三个问题读懂代码

作者 · [paracosm17](https://github.com/paracosm17) · [smisla.net](https://smisla.net/) 工作室

- **两张地图，一艘船。** 在[双人电台](docs/games.zh-CN.md#radio)中，一人看得到水雷，另一人看得到水流。[地图生成器](app/games/tactics/radio.py)会排除无解的地图。搜索每一步时，每个可达格子只保留最高的剩余电量。[测试程序](tests/test_full_matches.py)独立寻找路线，再通过游戏按钮完成航行。
- **同一步被提交两次怎么办？** 如果响应丢失，Telegram 可能会重发事件。[处理程序](app/delivery/updates.py)在数据库事务提交后才确认这一步。[PostgreSQL 测试](tests/test_webhook.py)覆盖了重试、写入失败和并发操作。
- **如何在同一个聊天里保守秘密？** [个人卡片](app/play/personal.py)显示自己的舰队或密码。[测试](tests/test_personal.py)改变对方的隐藏数据，验证自己的卡片保持不变。

📖 [已经走了一步，好友为什么还看到旧棋盘？](https://smisla.net/zh/blog/igrushek-45/) · [两台电台、一艘船和一个开口交流的理由](https://smisla.net/zh/blog/two-radios/)

## 开始第一局

1. 在和好友的聊天窗口里输入 `@igrushek_net_bot fleet`。
2. 在搜索结果中选择**海战对决**，好友点击**加入**即可开局。
3. 点击**开火**，再选一个圆点。击中后可以继续射击。点击 **⚓ 舰队** 可查看自己的舰船位置，只有你能看到。

在开始页面复制 `@igrushek_net_bot` 并粘贴到聊天中。上方三个红色图标分别是今日游戏、系列赛和锦标赛。点击深色的**选择分类**卡片即可发送分类按钮。点击**全部游戏**就能单独浏览 45 款游戏及其玩法简介。

🤖 在[机器人私聊](https://t.me/igrushek_net_bot)点击**人机对战**，再选择分类或**全部游戏**。在 Telegram 搜索结果中选择 34 款游戏之一，即可开始练习。练习不计入战绩。

👀 在 **游戏库** 中任选一款游戏，点击 **预览游戏**。45 款游戏均可体验。轮流操作双方，在 **标准** 和 **经典** 之间切换，对比同一局面。体验不计入战绩。

🎛️ 打开 **设置 → 游戏界面 → 选择游戏 → 对比界面**，可为每款游戏保存喜欢的界面。

## 今天玩什么

| 想怎么玩 | 推荐游戏 |
| --- | --- |
| 提前谋划几步 | [国际象棋和其他棋盘游戏](CATALOG.zh-CN.md#boards) |
| 破解对手的秘密 | [三位密码和其他对战游戏](CATALOG.zh-CN.md#duels) |
| 一起解谜 | [双人电台和其他合作游戏](CATALOG.zh-CN.md#coop) |
| 猜词 | [两把钥匙和其他文字游戏](CATALOG.zh-CN.md#words) |

[每日游戏、系列赛和锦标赛](docs/playing.zh-CN.md#club) · [私人卡片](docs/playing.zh-CN.md#cards) · [语言和通知](docs/playing.zh-CN.md#languages)

<a id="performance"></a>

## 我们如何缩短等待时间

以前，玩家有时要等棋盘图片加载完成才能继续操作。现在，[Webhook 处理模块](app/delivery/updates.py)在同一个 PostgreSQL 事务中保存玩家的操作和投递任务。[按钮](app/delivery/turn_queue.py)随即更新，[独立进程](app/delivery/media_worker.py)负责发送公共棋盘和私人卡片。

### 发布前复测

我们再次运行了两种场景。一分钟内的 6,000 次按钮更新全部在一秒内完成，而 6,000 张棋盘图片中只有 5,247 张达标。因此，图片加载时玩家就可以继续使用按钮。

| p95（毫秒） | 3 秒 | 60 秒 |
| :--- | ---: | ---: |
| 按钮 | 283 | 245 |
| 公共棋盘 | 4,220 | 1,630 |
| 个人卡片 | 4,816 | 1,478 |

[本次数据](docs/data/release.json) · [测试条件、局限及全部测量数据](docs/benchmarks.zh-CN.md)

### 早期的 600 人压力测试


300 组玩家分布在 5 款游戏中，每组走一步。两轮测试均将应用的 CPU 配额限制为 1.5 核，以每秒 100 步的速率持续 3 秒。测试使用真实的 Webhook、PostgreSQL 和 Pillow，由[测试客户端](tools/load_games.py)模拟 Telegram 的响应。

| p95 (ms) | 优化前 | 优化后 | Δ |
| :--- | ---: | ---: | ---: |
| 按钮 | 231 | **208** | −10% |
| 公共棋盘 | 3,243 | **785** | −76% |
| 私人卡片 | 3,890 | **846** | −78% |

p95 表示完成 95% 的更新所需的时间。

两轮测试之间，我们[缓存了绘制好的字形](app/graphics/brand.py)，并在 PostgreSQL 中[批量核验接收者](app/db.py)。300 张棋盘图片中，一秒内完成更新的数量从 **22 张**增至 **300 张**。

**一分钟持续测试。** 在另一轮测试中，300 组玩家每组下了 20 步五子棋。在每秒 100 步的负载下，6,000 次按钮更新、6,000 张棋盘图片和 12,000 张私人卡片均在一秒内送达，按钮、棋盘和卡片的 p95 分别为 **246 毫秒**、**626 毫秒**和 **462 毫秒**。

### 玩家何时能看到棋盘

机器人[通过 MTProto 上传棋盘](app/delivery/telegram_upload.py)，再用 `file_id` 替换图片。Telegram 确认更新后，玩家可能还需等待图片显示。因此，我们用两个 Telegram Web 账号测量从一方点击到另一方看到新棋盘的时间。随后，我们[缩小了 JPEG 图片](app/graphics/brand.py)，并重复了测试。

| 中位数（毫秒） | 优化前 | 优化后 |
| :--- | ---: | ---: |
| 首帧可见 | 3,247 | **1,930.5** |
| 棋盘完整显示 | 3,459 | **2,151.5** |

两轮分别测量了 21 步和 18 步。首帧显示时间的中位数缩短了 **1.32 秒**。图片加载时，玩家已经可以用按钮走下一步。

<details>
<summary><b>全部 45 款游戏的 Telegram 实测数据及压力测试方法</b></summary>

两个账号依次试玩了全部游戏，每款一局。[机器人监控](app/delivery/latency.py)记录排队和等待 Telegram API 确认的时间，不包含设备下载图片的时间。

| 项目（毫秒） | p50 | p95 | 一秒内完成 |
| :--- | ---: | ---: | ---: |
| 按钮 | 130 | 230 | 770 / 771 |
| 公共棋盘 | 460 | 700 | 763 / 769 |
| 私人卡片 | 270 | 520 | 1,429 / 1,433 |

**复现负载。** 第一个场景中每组玩家走一步，第二个场景持续运行一分钟五子棋。计时从预定点击时刻开始，到模拟客户端返回响应时结束。测试不模拟玩家的网络状况和 Telegram 限流。

```sh
docker pull postgres:18.7-bookworm
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook600/10/1 hooklong600/10/1
```

对比 `buttons_ms`、`photo_all_ms` 和 `private_all_ms` 时，请同时核对实际送达的版本数量。以上数据来自不同开发阶段，CPU 负载也会影响结果。[测试环境说明](docs/development.zh-CN.md#delivery)。

</details>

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

同一个进程可以运行多个机器人。玩家的设置、对局和战绩在各个机器人之间共享。要添加第二个机器人，请用 `BOT_TOKENS_FILE` 指定令牌文件的路径。[配置镜像机器人](docs/development.zh-CN.md#镜像机器人)。

### 检查与测试

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m tools.game_guide --check
uv run --frozen python -m tools.measurements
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

机器人原创代码采用 [GNU GPL 第 3 版或任何后续版本](LICENSE)（GPL-3.0-or-later）。遵守 GPL 条款即可修改、分发及商业使用代码。

[品牌素材、插图及独立游戏内容](ASSETS.txt) 沿用原有条款。若要运营公开机器人，请先替换这些素材或取得使用许可。[权利说明及第三方组件](NOTICE.md#zh-cn) · [0.1.0 版本的许可条款](https://github.com/smisla-net/igrushek-net/blob/v0.1.0/LICENSE)
