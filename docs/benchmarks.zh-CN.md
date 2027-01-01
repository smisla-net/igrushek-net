[Русский](benchmarks.md) · [English](benchmarks.en.md) · **简体中文**

# 延迟测量

[← README](../README.zh-CN.md) · [CSV / JSON](data/)

## 每种测试回答什么问题？

**下一位玩家能走了吗？** [负载生成器](../tools/load_games.py)从计划点击时间开始计时，到模拟的 Telegram 接口返回响应为止。按钮、公共棋盘和个人卡片独立更新。棋盘与卡片的耗时包含所有已送达的版本，也包括延迟发送的图片。

**Telegram 收到更新了吗？** 机器人在 API 返回响应时停止计时。通过链接传图时，45 次更新中有 42 次成功计入统计。直接上传时，45 次全部计入。两组中位数分别为 648 和 493 毫秒。第一组未计入一次耗时约 8.4 秒的下载失败。

**对方看到这一步了吗？** 我们在 Telegram Web 中比较了两种大小的 JPEG。从点击到首帧可见，21 步的中位数为 3,247 毫秒，另一组 18 步为 1,930.5 毫秒。棋盘完全显示的中位数分别为 3,459 和 2,151.5 毫秒。小样本受网络和浏览器影响，不能据此预测手机上的延迟。

## 发布前复测

两种场景均为 300 对玩家，每秒共走 100 步。第一轮中，每对玩家在五款游戏中的一款走一步。第二轮中，每对玩家下 20 步五子棋。测试运行真实的 Webhook、Pillow 渲染器和数据库。应用上限为 1.5 核 CPU 和 768 MiB 内存。PostgreSQL 18.7 单独限制为一核。主机上的其他负载未受控制。

| | p95 · 3 s | 一秒内 | p95 · 60 s | 一秒内 |
| :--- | ---: | ---: | ---: | ---: |
| 按钮 | 283 ms | 300/300 | 245 ms | 6000/6000 |
| 棋盘 | 4220 ms | 4/300 | 1630 ms | 5247/6000 |
| 个人卡片 | 4816 ms | 68/600 | 1478 ms | 11016/12000 |

p95 表示 95% 的事件在该时间内完成。两次测试中按钮响应都很快，图片渲染有时跟不上队列。由于负载不同，部分数据也只保留了汇总值，本次结果不能与[早期优化](../README.zh-CN.md#performance)作严格的对照比较。

## 如何复现

前两条命令无需连接 Telegram 或数据库，即可核对目录、重新计算画面显示时间的中位数并检查送达数量。运行新的压力测试需要 Docker 和本地镜像。脚本会创建临时数据库，退出时将其移除。

```sh
uv run --frozen python -m tools.game_guide --check
uv run --frozen python -m tools.measurements

docker pull postgres:18.7-bookworm
docker build -t game-bot:local .
BENCH_IMAGE=game-bot:local tools/load_games.sh hook600/10/1 hooklong600/10/1
```

## 数据索引

[数据集](data/)保留游戏代码、测试内部序号、测量值和批次标签。时间单位默认为毫秒。空白表示没有测量值。不同文件可能包含相同事件，请勿直接相加。

- [release.json](data/release.json) — 两次发布前测试的百分位数、负载和送达数量
- [observations.csv](data/observations.csv) — 独立观测时段的汇总值。photo_a 和 photo_b 中的 with_image 是 public 的子集
- [actions.csv](data/actions.csv) · [matches.csv](data/matches.csv) — 45 局游戏，922 次经过确认的点击。另有 49 局的 749 条记录，其中含 4 局复测
- [telegram-web-frames.csv](data/telegram-web-frames.csv) — 两种 JPEG 大小，共 39 次从点击到图像可见的记录
- [warmup.csv](data/warmup.csv) · [web-samples.csv](data/web-samples.csv) — 45 款游戏的热身赛、搜索和短局。热身赛中超过 7 秒的等待有单独标记
- [games-load.csv](data/games-load.csv) · [games-catalog.csv](data/games-catalog.csv) · [games-web.csv](data/games-web.csv) — 整体负载、切换游戏和浏览器渲染
- [buttons-load.csv](data/buttons-load.csv) · [buttons-catalog.csv](data/buttons-catalog.csv) · [buttons-web.csv](data/buttons-web.csv) — 按钮与图片说明的送达
- [render-load.csv](data/render-load.csv) · [render-catalog.csv](data/render-catalog.csv) · [render-web.csv](data/render-web.csv) — 图片准备和渲染
- [queue-load.csv](data/queue-load.csv) · [queue-web.csv](data/queue-web.csv) — 回合队列
- [webhook-load.csv](data/webhook-load.csv) · [webhook-web.csv](data/webhook-web.csv) — Webhook 接收事件
