"""Board and arcade catalogue. Examples are hypothetical, independent of the current deal."""

type _Card = tuple[str, str, str, str]


def _lines(size: int, target: int, en_title: str, zh_title: str, en_example: str, zh_example: str):
    return {
        "en": (
            en_title,
            f"Line up {target} marks on a {size}×{size} board.",
            f"① plays ❌, ② plays ⭕. Tap · to place a mark. Get {target} or more in a row across, down or diagonally. A full board with no winning line is a draw.",
            en_example,
        ),
        "zh": (
            zh_title,
            f"在 {size}×{size} 的棋盘上，让 {target} 枚棋子连成一线。",
            f"① 用 ❌，② 用 ⭕。点 · 落子。横、竖或斜向连成至少 {target} 子就赢。棋盘下满仍未分出胜负则为平局。",
            zh_example,
        ),
    }


COPY: dict[str, dict[str, _Card]] = {
    "ttt": _lines(
        3,
        3,
        "Tic-Tac-Toe",
        "井字棋",
        "If you hold two opposite corners, tap the empty center to win on the diagonal.",
        "如果你已占据两个对角，点空着的中心格就能斜向连成三子。",
    ),
    "tttfour": _lines(
        4,
        4,
        "Tic-Tac-Toe 4×4",
        "井字棋 4×4",
        "Three crosses across the top are not enough. Tap the last empty spot in that row to win.",
        "第一行已有三个叉？点这一行最后一个空格，连成四子才算赢。",
    ),
    "tttfive": _lines(
        5,
        4,
        "Tic-Tac-Toe 5×5",
        "井字棋 5×5",
        "Marks in columns 2, 3, 4 and 5 of the same row win. Column 1 can stay empty.",
        "同一行的第 2、3、4、5 格连成四子就赢，第一格可以留空。",
    ),
    "gomoku": _lines(
        8,
        5,
        "Gomoku",
        "五子棋",
        "Four of your marks in a diagonal? Tap an empty spot at either end to make five in a row.",
        "斜线上已有四子相连？点两端任意一个空位就能连成五子。",
    ),
    "echo": {
        "en": (
            "Fading Tic-Tac-Toe",
            "Line up three marks before your oldest one disappears.",
            "Tap · to get 3 in a row, diagonals included. Your fourth mark removes your oldest one, shown in yellow (× or ○). Draw if a position occurs 3 times or after 60 moves.",
            "If your ❌ on a1 is yellow, it will disappear when you place your next mark. Plan a line without it.",
        ),
        "zh": (
            "消失井字棋",
            "趁最早的棋子还没消失，抢先连成三子。",
            "点 · 落子，横、竖或斜向连成三子就赢。下第四子时，最早的一子会消失。它在棋盘上标为黄色，按钮显示 × 或 ○。同一局面出现三次或走满 60 步则为平局。",
            "如果 a1 的 ❌ 变黄，你下次落子时它就会消失。想想不用它怎么连成三子。",
        ),
    },
    "misere": {
        "en": (
            "Reverse Tic-Tac-Toe",
            "Avoid making a line of three of your own marks.",
            "① plays ❌, ② plays ⭕. Tap · to place a mark. The first to make a line of three loses, even on a diagonal. A full board with no line is a draw.",
            "Already have two crosses in the top row? A third there loses the game. Tap a spot in another row.",
        ),
        "zh": (
            "反向井字棋",
            "别让自己的三枚棋子连成一线。",
            "① 用 ❌，② 用 ⭕。点 · 落子。谁先把自己的三枚棋子连成一线谁就输，斜线也算。棋盘下满仍未连成三子则为平局。",
            "第一行已有两个叉？再下一个叉就输了。点其他行的空格吧。",
        ),
    },
    "four": {
        "en": (
            "Four in a Row",
            "Drop discs into columns to line up four.",
            "① plays 🔴, ② plays 🟡. Tap a column number. Your disc drops to the bottom or lands on another disc. Line up 4 of your discs across, down or diagonally.",
            "Tap 3 to drop your disc into the third column. If a disc is at the bottom, yours lands right on top.",
        ),
        "zh": (
            "四子连珠",
            "选一列落子，抢先连成四子。",
            "① 用 🔴，② 用 🟡。点列号，棋子会落到底部或叠在另一枚棋子上。横、竖或斜向连成四子就赢。",
            "点 3，棋子会落入第三列。如果底部已有一枚棋子，新棋子就会叠在它上面。",
        ),
    },
    "draughts": {
        "en": (
            "Russian Checkers",
            "Capture or block all opposing pieces.",
            "Leave your rival no moves. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. Reach the far row to crown at once. Kings slide along diagonals.",
            "Tap a white piece, then a green square. If you can jump over an opposing piece, you must capture.",
        ),
        "zh": (
            "俄式跳棋",
            "吃光对方的棋子，或让对方无路可走。",
            "先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。到达底线立即升为王棋，可沿斜线走任意格。让对手无棋可走就赢。",
            "点一枚白棋，再点斜向的绿色格。如果能跳过对方的棋子，就必须跳吃。",
        ),
    },
    "giveaway": {
        "en": (
            "Giveaway Checkers",
            "Win by losing all your pieces or running out of moves.",
            "Lose all your pieces or get blocked. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. Crown at once on the far row. Kings slide diagonally.",
            "Offer your last piece where your rival can jump it. Captures are compulsory, so you win if they take it.",
        ),
        "zh": (
            "反向跳棋",
            "让对手吃光你的棋子，或让自己无路可走。",
            "先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。到达底线立即升为王棋，可沿斜线走任意格。己方没棋或无路可走就赢。",
            "把最后一枚棋子送到对手能跳吃的位置。有子必吃，对方吃掉它你就赢了。",
        ),
    },
    "pool": {
        "en": (
            "Pool Checkers",
            "Black starts. Crowning happens only at the end of a turn.",
            "Leave your rival no moves. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. End on the far row to earn a king. Kings slide along diagonals.",
            "Jump onto the far row, then jump back off it in the same turn. Your piece stays uncrowned.",
        ),
        "zh": (
            "美式普尔跳棋",
            "黑棋先走。回合结束时停在底线才能升王。",
            "先点棋子，再点 🟢。沿斜线前进，有子必吃，能连跳就必须继续，也能往后吃。回合结束时停在底线才升为王棋，可沿斜线走任意格。让对手无棋可走就赢。",
            "如果你跳到底线后，在同一回合又跳了回来，这枚棋子就不会升王。",
        ),
    },
    "reversi": {
        "en": (
            "Reversi",
            "Trap opposing discs between yours to flip them.",
            "① plays ⚫, ② plays ⚪. Tap 🟢 to flip all discs trapped between yours in a straight line, including diagonals. No move means a pass. Win by finishing with more discs.",
            "Playing black? Tap 🟢 in ⚫ ⚪ 🟢. The white disc flips, giving you ⚫ ⚫ ⚫.",
        ),
        "zh": (
            "黑白棋",
            "用自己的棋子夹住对方的棋子，把它们翻成己方颜色。",
            "① 用 ⚫，② 用 ⚪。点 🟢 落子，翻转横、竖或斜向被你夹住的所有对方棋子。无处落子就跳过一回合。结束时棋子多的一方获胜。",
            "你执黑棋时，点 ⚫ ⚪ 🟢 中的 🟢，白棋就会翻面，变成 ⚫ ⚫ ⚫。",
        ),
    },
    "boxes": {
        "en": (
            "Dots and Boxes",
            "Join two dots. Close a box to play again.",
            "Tap + between two dots to draw a line. Each box you close earns a point and you go again. One line can close two boxes. Whoever closes more boxes wins.",
            "See a box with three sides? Tap + on the missing side to score a point and take another turn.",
        ),
        "zh": (
            "点格棋",
            "连接两点。围成方格就能再走一步。",
            "点两点之间的 + 画线。每围成一个方格得 1 分，还能再走一步。一条线可以同时围成两个方格。围成方格更多的人获胜。",
            "方格已有三条边？点缺边上的 + 补齐第四条边，得 1 分，再走一步。",
        ),
    },
    "chess": {
        "en": (
            "Chess",
            "Checkmate the other king. Tap a piece to see its moves.",
            "① plays White at the bottom, ② plays Black. Give checkmate to win. Tap a piece, then 🟢 to move or 🎯 to capture. Move the king two squares to castle. Stalemate is a draw.",
            "White can open by tapping the pawn on e2, then 🟢 on e4. A 🎯 marks a capture.",
        ),
        "zh": (
            "国际象棋",
            "将死对方的王。点棋子查看可走的位置。",
            "① 执下方的白棋，② 执黑棋。将死对方的王就赢。先点棋子，再点 🟢 移动或点 🎯 吃子。王车易位时把王横移两格。逼和算平局。",
            "白方开局可以先点 e2 的兵，再点 e4 的 🟢。🎯 表示可以吃子。",
        ),
    },
    "slide": {
        "en": (
            "Sliding Tiles 3×3",
            "Take turns sliding the tiles into order from 1 to 8.",
            "Build 1 2 3 / 4 5 6 / 7 8 □ before you run out of moves. Take turns tapping a tile with an arrow to slide it into the gap. Green tiles are in place.",
            "If 8 is just left of the gap, tap 8 → to slide it right. Leave the bottom right corner empty.",
        ),
        "zh": (
            "数字华容道 3×3",
            "轮流滑动方块，把 1 到 8 按顺序排好。",
            "在步数用完前排出 1 2 3 / 4 5 6 / 7 8 □。轮流点带箭头的方块，把它滑到空格里。绿色表示位置正确。",
            "如果 8 在空格左侧，点「8 →」就能把它向右滑动。最后要让右下角空着。",
        ),
    },
    "pipes": {
        "en": (
            "Water Pipes",
            "Turn pipes to bring water to the sprout through every square.",
            "Connect 💧 to 🌱 through all 16 squares before you run out of moves. Tap a pipe to turn it 90° clockwise. Arrows show where to connect the ends. Blue shows the water flow.",
            "Tap a horizontal pipe to turn it upright. If water reaches 🌱 but some pipes are dry, reroute it through those pipes too.",
        ),
        "zh": (
            "接水管",
            "转动水管，让水流经每一格，浇到幼苗。",
            "在步数用完前把 💧 和 🌱 连起来，水要流经全部 16 格。每点一次水管，它会顺时针旋转 90°。两端的箭头标出接口方向。蓝色表示水流。",
            "点一下横管就能把它转成竖管。如果水已流到 🌱，但有些管子还是干的，就要改道让水也流经它们。",
        ),
    },
    "snake": {
        "en": (
            "Snake Duel",
            "Eat 4 apples or trap the other snake.",
            "Use an arrow to step onto green. You can move onto your own tail tip. Apples make you grow. Eat 4 🍎 or trap your rival to win. After 40 moves, whoever ate more apples wins.",
            "If an apple is on the green square to your right, tap →. Your snake grows by one square.",
        ),
        "zh": (
            "双蛇对决",
            "吃到 4 个苹果，或堵住对手的去路。",
            "点箭头走到绿色格，也可以走到自己的尾尖上。吃苹果会变长。先吃到 4 个 🍎 或困住对手就赢。走满 40 步时，吃苹果多的一方获胜。",
            "如果右边的绿色格里有苹果，点 → 就能吃到，蛇身会变长一格。",
        ),
    },
    "sudoku": {
        "en": (
            "Mini Sudoku",
            "Fill in digits 1 to 4. Complete a row for a bonus.",
            "Tap +, then 1 to 4. No repeats in a row, column or 2×2 box. Score +1 if correct and +1 per group you finish. A mistake costs 1 point and reveals the digit. Highest score wins.",
            "In a row showing 1, 2, +, 4, tap + and then 3. A correct answer that finishes the row earns at least 2 points.",
        ),
        "zh": (
            "迷你数独",
            "填入 1 到 4。填满一行能拿额外分数。",
            "点 +，再选 1 到 4。每行、每列、每个 2×2 宫内数字不能重复。答对得 1 分，每填满一行、一列或一宫再得 1 分。答错扣 1 分并显示正确数字。得分高者胜。",
            "一行显示 1、2、+、4 时，点 + 再选 3。答对并填满这一行，至少得 2 分。",
        ),
    },
    "merge": {
        "en": (
            "Number Merge",
            "Merge equal neighbors to score their sum.",
            "Tap two equal 🟢 numbers that share an edge. Their sum goes in the second square and into your score. Tiles fall. When no pairs remain, highest score wins.",
            "Tap a green 2, then another 2 beside it. You get 4 points and the second tile becomes a 4. Diagonal pairs do not count.",
        ),
        "zh": (
            "数字合并",
            "合并相邻的相同数字，得到它们的和作为分数。",
            "依次点两个横向或纵向相邻、数字相同的 🟢 方块。它们的和会出现在第二格，并计入你的得分。上方的方块会下落。没有可合并的数字时，得分高者胜。",
            "点绿色的 2，再点旁边的 2。第二格变成 4，你得 4 分。斜着相邻的数字不能合并。",
        ),
    },
}
