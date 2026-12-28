"""Catalogue copy for two-player games. Examples describe visible actions only."""

COPY = {
    "rps": {
        "en": (
            "Rock, Paper, Scissors",
            "Pick a secret gesture. First to 3 points wins.",
            (
                "Tap a gesture. Both picks appear together. Rock beats scissors, scissors beat paper, "
                "and paper beats rock. A win earns 1 point. A tie earns none. First to 3 wins, "
                "or the higher score after 9 rounds."
            ),
            "You pick paper and your rival picks rock. Paper covers rock, so you get 1 point.",
        ),
        "zh": (
            "石头剪刀布",
            "各自秘密出拳，先得 3 分就赢。",
            "点选手势，双方选好后一起揭晓。石头赢剪刀，剪刀赢布，布赢石头。赢一轮得 1 分，平手都不得分。先得 3 分获胜，打满 9 轮则比总分。",
            "你出布，对方出石头。布包住石头，你得 1 分。",
        ),
    },
    "elements": {
        "en": (
            "Five Elements",
            "Each element beats two others. Guess your rival’s pick.",
            (
                "Choose in secret. The element on the left beats both on the right. "
                "Win 1 point per round, none for ties. First to 3 wins, or lead after 9 rounds.\n"
                "• 🔥 → 🌿 ❄️\n• 💧 → 🔥 🪨\n• 🌿 → 💧 🪨\n• ❄️ → 💧 🌿\n• 🪨 → 🔥 ❄️"
            ),
            "Fire beats forest and ice, but loses to water and rock.",
        ),
        "zh": (
            "五种元素",
            "每种元素都克制另外两种。猜猜对方会选什么。",
            (
                "双方秘密选择，左边的元素能赢右边两种。每赢一轮得 1 分，平手都不得分。先得 3 分或 9 轮后分数更高者获胜。\n"
                "• 🔥 → 🌿 ❄️\n• 💧 → 🔥 🪨\n• 🌿 → 💧 🪨\n• ❄️ → 💧 🌿\n• 🪨 → 🔥 ❄️"
            ),
            "火能赢森林和冰，却会输给水和岩石。",
        ),
    },
    "bullets": {
        "en": (
            "Three Shots",
            "Load, fire or block. Catch your rival while they reload.",
            (
                "Both pick secretly. Load adds 1 round of ammo, up to 3. Fire costs 1 and beats Load. "
                "Two shots cancel out. Shield blocks a shot and cannot be used twice in a row. "
                "A hit wins the game. No hits in 12 rounds means a draw."
            ),
            "You load while your rival shields. You now have 1 shot and they cannot shield next round.",
        ),
        "zh": (
            "三发子弹",
            "装弹、开火或防守。趁对方装弹时命中就赢。",
            "双方秘密选择。装弹增加 1 发子弹，最多 3 发。开火消耗 1 发，对方若在装弹，你就获胜。双方同时开火则抵消。盾牌能挡住子弹，不能连续两轮使用。12 轮都未命中则平局。",
            "你装弹，对方用盾。下一轮你有 1 发子弹，对方暂时不能用盾。",
        ),
    },
    "auction": {
        "en": (
            "Secret Auction",
            "Spend 100 coins across seven lots to score the most points.",
            (
                "Bid secretly or tap 0 to pass. Only the higher bidder pays and scores the lot’s points. "
                "Equal bids cancel the sale. After 7 lots or when both run out of coins, high score wins. "
                "Spare coins break a tie."
            ),
            "You bid 12, your rival bids 8. You pay 12 for the lot. Your rival keeps all their coins.",
        ),
        "zh": (
            "隐秘拍卖",
            "用 100 枚金币竞拍 7 件物品，争取最高总分。",
            "秘密出价，点 0 跳过。只有出价更高的人付款并得到物品的分数。同价则流拍。拍完 7 件，或双方金币都用完时，总分高者获胜。分数相同则比剩余金币。",
            "你出 12，对方出 8。你付 12 并得分，对方不用付款。",
        ),
    },
    "tug": {
        "en": (
            "Tug of War",
            "Pull the flag your way. Make 15 energy last for 7 rounds.",
            (
                "One player pulls left, the other right. Secretly spend 0 to 5 energy. Both pay, "
                "and the flag moves one step toward the higher bid. Reach your edge or lead after 7 rounds "
                "or when both run out. A centered flag means a draw."
            ),
            "Spend 3 against 2. Both pay their bids and the flag moves one step toward you.",
        ),
        "zh": (
            "拔河",
            "用 15 点体力把旗子拉到自己一侧，最多 7 轮。",
            "双方各拉一边。每轮秘密投入 0 到 5 点体力，双方都要扣除。旗子朝投入较多的一方移动一格。拉到己方边缘立即获胜。7 轮结束或双方耗尽体力时，旗子在哪边，哪边就赢。居中则平局。",
            "你用 3 点，对方用 2 点。双方各扣相应体力，旗子向你移动一格。",
        ),
    },
    "cipher": {
        "en": (
            "Three Digits",
            "Guess your rival’s three-digit code before they guess yours.",
            (
                "Each player has a secret code. Tap 3 distinct digits from 1 to 6 to guess your rival’s. "
                "The third tap submits it. Green counts exact matches, blue counts correct digits elsewhere. "
                "You each get 7 tries. Solve on the same turn number for a draw."
            ),
            "Code 123, guess 142. Green 1 for the first digit, blue 1 for the 2 in the wrong place.",
        ),
        "zh": (
            "三位密码",
            "抢在对方之前猜出对方的三位密码。",
            "每人有一个秘密密码。从 1 到 6 依次选 3 个不同数字，点第三个就会提交。绿色表示数字和位置都对，蓝色表示数字对但位置错。每人最多猜 7 次。双方用相同次数猜中则平局。",
            "密码是 123，猜 142。1 的位置对，2 的位置错，所以绿色 1，蓝色 1。",
        ),
    },
    "wave": {
        "en": (
            "In Sync",
            "Think of the same Russian word without discussing it.",
            (
                "Look at the pair and each submit a new Russian word in secret. A match wins for both of you. "
                "If you differ, your answers become the next pair. No repeats. You have 4 rounds. "
                "Use 2 to 20 Russian letters. Е and Ё count as one letter."
            ),
            "For кино (cinema) and кукуруза (corn), you both choose попкорн (popcorn). You win!",
        ),
        "zh": (
            "心有灵犀",
            "不商量，看两个俄语词，想出同一个俄语答案。",
            "各自秘密输入一个能联系这两个词的新俄语词。答案相同就一起赢，不同则成为下一轮的题目。不能重复用过的词。共 4 轮，每词 2 到 20 个俄语字母，Е 和 Ё 视为相同。",
            "看到 кино（电影）和 кукуруза（玉米），两人都输入 попкорн（爆米花），就赢了！",
        ),
    },
    "keys": {
        "en": (
            "Two Keys",
            "Share private clues and solve a Russian word together.",
            (
                "Each tap My key to see your own letter and clue. Share them in chat. Take turns guessing "
                "one Russian word in 4 tries. Each miss reveals a letter, the second adds a clue. "
                "Start at 100 points, lose 20 per miss, and get 1 extra per second left in the first minute."
            ),
            "You see “On a hike” and your partner sees “Helps you stay on course”. Compare letters and guess.",
        ),
        "zh": (
            "两把钥匙",
            "交换各自的秘密提示，一起猜一个俄语词。",
            "分别点“我的钥匙”查看自己的字母和提示，在聊天中分享。轮流猜同一个俄语词，共 4 次。每猜错一次会揭开一个字母，第二次还会给出提示。初始 100 分，每错一次扣 20 分，首分钟每剩一秒加 1 分。",
            "你看到“徒步旅行时”，搭档看到“帮你不迷路”。对照各自的字母，一起猜答案。",
        ),
    },
    "clues": {
        "en": (
            "Three Clues",
            "Use the clues to solve 3 of 5 Russian words together.",
            (
                "Take turns guessing a Russian noun in its dictionary form. Share 3 tries per word. "
                "A miss reveals another clue. After 3 misses you see the answer. Solve 3 words to win, "
                "or miss 3 words to lose. Е and Ё count as one letter."
            ),
            "A clue says “Falls from the sky”. Check the length before submitting a Russian noun.",
        ),
        "zh": (
            "三条线索",
            "轮流看提示，用俄语答对 5 个词中的 3 个。",
            "轮流输入俄语名词的词典形式。每个词共有 3 次机会。猜错会解锁新提示，第三次猜错公布答案。猜对 3 个词就赢，错过 3 个词就输。Е 和 Ё 视为相同。",
            "提示是“从天而降”。提交俄语名词前，先核对字母数。",
        ),
    },
    "letters": {
        "en": (
            "Letter Hunt",
            "Reveal Russian letters for points or guess the whole word.",
            (
                "Tap a Russian letter. Score 1 point each time it appears, then pass the turn. "
                "You can guess the whole Russian word twice. A correct answer earns 1 per hidden letter "
                "plus 1 bonus point. High score wins even if the other player solves it. Е and Ё match."
            ),
            "If your letter appears twice, you get 2 points. Solving with 3 blanks left earns 4 points.",
        ),
        "zh": (
            "字母猎手",
            "找出俄语字母得分，也可以直接猜整个俄语词。",
            "点选俄语字母。每出现一次得 1 分，然后换对方。每人可以猜整个俄语词两次。猜对时，每个未揭开的字母值 1 分，另加 1 分。最终总分更高的人获胜，即使是对方猜出了词。Е 和 Ё 视为相同。",
            "选的字母出现两次就得 2 分。还剩 3 个空格时猜对整个词可得 4 分。",
        ),
    },
    "pairs": {
        "en": (
            "Find a Pair",
            "Match two pictures to claim a pair and play again.",
            (
                "Tap two cards. A match gives you the pair and another turn. A miss passes the turn. "
                "Your rival can reopen either card. Find more pairs in 36 shared attempts or before all "
                "8 pairs are gone."
            ),
            "Card 3 and card 9 both show a cherry. Take the pair, then choose your next card.",
        ),
        "zh": (
            "翻牌配对",
            "翻出相同的两张牌，拿走这一对并继续行动。",
            "点开两张牌。图案相同就收下并继续翻，不同则换人。对方可以重新翻刚才的牌。双方合计尝试 36 次或找完 8 对后，配对更多的人赢。",
            "3 号和 9 号都是樱桃。你拿走这一对，再翻一张牌。",
        ),
    },
    "nim": {
        "en": (
            "The Last Match",
            "Take 1 to 3 matches. Leave the last one to your rival.",
            (
                "Choose a single row and take 1 to 3 matches. You must take at least one. "
                "Whoever takes the very last match on the board loses."
            ),
            "B −2 removes two matches from row B. If B holds 6, it will have 4 left.",
        ),
        "zh": (
            "最后一根火柴",
            "每次拿 1 到 3 根火柴，把最后一根留给对方。",
            "选一行拿走 1 到 3 根火柴，不能跳过，也不能跨行。拿走全场最后一根火柴的人输。",
            "点 B −2 会从 B 行拿走两根。原来有 6 根，就剩 4 根。",
        ),
    },
    "bluff": {
        "en": (
            "Dice Bluff",
            "Five dice each. Raise the bid or call your rival’s bluff.",
            (
                "Each player sees 5 of the 10 dice. Bid a quantity, then a face. Bluff if you like. "
                "Raise the quantity or keep it and raise the face. Tap Challenge to reveal all dice. "
                "If the count falls short, you score. Otherwise your rival scores. Reroll after each check. First to 2 wins."
            ),
            "3 × 6 claims at least three sixes in total. If you challenge and find only two, you score.",
        ),
        "zh": (
            "骰子吹牛",
            "各有 5 枚秘密骰子。提高叫数，还是质疑对方？",
            "你只能看到自己的 5 枚骰子。先选数量，再选点数，可以虚张声势。下家要增加数量，或保持数量并提高点数。点“质疑”亮出全部 10 枚骰子。数量不足则质疑者得分，否则对方得分。每次查验后重掷，先得 2 分获胜。",
            "3 × 6 表示至少有 3 枚骰子是 6 点。如果你质疑后只找到 2 枚，你就得分。",
        ),
    },
    "twenty": {
        "en": (
            "Twenty-One",
            "Beat your rival’s total without going over 21.",
            (
                "Tap My hand to see your private cards. Hit to draw, Stand to keep your total. "
                "Aces count as 1 or 11, face cards as 10. Going over 21 loses the hand. "
                "Ties score nothing. Win 2 hands or lead after 5 deals."
            ),
            "An ace and an 8 make 19. Drawing a 5 changes the ace to 1, so your new total is 14.",
        ),
        "zh": (
            "二十一点",
            "争取比对方的点数高，但不要超过 21 点。",
            "点“我的手牌”查看自己的牌。点“要牌”抽一张，点“停牌”锁定点数。A 算 1 或 11 点，J、Q、K 算 10 点。超过 21 点就输掉这局。平局都不得分。先赢 2 局或 5 局后领先者获胜。",
            "A 和 8 合计 19 点。再抽一张 5，A 改算 1 点，总计 14 点。",
        ),
    },
    "unique": {
        "en": (
            "Lowest Unique",
            "Pick three numbers. The lowest unmatched number wins.",
            (
                "Secretly pick 3 different numbers from 1 to 9 and confirm. Cancel numbers you both picked. "
                "The lowest remaining number wins the round. Identical sets score nothing. Your picks sit out "
                "the next round. Prizes are 1, 2, 1, 2 and 3 points. High score wins."
            ),
            "Choose 1, 2, 3 against 1, 3, 4. Cancel 1 and 3. Your 2 beats 4.",
        ),
        "zh": (
            "最小唯一数",
            "各选 3 个数。未重复的最小数字赢得这一轮。",
            "秘密选 3 个不同的数字，范围为 1 到 9，然后确认。划掉双方都选的数字，剩下最小的数字获胜。完全相同则不得分。自己选过的数字下一轮不能用。5 轮依次奖励 1、2、1、2、3 分，总分高者胜。",
            "你选 1、2、3，对方选 1、3、4。划掉 1 和 3，你的 2 小于 4，所以你赢。",
        ),
    },
    "balloon": {
        "en": (
            "Don’t Pop It",
            "Pump for points and bank them before the balloon pops.",
            (
                "Each player gets 3 balloons. The first 2 pumps are safe. Bank to score and pass the turn. "
                "A pop scores 0 for that balloon. Use the valve once per game to protect your current points "
                "on one pump. Each balloon is worth up to 36. High total wins."
            ),
            "You have 6 points at stake. Pump with the valve. If it pops, you still bank 6.",
        ),
        "zh": (
            "别把气球吹爆",
            "给气球充气，在它爆掉前收下分数。",
            "每人有 3 个气球。前两次充气安全。点“收下”得分并换人。爆掉的气球得 0 分。每局能用一次安全阀，保护这一次充气前的分数。每个球最多 36 分，总分高者胜。",
            "当前气球值 6 分。用安全阀充气，即使这次爆掉也能拿到 6 分。",
        ),
    },
}
