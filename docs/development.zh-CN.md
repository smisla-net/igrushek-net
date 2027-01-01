[Русский](development.md) · [English](development.en.md) · **简体中文**

[Igrushek.net](../README.zh-CN.md) · [玩法指南](playing.zh-CN.md) · [游戏目录](../CATALOG.zh-CN.md)

# 开发指南

## 本地检查

准备 Python 3.15、uv、专用测试机器人，以及一个使用独立角色的空 PostgreSQL 数据库。按照[本地运行说明](../README.zh-CN.md#在本地运行)配置环境。令牌保存在本地 `.env` 文件中，文件权限设为 0600。运行 SQL 测试时，另备一个测试数据库，设置 `TEST_DATABASE_URL` 并允许测试角色创建数据库架构。

```sh
uv sync --locked
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen python -m pytest -q
```

## 镜像机器人

请将原机器人的令牌保留在 `BOT_TOKEN` 中，以便继续使用现有消息和邀请。只运行一个机器人时无需额外配置。

1. 在 Git 仓库外创建权限为 `0600` 的文件。只填写新增机器人的令牌，每行一个。第一个令牌对应的用户名会显示在首页。请勿重复填写原机器人的令牌。
2. 将 `BOT_TOKENS_FILE` 设为该文件的绝对路径。在容器中可以将文件以只读方式挂载到 `/run/game-media/mirrors`。确认应用有读取权限。
3. 配置完成后重启一次应用。逐个检查 `/start` 和内联搜索。在一个机器人中收藏游戏，再到另一个机器人中查看收藏列表。分别通过每个机器人发送邀请并走一步。

[路由模块](../app/delivery/mirrors.py)共享任务队列。更新编号在单个机器人内唯一。各机器人的 Webhook 共用同一路径，各自使用独立的密钥。棋盘由创建它的机器人更新。玩家最后一次私聊使用的机器人负责发送私信和提醒。点击另一个机器人之前的按钮会重新打开它的首页。

运行多个机器人时，无论 `GAME_SPLIT_MEDIA` 如何设置，接收和投递都在同一个进程内完成。每个机器人有各自的 Telegram 文件缓存和可选的媒体上传会话。停用镜像前请等待对局结束，因为 Telegram 只允许原机器人编辑自己的棋盘。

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

[共享数据](../app/locales/shared/)包含搜索词、牌组、词库和组句片段。游戏引擎先用俄语组句，机器人再将玩家可见的内容与翻译模板匹配。修改 `composition.json` 时请同时检查对应模板。标准模式中的 `wave`、`keys`、`clues`、`letters` 和 `fifth` 按邀请语言为双方选用同一词库。再战时保留 `_lexicon`。没有该字段时沿用原俄语词库。更改个人卡片的语言不会改变题目。

```sh
uv run --frozen python -m pytest -q tests/test_locale*.py tests/test_admin_locale.py
```

<a id="delivery"></a>

## 画面投递与负载测试

[标准界面](playing.zh-CN.md#游戏界面)用一次 [editMessageText](https://core.telegram.org/bots/api#editmessagetext) 调用更新棋盘和按钮。[渲染模块](../app/play/mini.py)生成 [Rich HTML](https://core.telegram.org/bots/api#rich-html-style)。启用 MTProto 后，[上传模块](../app/delivery/mini_covers.py)会预加载 135 张横幅。45 款游戏各有 3 种语言的标题横幅。启动时，机器人每次预加载两张横幅，间隔至少一秒。棋盘更新单独处理。后续更新按 `strip:<game>:<lang>` 复用 `file_id`。

邀请消息使用窄横幅。960 × 196 的[状态图](../app/play/mini_photo.py)显示双方玩家、当前回合或准备状态。960 × 336 版本可展示井字棋局面或海战对决的剩余舰船等信息。轮到第二位玩家时，国际象棋和跳棋的[棋盘视图](../app/play/live.py)会与按钮一起旋转。游戏引擎和走棋记录保留原坐标。

在 8 款有实时棋盘的游戏中，[绘图模块](../app/graphics/mini_art.py)使用当前对局的公开信息绘制概览。海战对决结束时，双方的射击记录图以[轮播图](https://core.telegram.org/bots/api#inputrichblockslideshow)展示。如果 Telegram 拒绝轮播图，机器人会改用一张图重试。图片不可用时仍可用按钮操作。如果 Telegram 也拒绝富文本格式，机器人会保留回合版本号，改用普通文本和键盘。

连接 Telegram 后，后台进程最多同时上传两张插画，每张限时 3 秒。首次失败后等待 2 秒，只重试缺失的文件。连续失败时逐步延长等待时间。若 Telegram 拒绝了已缓存的文件 ID，进程会立即重新上传对应插画。经典模式每步的上传时限仍为 500 毫秒。

空查询依次返回今日游戏、系列赛、锦标赛、分类入口和 45 款不重复的游戏。[按钮](../app/play/ui.py)通过 `switch_inline_query_current_chat` 传递分类标签。[搜索](../app/catalog.py)返回的游戏与私聊中的相应分类一致。完整响应占用[最多 50 项](https://core.telegram.org/bots/api#answerinlinequery)中的 49 项。运行 `node tools/inline_modes.cjs --check` 校验四个[图标](../app/art/modes/)，依赖项见[脚本](../tools/inline_modes.cjs)。

[layouts.py](../app/play/layouts.py) 优先使用 `profiles.layout_games` 中的单款游戏设置，其次使用账号默认值 `layout_mode`。默认采用自动模式，从 `game_layout_defaults` 读取推荐界面。国际象棋最初推荐经典界面，其余游戏推荐标准界面。如果尚未设置 `layout_mode`，则保留之前的 `classic_boards=true` 选择。

创建邀请时，机器人会重新读取邀请者的设置。缓存的搜索结果和旧版 `mini` 前缀都不会覆盖设置。已开始的对局会保留原界面。经典对局没有 `_mini` 字段。新开的人机对战和热身赛也会使用玩家的偏好。

[设置中的体验功能](../app/play/layout_preview.py) 在 `profiles.layout_preview` 中保存独立局面。按钮与用户、消息、体验编号和版本绑定。体验不会创建正式对局或记录成绩。管理员可打开 **设置 → 游戏界面 → 选择游戏 → 为所有人设置自动推荐**，选择界面并确认更改。游戏库中的预览会从已走几步的局面开始。只有在设置中才能保存个人界面选择。

在 [mini.py](../app/play/mini.py) 中为每款游戏注册一个界面。[Page](../app/play/mini_page.py) 用同一套操作生成内嵌棋盘和按钮键盘。玩家无需展开说明就能看到轮到谁、目标和结果。个人信息仅在私下回复中显示。用[标准模式测试](../tests/test_mini.py)和[完整对局测试](../tests/test_full_matches.py)检查三种语言下的两种界面。

自动选择语言时，`profiles.settings_locale` 会记录打开设置时的语言。切换设备后，当前菜单的语言保持不变。再次发送 `/settings` 时，机器人会重新读取客户端语言。三种语言共用一张[界面对比图](../app/art/mini/layout.jpg)。两种界面的示意图都位于图片中间一半的区域，在窄屏上使用 Telegram Web 也能完整看到。

公共棋盘使用邀请消息的语言。两种界面下，对局开始时，机器人会将双方的个人卡片语言保存到 `_card_locales`。再战时双方交换位置，各自的卡片语言保持不变。手动设置的语言始终优先。

`tg-button` 中的辅助操作使用 `m.` 前缀。实测中，Telegram 将按钮数据里的 `!` 原样返回为字符串 `&#33;`。[更新处理模块](../app/delivery/updates.py)会在处理行动前识别这两种形式。新增按钮时，请核对发出的 `callback_data` 和 Telegram 返回的值，并用双方账号分别点击验证。

在 webhook 模式下，主进程接收玩家操作并更新按钮，另一个进程发送共享棋盘与私人卡片。图片尚未加载完成时，玩家就能进行下一步操作。待处理任务保存在 PostgreSQL 中，重启后可以继续执行。

在独立的测试环境中运行以下基准测试。

```sh
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook10/0/1 hookcatalog/250/1
```

第一个场景用于预热，第二个场景会在每款游戏中执行一步操作。比较按钮更新时间 `buttons_ms`、共享棋盘投递时间 `photo_all_ms` 和私人卡片投递时间 `private_all_ms`，同时核对实际送达的版本数量。

## 后台与美术资源

管理员只能在私聊中使用 `/admin`。将管理员的 Telegram 数字 ID 用英文逗号分隔，填入 `BOT_ADMIN_IDS`。访问配置请保存在 Git 仓库之外。[后台模块](../app/management/)负责管理界面。[美术说明（俄语）](../app/art/README.md)列出了素材来源和版式检查方法。

在**玩家**中可按姓名、@username、ID、语言、日期、战绩或设置查找。可在标签后输入 `新闻 开`、`blocked=true` 或多个关键词。后台显示时间、每日更新和每周起点均采用莫斯科时间。两名管理员可以在**测试匹配**中进入独立的井字棋队列。

`bot_users.username` 仅保存 Telegram 最近提供的用户名。玩家下次与任一镜像机器人互动时，系统会更新或清空该字段。管理员可搜索部分用户名，可带或不带 @，不区分大小写。公共棋盘不显示用户名，账号操作以 Telegram ID 为准。

[私聊搜索](../app/play/picker.py)仅限与机器人本身的私聊。结果仅对本人可见，不缓存。`panel_picks` 保存一次性的页面目标，仅对发起搜索的用户及对应的界面版本有效，有效期为十分钟，不包含搜索文本。`profiles.trail` 最多保留 12 步返回路径。界面使用 Rich Message，必要时回退为带说明的图片。

<a id="data"></a>

## 数据与隐私

机器人会收到 Telegram 用户 ID、姓名、按钮操作和内联搜索内容，包括输入过程中的部分文字。两名玩家都能看到公共棋盘和显示名称。手牌、密码和私人线索应只发给对应玩家。

对局记录包含玩家 ID、游戏、时间、结果及步数。结算记录不含个人草稿、隐藏卡片或每步输入的文字。系统每 30 分钟清理过期的对局和邀请，消息去重 ID 在 48 小时后过期。

[Telegram 内联模式](https://core.telegram.org/bots/inline) · [许可条款](../LICENSE) · [详细技术说明（俄语）](development.md)
