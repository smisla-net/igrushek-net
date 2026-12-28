[Русский](development.md) · [English](development.en.md) · **简体中文**

[Игрушек.нет](../README.zh-CN.md) · [玩法指南](playing.zh-CN.md) · [游戏目录](../CATALOG.zh-CN.md)

# 开发指南

## 本地检查

准备 Python 3.15、uv、专用测试机器人，以及一个使用独立角色的空 PostgreSQL 数据库。按照[本地运行说明](../README.zh-CN.md#在本地运行)配置环境。令牌保存在本地 `.env` 文件中，文件权限设为 0600。运行 SQL 测试时，另备一个测试数据库，设置 `TEST_DATABASE_URL` 并允许测试角色创建数据库架构。

```sh
uv sync --locked
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m pytest -q
```

## 代码结构

- [游戏模块](../app/games/)实现规则和状态变更。[注册表](../app/catalog.py)负责收录游戏、搜索和练习对手。注册表有变化时，同步更新三种语言的游戏目录。
- [对局模块](../app/play/)负责回合、私人视图和再来一局。[俱乐部](../app/club/)处理连续对局。修改隐藏信息的显示方式后，分别从两名玩家的视角验证结果。
- [图形模块](../app/graphics/)使用[随项目提供的素材](../app/art/)绘制棋盘。[消息投递模块](../app/delivery/)处理 Telegram 请求和队列。[PostgreSQL](../app/schema.sql)保存对局状态和待处理任务。

[Runtime](../app/delivery/telegram.py) 管理单个机器人实例的队列。[更新处理模块](../app/delivery/updates.py)负责排序与事务提交，[按钮应答模块](../app/delivery/replies.py)向点击者显示私密提示。[公共棋盘](../app/delivery/inline_board.py)和[个人卡片](../app/delivery/panels.py)分别更新。[投递队列](../app/delivery/outbox.py)处理重试并记录任务完成状态。

## 翻译

[俄语](../app/locales/ru/)、[英语](../app/locales/en/)和[简体中文](../app/locales/zh/)使用相同的键。新增文案时同步更新三份 JSON 文件，保留占位符，并通过 `msg("ui.host")` 调用。修改后请重启本地测试进程以重新加载缓存。

- `games.json` 按游戏代码存放名称、简介、规则和出招示例。
- `ui.json`、`play.json` 和 `pets.json` 存放菜单及个人卡片文案。`club.json`、`commands.json` 和 `admin.json` 存放俱乐部、命令和管理面板文案。面板使用管理员个人设置中的语言。
- `boards.json`、`duels.json`、`tactics.json`、`facts.json` 和 `clues.json` 存放对局消息与提示。

[共享数据](../app/locales/shared/)包含搜索词、牌组、词库和组句片段。游戏引擎先用俄语组句，机器人再将玩家可见的内容与翻译模板匹配。修改 `composition.json` 时请同时检查对应模板。无论界面语言如何，双方使用的俄语字母和谜底都保持一致。

```sh
uv run --frozen python -m pytest -q tests/test_locale*.py tests/test_admin_locale.py
```

<a id="delivery"></a>

## 画面投递与负载测试

在 webhook 模式下，主进程接收玩家操作并更新按钮，另一个进程发送共享棋盘与私人卡片。图片尚未加载完成时，玩家就能进行下一步操作。待处理任务保存在 PostgreSQL 中，重启后可以继续执行。

在独立的测试环境中运行以下基准测试。

```sh
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook10/0/1 hookcatalog/250/1
```

第一个场景用于预热，第二个场景会在每款游戏中执行一步操作。比较按钮更新时间 `buttons_ms`、共享棋盘投递时间 `photo_all_ms` 和私人卡片投递时间 `private_all_ms`，同时核对实际送达的版本数量。

## 后台与美术资源

管理员只能在私聊中使用 `/admin`。将管理员的 Telegram 数字 ID 用英文逗号分隔，填入 `BOT_ADMIN_IDS`。访问配置请保存在 Git 仓库之外。[后台模块](../app/management/)负责管理界面。[美术说明（俄语）](../app/art/README.md)列出了素材来源和版式检查方法。

<a id="data"></a>

## 数据与隐私

机器人会收到 Telegram 用户 ID、姓名、按钮操作和内联搜索内容，包括输入过程中的部分文字。两名玩家都能看到公共棋盘和显示名称。手牌、密码和私人线索应只发给对应玩家。

对局记录包含玩家 ID、游戏、时间、结果及步数。结算记录不含个人草稿、隐藏卡片或每步输入的文字。系统每 30 分钟清理过期的对局和邀请，消息去重 ID 在 48 小时后过期。

[Telegram 内联模式](https://core.telegram.org/bots/inline) · [许可条款](../LICENSE) · [详细技术说明（俄语）](development.md)
