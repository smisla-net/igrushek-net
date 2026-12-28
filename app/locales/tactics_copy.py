"""Catalogue descriptions, rules and worked examples for the tactical games."""

COPY = {
    "fleet": {
        "en": (
            "Fleet Duel",
            "Find and sink three ships before your opponent sinks yours.",
            (
                "Each fleet has ships of 3, 2 and 1 squares. They never touch, even diagonally. "
                "Tap a dot to fire. A hit 💥 or a sinking ☠️ gives you another shot. "
                "A miss 🔹 passes the turn and switches the board to the other player's shots. "
                "Blank squares are known water. My map and My fleet show only your own ships. "
                "Sink all three enemy ships to win."
            ),
            "If you hit В2, try В1, В3, Б2 or Г2 next. A ship cannot run diagonally.",
        ),
        "zh": (
            "海战对决",
            "抢先击沉对方的三艘船。",
            (
                "每人有三艘船，分别占3格、2格和1格。船之间不能相邻，斜角也不行。点圆点开火。"
                "命中💥或击沉☠️后可以继续射击。打空🔹后轮到对方，棋盘会切换为对方的射击记录。"
                "空白格是已排除的水域。「我的海图」和「我的舰队」只向你显示自己的船。先击沉对方全部三艘船就赢了。"
            ),
            "命中В2后，可以试试В1、В3、Б2或Г2。船不会斜着摆放。",
        ),
    },
    "radio": {
        "en": (
            "Two Radio Operators",
            "Compare your charts to steer past mines and currents together.",
            (
                "Sail from А6 to port Е1 in 8 moves. Both tap My radar. ① sees mines and picks a neighboring "
                "square. ② sees currents and can drift one more square, spend one of 3 anchors to stop on "
                "the first square, or change course for free. Check both squares together. "
                "A mine on either square sinks you. There is no drift in port."
            ),
            (
                "For А5 → Б5, check both squares. If only Б5 is mined, drop anchor at А5. "
                "If А5 is mined, change course."
            ),
        ),
        "zh": (
            "双人电台",
            "一起核对水雷图和洋流图，把船开进港口。",
            (
                "在8步内从А6驶入Е1港。两人都点「我的雷达」。①能看到水雷，先选相邻的一格。"
                "②能看到洋流，可以顺流再走一格，或用一次锚停在第一格，最多用3次。"
                "出发前可以免费改道。请一起核对两格，任何一格有雷都会沉船。港内没有洋流。"
            ),
            "若雷达显示А5 → Б5，只有Б5有雷时可在А5抛锚。若А5有雷，就要改道。",
        ),
    },
    "capture": {
        "en": (
            "Territory Clash",
            "Claim squares and turn neighboring pieces your color.",
            (
                "① plays 🔵 and ② plays 🟠. Choose a + next to your territory. You take that square "
                "and any enemy pieces directly above, below, left or right. Forts 🏰 never change color. "
                "If you have no move, your turn passes. When neither player can move, most squares wins."
            ),
            "Claim Б2 next to an enemy piece on В2. You gain two squares. A diagonal piece on В3 stays put.",
        ),
        "zh": (
            "领地争夺",
            "占领空格，把相邻的对方棋子变成自己的颜色。",
            (
                "①用🔵，②用🟠。点己方领地旁的加号，占领这一格，并把上、下、左、右四格里的对方棋子变成自己的颜色。"
                "城堡🏰不会变色。无处可走时自动跳过。双方都无法落子时，占格多的一方获胜。"
            ),
            "点Б2，如果В2是对方的普通棋子，你就多占两格。斜对角的В3不会变色。",
        ),
    },
    "courier": {
        "en": (
            "Courier Race",
            "Deliver two orders. Land together and your destinations swap.",
            (
                "① delivers to 🔵 and ② to 🟠. Both secretly choose an arrow to move 1 or 2 squares. "
                "Check My route for destinations. Cross an edge to reappear on the opposite side. "
                "Only the landing square counts. Land together and you swap destinations before deliveries "
                "are checked. First to 2 deliveries wins. After 12 rounds, the higher total wins. Ties are draws."
            ),
            "Move left from А1 by one square to reach Д1. Passing another courier on the way is safe.",
        ),
        "zh": (
            "快递竞速",
            "抢先送达两单。停在同一格会交换目的地。",
            (
                "①送往🔵，②送往🟠。两人各自秘密选择方向，走1格或2格。点「我的路线」可查看各方向的落点。"
                "越过边界会从另一侧出现。只看落点。如果停在同一格，先交换目的地，再判断是否送达。"
                "先送达两单获胜。到第12轮时，送达较多者获胜，单数相同则平局。"
            ),
            "从А1向左走1格会到Д1。途中经过对方的位置不会交换目的地。",
        ),
    },
    "mines": {
        "en": (
            "Minefield Duel",
            "Use the numbers to find safe squares and flag suspected mines.",
            (
                "Tap a dot. Your first move is safe. Score +1 per safe move, even for a whole area, "
                "or −2 for a mine. Numbers count adjacent mines, including diagonals and explosions. "
                "Tap Flag, then a dot or flag to place or remove a shared marker for free. Up to 6 flags. "
                "If none of the dots are free, the oldest flag comes off. When all mines or all safe squares "
                "are open, high score wins."
            ),
            "A 2 touches one exploded mine and two covered squares. Exactly one of those squares is mined.",
        ),
        "zh": (
            "双人扫雷",
            "看数字找出安全格，用旗子标记疑似地雷。",
            (
                "点圆点翻格，第一步安全。每次安全翻格加1分，即使翻开整片也只加1分。踩雷扣2分。"
                "数字计算周围八格的地雷，包括已爆炸的。点「插旗」，再点圆点或旗子可放置或移除共享旗子，不消耗回合。"
                "最多6面旗。如果没有可点的圆点，会自动撤下最早的旗子。翻完所有雷或所有安全格后，得分高者获胜。"
            ),
            "数字2旁有一颗已爆的雷和两个未翻开的格子。这两个格子中恰有一个有雷。",
        ),
    },
    "trail": {
        "en": (
            "Hot on the Trail",
            "Find the treasure in five steps. One clue may be a lie.",
            (
                "① hides the treasure, then ② starts in the center and has 5 steps. Move one square "
                "horizontally or vertically. The hider says warmer if the path got shorter, colder if longer. "
                "The hider can lie once per hunt. My journal shows clues to the seeker and the hiding place "
                "to the hider. Switch roles. Faster find wins. If both miss, closer finish wins. Ties are draws."
            ),
            "From В3 to В2, a warmer clue points north. Check your other clues before trusting it.",
        ),
        "zh": (
            "寻宝冷热战",
            "五步之内找到宝藏。线索中可能有一句假话。",
            (
                "①藏宝，②从中心出发，最多走5步。每步只能横走或竖走一格。离宝藏更近时，藏宝人提示「更热」，更远时提示「更冷」。"
                "每轮可以撒谎一次。「我的日志」向寻宝人显示线索，向藏宝人显示宝藏位置。之后交换角色。先比谁找到得更快。"
                "若都没找到，结束时离宝藏更近者获胜，距离相同则平局。"
            ),
            "从В3走到В2，如果提示「更热」，宝藏可能在北边。也要考虑这次提示是否可信。",
        ),
    },
    "dig": {
        "en": (
            "Archaeologists",
            "Find two tombs and dig together to open them.",
            (
                "Open any 2 of 3 tombs in 6 days. Each day both players secretly pick a square. "
                "Split up to survey more ground. A number counts nearby tombs, including diagonals "
                "and opened tombs. One explorer finds an entrance 🏺. Both picking the same tomb on the "
                "same day opens it 🏆, even if it was hidden. The expedition ends when too few days remain."
            ),
            "If one player finds 🏺 at Б3, both choose Б3 the next day to open the tomb.",
        ),
        "zh": (
            "考古搭档",
            "找到两座古墓，一起挖掘才能打开。",
            (
                "6天内打开3座古墓中的任意2座。每天两人秘密各选一格。分头探查可以更快看清地图。"
                "数字表示周围八格有几座古墓，已打开的也计算在内。一人可以找到入口🏺。同一天两人点中同一座墓就能打开🏆，"
                "即使此前还没找到入口。剩余天数不足以获胜时，探险结束。"
            ),
            "一人在Б3找到🏺，第二天两人都点Б3，就能打开这座墓。",
        ),
    },
    "ferry": {
        "en": (
            "Last Ferry",
            "Choose a ferry in secret. Overload it and you both score zero.",
            (
                "Score the most points over 5 trips. Secretly choose a ferry and 1 to 3 passengers each trip. "
                "The board shows seats and points per passenger. You each earn points for your own passengers "
                "unless you pick the same ferry and exceed its capacity. Then you both score 0. "
                "Seat counts may change each trip."
            ),
            "Ferry B has 4 seats at 2 points each. Taking 3 passengers scores 6 if your rival brings at most 1 on B.",
        ),
        "zh": (
            "末班渡轮",
            "秘密选择渡轮。如果超载，两人都得零分。",
            (
                "共5航次，总分较高者获胜。每次秘密选一艘船和1至3名乘客。表中显示座位数及每位乘客的分值。"
                "双方分别按自己的乘客人数得分。如果选了同一艘船且总人数超过座位数，两人本次都得0分。下一航次座位数可能变化。"
            ),
            "B船有4个座位，每人2分。你带3人，如果对方在B船最多带1人，你就得6分。",
        ),
    },
    "stars": {
        "en": (
            "Constellations",
            "Light 16 stars with alternating horizontal and vertical pulses.",
            (
                "Light every star in 8 moves. Take turns tapping any square. ① flips it and its immediate "
                "neighbors to the left and right. ② flips it and its neighbors above and below. "
                "Dots light up and stars go dark. At an edge you may flip only two squares. Plan together."
            ),
            "① tapping Б2 flips А2, Б2 and В2. For ② the same tap flips Б1, Б2 and Б3.",
        ),
        "zh": (
            "点亮星座",
            "两人轮流横向和纵向翻转格子，点亮全部16颗星。",
            (
                "在8步内点亮全部16颗星。轮流点任意一格。①翻转这一格及左右紧邻的格子，②翻转这一格及上下紧邻的格子。"
                "圆点会亮起，星星会熄灭。靠近边界时可能只翻转两格。记得一起规划。"
            ),
            "①点Б2会翻转А2、Б2和В2。②点同一格会翻转Б1、Б2和Б3。",
        ),
    },
    "fifth": {
        "en": (
            "The Fifth Letter",
            "Compare clues and uncover a five-letter Russian word together.",
            (
                "Find a Russian word with 5 different letters. Share your private clues. In each of 3 rounds, "
                "both choose a word to test. If you disagree, the captain decides. You take turns as captain. "
                "Matching letters appear in alphabetical order. Each new match scores 1, including clue letters "
                "only when tested. Score 3 to reach the final. Both must then pick the correct word."
            ),
            "If a test reveals Б and Л, both letters are in the answer. They can appear in any position.",
        ),
        "zh": (
            "第五个字母",
            "交换提示，一起猜出由五个不同字母组成的俄语单词。",
            (
                "答案是由5个不同字母组成的俄语单词。先交流各自的提示。共3轮，每轮两人各选一个词来测试。"
                "若选择不同，以本轮队长为准，两人轮流当队长。与答案相同的字母会按字母表顺序显示。每找出一个新字母得1分，"
                "提示中的字母也要经测试才得分。满3分进入决赛，两人都选中答案才能获胜。"
            ),
            "如果测试发现Б和Л，这两个字母一定在答案里，但位置还不确定。",
        ),
    },
    "fake": {
        "en": (
            "Fact or Fake",
            "Publish a headline or decide whether your rival is bluffing.",
            (
                "Over 8 rounds each player writes 4 headlines and checks 4. The writer taps My headlines "
                "and publishes a fact or a fake. Each player can publish 2 fakes. The checker earns a point "
                "for a correct verdict. A wrong verdict gives the writer the point. Each checker may play ×2 "
                "once to double the stakes for both. An explanation follows each answer. Highest score wins."
            ),
            "If you spot a false claim and tap False ×2, you score 2. If it was true, the writer scores 2.",
        ),
        "zh": (
            "真假头条",
            "发布一条头条，或判断对方的结论是否可信。",
            (
                "共8轮，每人轮流出题4次、判断4次。出题人点「我的头条」，选择发布真话或假话。每人可发布2次假话。"
                "判断正确得1分，判断错误则出题人得1分。每人当判断者时可用一次×2，让双方本轮的分值翻倍。"
                "回答后显示解析。总分较高者获胜。"
            ),
            "如果你点「假 ×2」并且猜对了，你得2分。若头条是真的，出题人得2分。",
        ),
    },
}

PRIVATE_RULES = {
    "en": (
        "🔎 Tap dots. The first move is safe. Score +1 per safe move, even for a whole area. A mine costs 2. "
        "Numbers count nearby mines, including diagonals and explosions.\n"
        "🔒 After move one, tap Predict and a dot for one private flag per turn. Each player gets up to "
        "6 permanent flags. Both can open any dot.\n"
        "🏆 When all mines or all safe squares are open, score +1 per correct flag and −1 per mistake. "
        "High score wins."
    ),
    "zh": (
        "🔎 点圆点翻格，第一步安全。每次安全翻格加1分，翻开整片也只加1分，踩雷扣2分。数字包括周围八格内已爆的雷。\n"
        "🔒 第一步后，每回合可先点「预测」再点圆点，放一面私人旗。每人最多预测6次，不能修改。两人都能翻开任意圆点。\n"
        "🏆 翻完所有雷或所有安全格后，每猜对一格加1分，猜错扣1分。得分高者获胜。"
    ),
}
