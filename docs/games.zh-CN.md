[Русский](games.md) · [English](games.en.md) · **简体中文**

# 游戏规则与操作示例

[← 游戏目录](../CATALOG.zh-CN.md)

<a id="ttt"></a>

## ❌ 井字棋

① 用 ❌，② 用 ⭕。点空格落子。横、竖或斜向连成至少 3 子就赢。棋盘下满仍未分出胜负则为平局。

> **示例** · 如果你已占据两个对角，点空着的中心格就能斜向连成三子。

`@krestikinolikigamebot ttt` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="tttfour"></a>

## 🔲 井字棋 4×4

① 用 ❌，② 用 ⭕。点空格落子。横、竖或斜向连成至少 4 子就赢。棋盘下满仍未分出胜负则为平局。

> **示例** · 第一行已有三个叉？点这一行最后一个空格，连成四子才算赢。

`@krestikinolikigamebot tttfour` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="tttfive"></a>

## 🔳 井字棋 5×5

① 用 ❌，② 用 ⭕。点空格落子。横、竖或斜向连成至少 4 个即获胜。棋盘已满且无人连线则平局。

> **示例** · 一行中的第 2、3、4 格都是你的棋子。点第 5 格就赢，第 1 格可以留空。

`@krestikinolikigamebot tttfive` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="gomoku"></a>

## 🟤 五子棋

① 用 ❌，② 用 ⭕。点空格落子。横、竖或斜向连成至少 5 个即获胜。棋盘已满且无人连线则平局。

> **示例** · 斜线上已有四子相连？点两端任意一个空位就能连成五子。

`@krestikinolikigamebot gomoku` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="echo"></a>

## 💨 消失井字棋

将自己的 3 个标记连成一线。放第 4 个时最早的标记消失。落子前它仍占着原来的格子。局面出现 3 次或走满 60 步无人获胜则平局。

> **示例** · 已有 3 个标记时，落子后最早的那个会消失。连线时要把它排除在外。

`@krestikinolikigamebot echo` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="misere"></a>

## 🙃 反向井字棋

① 用 ❌，② 用 ⭕。点空格落子。谁先把自己的三枚棋子连成一线谁就输，斜线也算。棋盘下满仍未连成三子则为平局。

> **示例** · 第一行已有两个叉？再下一个叉就输了。点其他行的空格吧。

`@krestikinolikigamebot misere` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="four"></a>

## 🔴 四子连珠

① 用 🔴，② 用 🟡。点列号，棋子会落到底部或叠在另一枚棋子上。横、竖或斜向连成四子就赢。

> **示例** · 点 3，棋子会落入第三列。如果底部已有一枚棋子，新棋子就会叠在它上面。

`@krestikinolikigamebot four` · [实现代码](../app/games/boards/lines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="draughts"></a>

## ⚪ 俄式跳棋

先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。到达底线立即升为王棋，可沿斜线走任意格。让对手无棋可走就赢。

> **示例** · 选择可移动的棋子，再点对角的绿色格。如能跳吃对方的棋子，就必须吃。

`@krestikinolikigamebot draughts` · [实现代码](../app/games/boards/draughts.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="giveaway"></a>

## 🎁 反向跳棋

先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。到达底线立即升为王棋，可沿斜线走任意格。己方没棋或无路可走就赢。

> **示例** · 把最后一枚棋子送到对手能跳吃的位置。有子必吃，对方吃掉它你就赢了。

`@krestikinolikigamebot giveaway` · [实现代码](../app/games/boards/draughts.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="pool"></a>

## 🔘 美式普尔跳棋

先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。回合结束时停在底线才升为王棋，可沿斜线走任意格。让对手无棋可走就赢。

> **示例** · 如果你跳到底线后，在同一回合又跳了回来，这枚棋子就不会升王。

`@krestikinolikigamebot pool` · [实现代码](../app/games/boards/draughts.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="reversi"></a>

## ⚫ 黑白棋

① 用 ⚫，② 用 ⚪。点 🟢 落子，翻转横、竖或斜向被你夹住的所有对方棋子。无处落子就跳过一回合。结束时棋子多的一方获胜。

> **示例** · 你执黑棋时，点 ⚫ ⚪ 🟢 中的 🟢，白棋就会翻面，变成 ⚫ ⚫ ⚫。

`@krestikinolikigamebot reversi` · [实现代码](../app/games/boards/reversi.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="boxes"></a>

## ✏️ 点格棋

点相邻两点之间的空边画线。围成一个方格再走一次。一条边能同时围成两格。格子多者胜。

> **示例** · 方格已有三条边。点击最后一边的两点之间，得 1 分并再走一次。

`@krestikinolikigamebot boxes` · [实现代码](../app/games/boards/boxes.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="chess"></a>

## ♟️ 国际象棋

① 执白棋，② 执黑棋。轮到你时，你的棋子会转到下方。将死对方的王就赢。先点棋子，再点 🟢 移动或点 🎯 吃子。王车易位时把王横移两格。逼和算平局。

> **示例** · 白方开局可以先点 e2 的兵，再点 e4 的 🟢。🎯 表示可以吃子。

`@krestikinolikigamebot chess` · [实现代码](../app/games/boards/chess_game.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="pairs"></a>

## 🍒 翻牌配对

点开两张牌。图案相同就收下并继续翻，不同则换人。对方可以重新翻刚才的牌。双方合计尝试 36 次或找完 8 对后，配对更多的人赢。

> **示例** · 3 号和 9 号都是樱桃。你拿走这一对，再翻一张牌。

`@krestikinolikigamebot pairs` · [实现代码](../app/games/duels/puzzles.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="capture"></a>

## 🏰 领地争夺

① 是 🔵，② 是 🟠。选己方旁边的可用格，占领该格和上下左右的对方棋子。城堡 🟦 和 🟧 不会变色。无路可走时跳过。结束时格子多的一方获胜。

> **示例** · 占据紧挨对方棋子的格，就能翻转它。只算上下左右，城堡不变色。

`@krestikinolikigamebot capture` · [实现代码](../app/games/tactics/capture.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="mines"></a>

## 💣 双人扫雷

点未翻格。第一步安全。安全翻格加 1 分，踩雷扣 2 分。数字计算周围八格的地雷，包括已爆炸的。空白格已翻开。
点「插旗」再点格子可放置或移除共享旗子，不消耗回合。最多 6 面旗。无格可点时会撤下最早的旗子。
翻完所有雷或所有安全格后，得分高者获胜。

> **示例** · 数字 1 周围只剩一个未翻格，也没有已爆的雷？这格就是雷。点「插旗」或「预测」再点该格。仍然轮到你。

`@krestikinolikigamebot mines` · [实现代码](../app/games/tactics/mines.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="sudoku"></a>

## 🧩 四宫数独

点 +，再选 1 到 4。每行、每列、每个 2×2 宫内数字不能重复。答对得 1 分，每填满一行、一列或一宫再得 1 分。答错扣 1 分并显示正确数字。得分高者胜。

> **示例** · 一行显示 1、2、+、4 时，点 + 再选 3。答对并填满这一行，至少得 2 分。

`@krestikinolikigamebot sudoku` · [实现代码](../app/games/arcade/sudoku.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="merge"></a>

## ➕ 数字合并

点两个横向或纵向相邻的相同数字，得分为两数之和。横向合并时，结果留在第二格。纵向合并时，结果落在下方一格。上方数字下落。没有可合并的数字时，得分高者胜。

> **示例** · 同一行有两个相邻的 2。先点左边再点右边，右边会出现 4，你得 4 分。斜向相邻的数字不能合并。

`@krestikinolikigamebot merge` · [实现代码](../app/games/arcade/merge.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="rps"></a>

## ✊ 石头剪刀布

点选手势，双方选好后一起揭晓。石头赢剪刀，剪刀赢布，布赢石头。赢一轮得 1 分，平手都不得分。先得 3 分获胜，打满 9 轮则比总分。

> **示例** · 你出布，对方出石头。布包住石头，你得 1 分。

`@krestikinolikigamebot rps` · [实现代码](../app/games/duels/simultaneous.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="bullets"></a>

## 💥 三发子弹

双方秘密选择。装弹增加 1 发子弹，最多 3 发。开火消耗 1 发，对方若在装弹，你就获胜。双方同时开火则抵消。盾牌能挡住子弹，不能连续两轮使用。12 轮都未命中则平局。

> **示例** · 你装弹，对方用盾。下一轮你有 1 发子弹，对方暂时不能用盾。

`@krestikinolikigamebot bullets` · [实现代码](../app/games/duels/simultaneous.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="auction"></a>

## 🪙 隐秘拍卖

秘密出价，点 0 跳过。只有出价更高的人付款并得到物品的分数。同价则流拍。拍完 7 件，或双方金币都用完时，总分高者获胜。分数相同则比剩余金币。

> **示例** · 你出 12，对方出 8。你付 12 并得分，对方不用付款。

`@krestikinolikigamebot auction` · [实现代码](../app/games/duels/simultaneous.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="tug"></a>

## 🚩 拔河

双方各拉一边。每轮秘密投入 0 到 5 点体力，双方都要扣除。旗子朝投入较多的一方移动一格。拉到己方边缘立即获胜。7 轮结束或双方耗尽体力时，旗子在哪边，哪边就赢。居中则平局。

> **示例** · 你用 3 点，对方用 2 点。双方各扣相应体力，旗子向你移动一格。

`@krestikinolikigamebot tug` · [实现代码](../app/games/duels/simultaneous.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="cipher"></a>

## 🔐 三位密码

每人有一个秘密密码。从 1 到 6 依次选 3 个不同数字，点第三个就会提交。绿色表示数字和位置都对，蓝色表示数字对但位置错。每人最多猜 7 次。双方用相同次数猜中则平局。

> **示例** · 密码是 123，猜 142。1 的位置对，2 的位置错，所以绿色 1，蓝色 1。

`@krestikinolikigamebot cipher` · [实现代码](../app/games/duels/puzzles.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="elements"></a>

## 🌿 五种元素

双方秘密选择，左边的元素能赢右边两种。每赢一轮得 1 分，平手都不得分。先得 3 分或 9 轮后分数更高者获胜。
• 🔥 → 🌿 ❄️
• 💧 → 🔥 🪨
• 🌿 → 💧 🪨
• ❄️ → 💧 🌿
• 🪨 → 🔥 ❄️

> **示例** · 火能赢森林和冰，却会输给水和岩石。

`@krestikinolikigamebot elements` · [实现代码](../app/games/duels/simultaneous.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="nim"></a>

## 🔥 最后一根火柴

选一行拿走 1 到 3 根火柴，不能跳过，也不能跨行。拿走全场最后一根火柴的人输。

> **示例** · 点 B −2 会从 B 行拿走两根。原来有 6 根，就剩 4 根。

`@krestikinolikigamebot nim` · [实现代码](../app/games/duels/puzzles.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="bluff"></a>

## 🎲 骰子吹牛

你只能看到自己的 5 枚骰子。先选数量，再选点数，可以虚张声势。下家要增加数量，或保持数量并提高点数。点“质疑”亮出全部 10 枚骰子。数量不足则质疑者得分，否则对方得分。每次查验后重掷，先得 2 分获胜。

> **示例** · 3 × 6 表示至少有 3 枚骰子是 6 点。如果你质疑后只找到 2 枚，你就得分。

`@krestikinolikigamebot bluff` · [实现代码](../app/games/duels/table.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="twenty"></a>

## 🃏 二十一点

点“我的手牌”查看自己的牌。点“要牌”抽一张，点“停牌”锁定点数。A 算 1 或 11 点，J、Q、K 算 10 点。超过 21 点就输掉这局。平局都不得分。先赢 2 局或 5 局后领先者获胜。

> **示例** · A 和 8 合计 19 点。再抽一张 5，A 改算 1 点，总计 14 点。

`@krestikinolikigamebot twenty` · [实现代码](../app/games/duels/table.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="unique"></a>

## 🔣 最小唯一数

秘密选 3 个不同的数字，范围为 1 到 9，然后确认。划掉双方都选的数字，剩下最小的数字获胜。完全相同则不得分。自己选过的数字下一轮不能用。5 轮依次奖励 1、2、1、2、3 分，总分高者胜。

> **示例** · 你选 1、2、3，对方选 1、3、4。划掉 1 和 3，你的 2 小于 4，所以你赢。

`@krestikinolikigamebot unique` · [实现代码](../app/games/duels/extra.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="balloon"></a>

## 🎈 别把气球吹爆

每人有 3 个气球。前两次充气安全。点“收下”得分并换人。爆掉的气球得 0 分。每局能用一次安全阀，保护这一次充气前的分数。每个球最多 36 分，总分高者胜。

> **示例** · 当前气球值 6 分。用安全阀充气，即使这次爆掉也能拿到 6 分。

`@krestikinolikigamebot balloon` · [实现代码](../app/games/duels/extra.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="fleet"></a>

## ⚓ 海战对决

击沉长度为 3、2、1 的三艘船。船之间斜角也不相邻。选目标射击，💥 或 ☠️ 后可再射。未命中 🔹 时切换到对手的射击记录。空白格已排除。🗺 查看自己的海图，⚓ 查看舰队坐标。仅自己可见。

> **示例** · 选第 3 行第 2 格，也就是 Б3。打中了就射击相邻格。没打中就会看到对方的射击记录。

`@krestikinolikigamebot fleet` · [实现代码](../app/games/tactics/fleet.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="courier"></a>

## 🚲 快递竞速

①送往🔵，②送往🟠。两人各自秘密选择方向，走1格或2格。点「我的路线」可查看各方向的落点。越过边界会从另一侧出现。只看落点。如果停在同一格，先交换目的地，再判断是否送达。先送达两单获胜。到第12轮时，送达较多者获胜，单数相同则平局。

> **示例** · 从А1向左走1格会到Д1。途中经过对方的位置不会交换目的地。

`@krestikinolikigamebot courier` · [实现代码](../app/games/tactics/courier.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="trail"></a>

## 🧭 寻宝冷热战

①藏宝，②从中心出发，最多走5步。每步只能横走或竖走一格。离宝藏更近时，藏宝人提示「更热」，更远时提示「更冷」。每轮可以撒谎一次。「我的日志」向寻宝人显示线索，向藏宝人显示宝藏位置。之后交换角色。先比谁找到得更快。若都没找到，结束时离宝藏更近者获胜，距离相同则平局。

> **示例** · 从В3走到В2，如果提示「更热」，宝藏可能在北边。也要考虑这次提示是否可信。

`@krestikinolikigamebot trail` · [实现代码](../app/games/tactics/trail.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="ferry"></a>

## ⛴ 末班渡轮

共5航次，总分较高者获胜。每次秘密选一艘船和1至3名乘客。表中显示座位数及每位乘客的分值。双方分别按自己的乘客人数得分。如果选了同一艘船且总人数超过座位数，两人本次都得0分。下一航次座位数可能变化。

> **示例** · B船有4个座位，每人2分。你带3人，如果对方在B船最多带1人，你就得6分。

`@krestikinolikigamebot ferry` · [实现代码](../app/games/tactics/ferry.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="fake"></a>

## 📰 真假头条

共 8 轮，每人出题 4 次、判断 4 次。出题人点「我的头条」，选择发布真话或假话。每人可发布两次假话。判断正确得 1 分，否则出题人得 1 分。每人判断时可用一次 ×2，让本轮赢家得 2 分。回答后显示解析。总分较高者获胜。

> **示例** · 如果你点「假 ×2」并且猜对了，你得2分。若头条是真的，出题人得2分。

`@krestikinolikigamebot fake` · [实现代码](../app/games/tactics/fake.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="snake"></a>

## 🐍 双蛇对决

点箭头走一格，也可以走到自己的尾尖上。吃苹果会变长。先吃到 4 个 🍎 或困住对手就赢。走满 40 步时，吃苹果多的一方获胜。

> **示例** · 蛇头右边有苹果？点 → 吃掉它，蛇就会变长。吃到 4 个苹果或困住对手即可获胜。

`@krestikinolikigamebot snake` · [实现代码](../app/games/arcade/snake.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="wave"></a>

## 🌊 心有灵犀

各自秘密输入一个能联系这两个词的新词。答案相同就一起赢。不同则成为下一轮的题目。不能重复已用的词。共 4 轮。

> **示例** · 看到「电影」和「玉米」，两人都想到「爆米花」就赢了！

`@krestikinolikigamebot wave` · [实现代码](../app/games/duels/words.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="radio"></a>

## 📡 双人电台

在8步内从А6驶入Е1港。两人都点「我的雷达」。①能看到水雷，先选相邻的一格。②能看到洋流，可以顺流再走一格，或用一次锚停在第一格，最多用3次。出发前可以免费改道。请一起核对两格，任何一格有雷都会沉船。港内没有洋流。

> **示例** · 若雷达显示А5 → Б5，只有Б5有雷时可在А5抛锚。若А5有雷，就要改道。

`@krestikinolikigamebot radio` · [实现代码](../app/games/tactics/radio.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="dig"></a>

## 🏺 考古搭档

6天内打开3座古墓中的任意2座。先商量再各选一格，双方的选择会同时揭晓。分头探查可以更快看清地图。数字表示周围八格有几座古墓，已打开的也计算在内。一人可以找到入口🏺。同一天两人点中同一座墓就能打开🏆，即使此前还没找到入口。剩余天数不足以获胜时，探险结束。

> **示例** · 一人在Б3找到🏺，第二天两人都点Б3，就能打开这座墓。

`@krestikinolikigamebot dig` · [实现代码](../app/games/tactics/dig.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="stars"></a>

## 🌌 点亮星座

在8步内点亮全部16颗星。轮流点任意一格。①翻转这一格及左右紧邻的格子，②翻转这一格及上下紧邻的格子。圆点会亮起，星星会熄灭。靠近边界时可能只翻转两格。记得一起规划。

> **示例** · ①点Б2会翻转А2、Б2和В2。②点同一格会翻转Б1、Б2和Б3。

`@krestikinolikigamebot stars` · [实现代码](../app/games/tactics/stars.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="fifth"></a>

## 🔠 第五个字母

交换各自的提示。共 3 轮测试，双方各选一组字。意见不同时听队长的，轮流当队长。每找出一个新字就记一次，字的位置仍未知。至少找出 3 个不同的字，最后两人都要选对答案。

> **示例** · 如果测试发现「明」和「月」，这两个字都在答案里，但位置还不确定。

`@krestikinolikigamebot fifth` · [实现代码](../app/games/tactics/fifth.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="slide"></a>

## 🔢 数字华容道 3×3

在步数用完前排出 1 2 3 / 4 5 6 / 7 8 □。轮流点带箭头的方块，把它滑到空格里。绿色表示位置正确。

> **示例** · 如果 8 在空格左侧，点「8 →」就能把它向右滑动。最后要让右下角空着。

`@krestikinolikigamebot slide` · [实现代码](../app/games/arcade/slide.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="pipes"></a>

## 🚰 接水管

在步数用完前把 💧 和 🌱 连起来，水要流经全部 16 格。每点一次水管，它会顺时针旋转 90°。两端的箭头标出接口方向。蓝色表示水流。

> **示例** · 点一下横管就能把它转成竖管。如果水已流到 🌱，但有些管子还是干的，就要改道让水也流经它们。

`@krestikinolikigamebot pipes` · [实现代码](../app/games/arcade/pipes.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="keys"></a>

## 🔑 两把钥匙

点「我的钥匙」，把线索和已知的字告诉搭档。轮流猜，共 4 次。每次猜错揭开一个字，猜错两次再加一条提示。基础分 100，每错一次扣 20，第一分钟内答对还有时间奖励。

> **示例** · 一人看到「关于学习」，另一人看到「复习旧知识能有新体会」。交换提示字，试试「温故而知新」。

`@krestikinolikigamebot keys` · [实现代码](../app/games/duels/words.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="letters"></a>

## 🔤 字母猎手

点选一个字。每出现一次得 1 分，然后换对方。每人可猜整词两次。猜对时，每个未揭开的字值 1 分，另加 1 分。最终总分更高的人获胜。

> **示例** · 所选的字出现两次就得 2 分。还剩 3 个空格时猜对整个词可得 4 分。

`@krestikinolikigamebot letters` · [实现代码](../app/games/duels/words.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)

<a id="clues"></a>

## 💡 三条线索

轮流猜名词。每个词共有 3 次机会。猜错会解锁新提示，第三次猜错公布答案。5 道题中答对 3 道就赢。

> **示例** · 提示为「有七种颜色」，有两个空格。试试「彩虹」。

`@krestikinolikigamebot clues` · [实现代码](../app/games/duels/words.py) · [↑ 游戏目录](../CATALOG.zh-CN.md)
