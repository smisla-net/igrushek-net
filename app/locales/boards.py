"""Localize only the public strings emitted by boards and arcade.

The catalogue is static. Gameplay phrases have narrow slots for public numbers,
symbols and moves. No board, solution, user name or callback is read here.
"""

import re
from string import Formatter

from .boards_copy import COPY

__all__ = ["COPY", "translate"]

type _Phrases = dict[str, tuple[str, str]]

_COMMON: _Phrases = {
    "Партия уже закончилась.": ("This game is over.", "本局已结束。"),
    "Сейчас не твоя очередь.": ("Wait for your turn.", "还没轮到你。"),
    "Выбери ход на поле.": ("Choose a move on the board.", "请在棋盘上选择走法。"),
    "Партия завершена": ("Game over", "本局结束"),
    "Игрок {seat} сдался": ("{} resigned", "{} 已认输"),
    "Поле заполнено": ("Board full", "棋盘已满"),
    "Отмена": ("Cancel", "取消"),
    "Выбрано {sq}": ("Selected · {}", "已选 {}"),
    "Троекратное повторение": ("Threefold repetition", "同一局面出现三次"),
    "Ходы закончились": ("Out of moves", "步数已用完"),
    "Ходов осталось · {n}": ("Moves left · {}", "剩余步数 · {}"),
    "Осталось ходов · {n}": ("Moves left · {}", "剩余步数 · {}"),
    "Ходов осталось {n}.": ("Moves left · {}.", "还剩 {} 步。"),
    "Твои очки · {score}.": ("Your score · {}.", "你的得分 · {}。"),
    "Набери больше соперника.": ("Outscore your rival.", "得分比对手高就赢。"),
    "Собери {n} в ряд.": ("Get {} in a row.", "连成 {} 子。"),
    "Собери {n} в ряд, можно по диагонали.": (
        "Get {} in a row, diagonals included.",
        "连成 {} 子，斜线也算。",
    ),
    "Диагональ тоже считается.": ("Diagonals count too.", "斜线也算。"),
    "{mark} · {n} в ряд": ("{} · {} in a row", "{} · {} 子连成一线"),
    "Твои фишки {mark} · на поле {n}.": ("Your discs · {} × {}.", "你的棋子 · {} × {}。"),
}

_MARKS: _Phrases = {
    "Нажми «·», чтобы поставить {mark}.": ("Tap · to place {}.", "点 · 放下 {}。"),
    "Нажми пустую клетку «·».": ("Tap an empty spot marked ·.", "点标有 · 的空格。"),
    "Клетка занята.": ("That spot is taken.", "这格已有棋子。"),
    "Нажми «·».": ("Tap ·.", "点 ·。"),
    "Не собирай три в ряд!": ("Avoid three in a row!", "别连成三子！"),
    "Не ставь три своих знака в ряд, даже по диагонали.": (
        "Avoid three in a row, even diagonally.",
        "别让自己的三子连成一线，斜线也算。",
    ),
    "Три {mark} в ряд.": ("Three {} in a row.", "{} 连成了三子。"),
    "В этой игре такая линия проигрывает.": ("That line loses the game.", "在这局里，连成三子就输了。"),
    "Ты ставишь {mark}.": ("You play {}.", "你用 {}。"),
    "Ты ставишь {mark} · на поле {n}.": ("You play {} · {} on the board.", "你用 {}，场上已有 {} 枚。"),
    "Ход {n} из 60": ("Move {}/60", "第 {} 步，共 60 步"),
    "Исчезнет {mark} на {sq} 🟨": ("{} on {} will vanish 🟨", "{} 将从 {} 消失 🟨"),
    "У каждого всего три знака.": ("Each player keeps up to 3 marks.", "每人最多保留三枚棋子。"),
    "Четвёртый заменит самый старый.": ("Your fourth replaces your oldest.", "第四子会替换最早的一子。"),
    "Четвёртый знак заменит первый.": ("Your fourth mark replaces your first.", "第四子会替换第一子。"),
    "Твой следующий ход уберёт знак с {sq}.": (
        "Your next move clears {}.",
        "你下次落子时，{} 的棋子会消失。",
    ),
    "Третье повторение": ("Threefold repetition", "同一局面出现三次"),
    "Сыграно 60 ходов": ("60 moves played", "已走满 60 步"),
}

_FOUR: _Phrases = {
    "Нажми точку или номер столбца, чтобы бросить {mark}.": (
        "Tap a dot or column number to drop {}.",
        "点圆点或列号，放下 {}。",
    ),
    "Фишка упадёт вниз.": ("The disc drops straight down.", "棋子会垂直落下。"),
    "Нажми номер столбца.": ("Tap a column number.", "点列号。"),
    "Выбери столбец от 1 до 7.": ("Choose a column from 1 to 7.", "请选择第 1 到第 7 列。"),
    "Этот столбец заполнен.": ("That column is full.", "这一列已满。"),
}

_BOXES: _Phrases = {
    "Нажми «+» между точками.": ("Tap + between two dots.", "点两点之间的 +。"),
    "Выбери «+» между точками.": ("Choose a + between two dots.", "请选择两点之间的 +。"),
    "Закрой больше квадратов, чем соперник.": (
        "Close more boxes than your rival.",
        "围成的方格比对手多就赢。",
    ),
    "Последняя сторона приносит очко и ещё один ход.": (
        "Draw the last side to score a point and go again.",
        "补上最后一条边就能得 1 分，再走一步。",
    ),
    "Два квадрата · +2!": ("Two boxes · +2!", "围成两格 · +2！"),
    "Квадрат закрыт · +1!": ("Box closed · +1!", "围成一格 · +1！"),
    "Ходи ещё раз, нажми «+».": ("Go again. Tap +.", "再走一步，点 +。"),
    "Ещё ход!": ("Go again!", "再走一步！"),
    "Осталось линий · {n}": ("Lines left · {}", "剩余连线 · {}"),
    "Твои квадраты {seat} · {n} из 9.": ("Your boxes {} · {}/9.", "你的方格 {} · {}/9。"),
    "Закрой больше, чем соперник.": ("Claim more than your rival.", "围得比对手多就赢。"),
    "За закрытый квадрат ходишь снова.": ("Close a box to go again.", "围成方格就能再走一步。"),
    "Все квадраты заняты": ("All boxes claimed", "所有方格都已围好"),
}

_REVERSI: _Phrases = {
    "Нажми 🟢, чтобы поставить {mark} и перевернуть зажатые фишки.": (
        "Tap 🟢 to place {} and flip the trapped discs.",
        "点 🟢 放下 {}，翻转被夹住的棋子。",
    ),
    "Например, ⚫ ⚪ 🟢 станет ⚫ ⚫ ⚫.": (
        "For example, ⚫ ⚪ 🟢 becomes ⚫ ⚫ ⚫.",
        "例如，⚫ ⚪ 🟢 会变成 ⚫ ⚫ ⚫。",
    ),
    "Побеждает тот, у кого больше фишек.": ("Whoever has more discs wins.", "棋子多的一方获胜。"),
    "{seat} пропускает ход.": ("{} passes.", "{} 跳过一回合。"),
    "Доступно ходов · {n}": ("Legal moves · {}", "可走位置 · {}"),
    "Твои две фишки {mark} в центре.": (
        "Your two {} discs are in the center.",
        "你的两枚 {} 在棋盘中央。",
    ),
    "К концу игры твоих фишек должно быть больше.": (
        "Finish with more discs than your rival.",
        "结束时棋子比对手多就赢。",
    ),
    "У тебя нет хода.": ("You have no legal move.", "你无处落子。"),
    "Соперник ходит ещё раз.": ("Your rival goes again.", "对手再走一步。"),
    "Соперник пропускает ход.": ("Your rival passes.", "对手跳过一回合。"),
    "Нажми 🟢 ещё раз.": ("Tap 🟢 again.", "再点一次 🟢。"),
    "Нажми 🟢 и переверни зажатые фишки.": (
        "Tap 🟢 to flip the trapped discs.",
        "点 🟢 翻转被夹住的棋子。",
    ),
    "Нажми 🟢 на поле.": ("Tap 🟢 on the board.", "点棋盘上的 🟢。"),
    "Здесь нечего перевернуть.": ("No discs to flip there.", "这里没有能翻转的棋子。"),
    "Выбери 🟢.": ("Choose 🟢.", "请选择 🟢。"),
    "На поле не осталось чёрных фишек": ("No black discs left", "黑棋已全部翻面"),
    "На поле не осталось белых фишек": ("No white discs left", "白棋已全部翻面"),
    "Никто не может перевернуть фишку": ("Neither player can flip a disc", "双方都无法再翻棋"),
}

_CHESS: _Phrases = {
    "① Белые   ② Чёрные": ("① White   ② Black", "① 白方   ② 黑方"),
    "Ход {san}": ("Last move · {}", "上一步 · {}"),
    "Шах!": ("Check!", "将军！"),
    "Защити короля.": ("Protect your king.", "保护你的王。"),
    "Выбери, кем станет пешка на {sq}.": (
        "Choose a promotion piece for {}.",
        "选择兵到达 {} 后升变的棋子。",
    ),
    "Превращение · {sq} → {sq}": ("Promotion · {} → {}", "升变 · {} → {}"),
    "Выбрано {sq} · {sq} (взятие на проходе)": (
        "Selected {} · {} (en passant)",
        "已选 {} · {}（吃过路兵）",
    ),
    "Нажми свою фигуру.": ("Tap one of your pieces.", "点一枚己方棋子。"),
    "Активны только фигуры с ходом.": ("Only movable pieces are active.", "只能点有合法走法的棋子。"),
    "Белые снизу.": ("White starts at the bottom.", "白方在下方。"),
    "Выбери пешку или коня, затем нажми 🟢.": (
        "Choose a pawn or knight, then tap 🟢.",
        "先选兵或马，再点 🟢。",
    ),
    "Поставь мат сопернику.": ("Checkmate the opposing king.", "将死对方的王。"),
    "Доступно фигур · {n}": ("Movable pieces · {}", "可移动棋子 · {}"),
    "Фигура на {sq}.": ("Piece on {}.", "已选 {} 的棋子。"),
    "Нажми 🟢 для хода или 🎯 для взятия.": (
        "Tap 🟢 to move or 🎯 to capture.",
        "点 🟢 移动，或点 🎯 吃子。",
    ),
    "Нажми 🟢 для хода.": ("Tap 🟢 to move.", "点 🟢 移动。"),
    "Нажми 🎯 для взятия.": ("Tap 🎯 to capture.", "点 🎯 吃子。"),
    "Твои белые фигуры внизу.": ("You play White at the bottom.", "你执下方的白棋。"),
    "Твои чёрные фигуры вверху.": ("You play Black at the top.", "你执上方的黑棋。"),
    "Твои белые фигуры.": ("You play White.", "你执白棋。"),
    "Твои чёрные фигуры.": ("You play Black.", "你执黑棋。"),
    "Король {king} на {sq}.": ("Your king {} is on {}.", "你的王 {} 在 {}。"),
    "В свой ход нажми свою фигуру, чтобы увидеть ходы.": (
        "On your turn, tap a piece to see its moves.",
        "轮到你时，点己方棋子查看可走的位置。",
    ),
    "Можно заявить ничью.": ("You can claim a draw.", "你可以申请和棋。"),
    "Заявить ничью": ("Claim draw", "申请和棋"),
    "Ферзь": ("Queen", "后"),
    "Ладья": ("Rook", "车"),
    "Слон": ("Bishop", "象"),
    "Конь": ("Knight", "马"),
    "Мат": ("Checkmate", "将死"),
    "Пат": ("Stalemate", "逼和"),
    "Недостаточно материала для мата": ("Insufficient material for mate", "剩余棋子不足以将死"),
    "Правило {n} ходов": ("{}-move rule", "{} 回合规则"),
    "Пятикратное повторение": ("Fivefold repetition", "同一局面出现五次"),
    "Сейчас нельзя заявить ничью.": ("You cannot claim a draw yet.", "现在还不能申请和棋。"),
    "Выбери свою фигуру, у которой есть ход.": (
        "Choose one of your pieces that can move.",
        "请选择一枚可以移动的己方棋子。",
    ),
    "Выбери, кем станет пешка.": ("Choose a promotion piece.", "请选择兵要升变成的棋子。"),
    "Этой фигурой так ходить нельзя.": ("That piece cannot move there.", "这枚棋子不能走到那里。"),
}

_DRAUGHTS: _Phrases = {
    "Продолжай бить с {sq}.": ("Keep jumping from {}.", "从 {} 继续跳吃。"),
    "Нажми 🟢.": ("Tap 🟢.", "点 🟢。"),
    "Через × прыгать нельзя.": ("You cannot jump over ×.", "不能跳过 ×。"),
    "Дамка на {sq}.": ("King on {}.", "王棋在 {}。"),
    "Шашка на {sq}.": ("Piece on {}.", "棋子在 {}。"),
    "Нажми 🟢 для взятия.": ("Tap 🟢 to capture.", "点 🟢 吃子。"),
    "Нажми 🟢 для хода.": ("Tap 🟢 to move.", "点 🟢 移动。"),
    "Нажми белую шашку.": ("Tap a white piece.", "点一枚白棋。"),
    "Нажми чёрную шашку.": ("Tap a black piece.", "点一枚黑棋。"),
    "Если хода нет, кнопка неактивна.": ("Only movable pieces are active.", "只能点有合法走法的棋子。"),
    "Бить обязательно.": ("You must capture.", "有子必吃。"),
    "Нажми одну из активных шашек.": ("Tap an active piece.", "点一枚可吃子的棋子。"),
    "Отдай все шашки или останься без ходов.": (
        "Lose all your pieces or get blocked to win.",
        "己方没棋或无路可走就赢。",
    ),
    "Оставь соперника без шашек или ходов.": (
        "Capture or block all opposing pieces.",
        "吃光对方的棋子，或让对方无路可走。",
    ),
    "Оставь соперника без ходов.": ("Leave your rival no moves.", "让对手无棋可走。"),
    "Затем нажми 🟢 по диагонали.": ("Then tap 🟢 on a diagonal.", "再点斜向的 🟢。"),
    "Взято за ход · {n}": ("Captured this turn · {}", "本回合已吃 · {}"),
    "Доступно шашек · {n}": ("Movable pieces · {}", "可移动棋子 · {}"),
    "Твои шашки {mark} снизу.": ("Your {} pieces start at the bottom.", "你的 {} 在下方。"),
    "Твои шашки {mark} сверху.": ("Your {} pieces start at the top.", "你的 {} 在上方。"),
    "Осталась {piece} на {sq}.": ("Your last piece is {} on {}.", "你只剩 {}，在 {}。"),
    "Твои {mark} · {n} на поле.": ("You play {} · {} left.", "你用 {}，还剩 {} 枚。"),
    "Дамок · {n}.": ("Kings · {}.", "王棋 · {} 枚。"),
    "Нажми шашку, затем 🟢.": ("Tap a piece, then 🟢.", "先点棋子，再点 🟢。"),
    "Шашки без ходов неактивны.": ("Only movable pieces are active.", "只能点有合法走法的棋子。"),
    "Нажми 🟢 для хода с {sq}.": ("Tap 🟢 to move from {}.", "点 🟢，从 {} 出发。"),
    "Выбери шашку, которая может бить.": ("Choose a piece that can capture.", "请选择能吃子的棋子。"),
    "Выбери свою шашку, у которой есть ход.": (
        "Choose one of your pieces that can move.",
        "请选择一枚可以移动的己方棋子。",
    ),
    "Нажми 🟢 для этой шашки.": ("Tap 🟢 for this piece.", "请点这枚棋子对应的 🟢。"),
    "У белых нет ходов": ("White has no moves", "白方无棋可走"),
    "У чёрных нет ходов": ("Black has no moves", "黑方无棋可走"),
    "У белых не осталось шашек": ("White has no pieces left", "白方已无棋子"),
    "У чёрных не осталось шашек": ("Black has no pieces left", "黑方已无棋子"),
    "В поддавках это победа.": ("In giveaway, that side wins.", "在反向跳棋中，这一方获胜。"),
    "Одинокая дамка продержалась 13 ходов": ("The lone king survived 13 moves", "单王坚持了 13 步"),
    "Пять ходов на большой дороге": ("5 moves on the long diagonal", "单王占据大斜线 5 步"),
    "30 ходов без взятий и превращений": (
        "30 moves without a capture or crowning",
        "连续 30 回合没有吃子或升王",
    ),
    "{n} ходов одними дамками": ("{} moves with kings only", "连续 {} 回合只走王棋"),
    "{n} ходов без изменения сил": (
        "{} moves without a capture or crowning",
        "连续 {} 回合没有吃子或升王",
    ),
    "Лимит преследования дамки": ("King chase limit reached", "追击单王已达步数上限"),
    "Одинокая дамка на большой дороге": ("Lone king on the long diagonal", "单王独占大斜线"),
}

_SLIDE: _Phrases = {
    "Цель   1 2 3  /  4 5 6  /  7 8 □": (
        "Goal   1 2 3  /  4 5 6  /  7 8 □",
        "目标   1 2 3  /  4 5 6  /  7 8 □",
    ),
    "Нажми плитку со стрелкой, чтобы сдвинуть её на пустое место.": (
        "Tap a tile with an arrow to slide it into the gap.",
        "点带箭头的方块，把它滑到空格里。",
    ),
    "Соберите ряды 123, 456 и 78.": ("Build the rows 123, 456 and 78.", "把三行排成 123、456 和 78。"),
    "Зелёные плитки на месте.": ("Green tiles are in place.", "绿色方块的位置正确。"),
    "Последний ход!": ("Last move!", "最后一步！"),
    "Нажми плитку со стрелкой.": ("Tap a tile with an arrow.", "点带箭头的方块。"),
    "На месте {n} из 8 плиток.": ("Tiles in place · {}/8.", "已就位 · {}/8。"),
    "В свой ход напарник может сдвинуть ещё одну плитку.": (
        "Your partner has one last slide.",
        "队友还能滑动最后一个方块。",
    ),
    "Расставь числа по порядку, оставь пустую клетку внизу справа.": (
        "Sort the numbers. Leave the bottom right corner empty.",
        "按顺序排好数字，右下角留空。",
    ),
    "Нажми плитку со стрелкой рядом с пустой клеткой.": (
        "Tap a tile with an arrow next to the gap.",
        "点空格旁带箭头的方块。",
    ),
    "Плитки на своих местах": ("All tiles in place", "方块全部就位"),
}

_PIPES: _Phrases = {
    "С водой · {n}/16    Осталось ходов · {n}": (
        "Water · {}/16    Moves left · {}",
        "已通水 · {}/16    剩余步数 · {}",
    ),
    "Старт 💧 {arrow}     Финиш 🌱 {arrow}": ("Start 💧 {}     End 🌱 {}", "起点 💧 {}     终点 🌱 {}"),
    "Вода дошла до 🌱, но часть труб сухая.": (
        "Water reached 🌱, but some pipes are dry.",
        "水已流到 🌱，还有水管没通水。",
    ),
    "Поверни трубу, чтобы вода прошла через все 16 клеток.": (
        "Turn a pipe to route water through all 16 squares.",
        "转动水管，让水流经全部 16 格。",
    ),
    "Нажми трубу, чтобы повернуть её на 90° ↻.": (
        "Tap a pipe to turn it 90° ↻.",
        "点水管，顺时针转 90° ↻。",
    ),
    "Синим отмечен путь воды.": ("Blue shows the flow.", "蓝色表示水流。"),
    "Проведите воду от 💧 до 🌱 через все клетки.": (
        "Route water from 💧 to 🌱 through every square.",
        "让水从 💧 流经每一格，到达 🌱。",
    ),
    "С водой · {n} из 16 клеток.": ("Squares with water · {}/16.", "已通水 · {}/16。"),
    "В свой ход напарник может повернуть ещё одну трубу.": (
        "Your partner can turn one last pipe.",
        "队友还能转动最后一根水管。",
    ),
    "Росток уже полит.": ("Water reached the sprout.", "水已流到幼苗。"),
    "Нажми трубу, чтобы подключить сухой участок.": (
        "Tap a pipe to connect a dry section.",
        "点水管，接通还没通水的部分。",
    ),
    "Нажми трубу для поворота на 90° ↻.": ("Tap a pipe to turn it 90° ↻.", "点水管，顺时针转 90° ↻。"),
    "Соедини 💧 и 🌱 через все клетки.": (
        "Link 💧 to 🌱 through every square.",
        "从 💧 连到 🌱，经过每一格。",
    ),
    "Нажми на трубу.": ("Tap a pipe.", "请点水管。"),
    "Капля и росток не крутятся.": ("The drop and sprout are fixed.", "水滴和幼苗不能转动。"),
    "Сад полит": ("Garden watered", "花园浇好啦"),
}

_SNAKE: _Phrases = {
    "① 🔵 {n} из 4    ② 🟠 {n} из 4": ("① 🔵 {}/4    ② 🟠 {}/4", "① 🔵 {}/4    ② 🟠 {}/4"),
    "Голова змейки {head}.": ("Snake head · {}.", "蛇头 · {}。"),
    "Нажми стрелку рядом с головой, чтобы сделать шаг.": (
        "Tap an arrow next to the head to move.",
        "点蛇头旁的箭头移动。",
    ),
    "Выбери стрелку в сторону зелёной клетки.": (
        "Choose an arrow toward a green square.",
        "请选择指向绿色格的箭头。",
    ),
    "Собери 4 🍎 или запри соперника.": ("Eat 4 🍎 or trap your rival.", "吃到 4 个 🍎 或困住对手。"),
    "Твоя змейка {head} · яблок {n} из 4.": ("Your snake {} · apples {}/4.", "你的蛇 {} · 苹果 {}/4。"),
    "В свой ход соперник сделает последний шаг.": ("Your rival has the last move.", "最后一步由对手走。"),
    "Голова твоей змейки {head} · ряд {n}, столбец {n}.": (
        "Your head {} · row {}, column {}.",
        "你的蛇头 {} 在第 {} 行第 {} 列。",
    ),
    "Яблок {n} из 4.": ("Apples · {}/4.", "苹果 · {}/4。"),
    "Нажми стрелку к зелёной клетке.": ("Tap an arrow toward green.", "点指向绿色格的箭头。"),
    "Собраны четыре яблока": ("Four apples eaten", "已吃到 4 个苹果"),
    "Соперник в ловушке": ("Rival trapped", "对手已被困住"),
    "Сыграно 40 ходов": ("40 moves played", "已走满 40 步"),
}

_MERGE: _Phrases = {
    "Сменить число": ("Change number", "重选数字"),
    "Нажми 🟢 рядом с 🔵.": ("Tap 🟢 next to 🔵.", "点 🔵 旁边的 🟢。"),
    "Здесь появится сумма.": ("The sum appears there.", "两数之和会出现在那里。"),
    "За пару +{n}.": ("Score +{}.", "合并得 +{} 分。"),
    "Нажми число с 🟢, затем такое же рядом по горизонтали или вертикали.": (
        "Tap a 🟢 number, then an equal one beside it, above or below.",
        "先点带 🟢 的数字，再点与它横向或纵向相邻的相同数字。",
    ),
    "Сумма добавится к счёту.": ("You score their sum.", "两数之和计入得分。"),
    "Очки   ① {n}    ② {n}": ("Score   ① {}    ② {}", "得分   ① {}    ② {}"),
    "{n} + {n} = {n}   ·   Вариантов {n}": (
        "{} + {} = {}   ·   Options {}",
        "{} + {} = {}   ·   可选 {} 格",
    ),
    "Вариантов слияния · {n}": ("Possible merges · {}", "可合并 · {} 对"),
    "Выбрано 🔵 {n}.": ("Selected 🔵 {}.", "已选 🔵 {}。"),
    "Нажми 🟢 рядом.": ("Tap a neighboring 🟢.", "点相邻的 🟢。"),
    "Нажми число с 🟢, затем такое же рядом.": (
        "Tap a 🟢 number, then a matching neighbor.",
        "先点带 🟢 的数字，再点相邻的相同数字。",
    ),
    "Сумма пойдёт в твой счёт.": ("You score their sum.", "两数之和计入你的得分。"),
    "У этого числа нет пары.": ("No match for that number.", "这个数字没有配对。"),
    "Выбери число с 🟢.": ("Choose a 🟢 number.", "请选择带 🟢 的数字。"),
    "Выбери такое же число рядом по горизонтали или вертикали.": (
        "Choose a matching number beside it, above or below.",
        "请选择横向或纵向相邻的相同数字。",
    ),
    "{seat} Слияние · +{n}": ("{} Merged · +{}", "{} 合并 · +{}"),
    "Пар больше нет": ("No pairs left", "没有可合并的数字了"),
}

_SUDOKU: _Phrases = {
    "Сменить клетку": ("Change square", "重选格子"),
    "Выбери цифру для 🔵 в ряду под полем.": (
        "Choose a digit for 🔵 below the board.",
        "在棋盘下方为 🔵 选一个数字。",
    ),
    "Нажми «+», затем выбери цифру от 1 до 4.": (
        "Tap +, then choose a digit from 1 to 4.",
        "点 +，再选 1 到 4。",
    ),
    "Без повторов в строке, столбце и блоке 2×2.": (
        "No repeats in a row, column or 2×2 box.",
        "每行、每列、每个 2×2 宫内数字不能重复。",
    ),
    "За верную цифру +1, за каждую закрытую группу ещё +1.": (
        "Score +1 if correct and +1 per group you finish.",
        "答对得 1 分，每填满一行、一列或一宫再得 1 分。",
    ),
    "① {score}    ② {score}     Пустых клеток · {n}": (
        "① {}    ② {}     Empty · {}",
        "① {}    ② {}     空格 · {}",
    ),
    "Нажми «+», затем цифру от 1 до 4.": ("Tap +, then a digit from 1 to 4.", "点 +，再选 1 到 4。"),
    "В строке, столбце и блоке 2×2 цифры не повторяются.": (
        "No repeats in a row, column or 2×2 box.",
        "每行、每列、每个 2×2 宫内数字不能重复。",
    ),
    "Выбери клетку с «+».": ("Choose a square marked +.", "请选择带 + 的空格。"),
    "Выбери цифру от 1 до 4 для 🔵.": ("Choose a digit from 1 to 4 for 🔵.", "请为 🔵 选 1 到 4。"),
    "{seat} 🟩 Верно · +{n}": ("{} 🟩 Correct · +{}", "{} 🟩 答对 · +{}"),
    "{seat} 🟧 Ошибка · −1    Верная цифра · {n}": (
        "{} 🟧 Wrong · −1    Answer · {}",
        "{} 🟧 答错 · −1    正确数字 · {}",
    ),
    # Older saved games predate the colored feedback squares.
    "{seat} Верно · +{n}": ("{} Correct · +{}", "{} 答对 · +{}"),
    "{seat} Ошибка · −1    Верная цифра · {n}": (
        "{} Wrong · −1    Answer · {}",
        "{} 答错 · −1    正确数字 · {}",
    ),
}

# Only these public values can be interpolated into localized strings. In
# particular, do not treat arbitrary player text as a move or a square.
_SLOTS = {
    "n": r"[0-9]+",
    "score": r"[-−]?[0-9]+",
    "mark": "[❌⭕🔴🟡⚫⚪]",
    "sq": "[a-h][1-8]",
    "seat": "[①②]",
    "king": "[♔♚]",
    "piece": "[⚪⚫♕♛]",
    "san": r"(?:O-O(?:-O)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?)[+#]?",
    "arrow": "[↑→↓←]",
    "head": "[🔵🟠]",
}
_RUSSIAN = re.compile("[А-Яа-яЁё]")
_SENTENCES = re.compile(r"(?<=[.!]) +")
type _Patterns = list[tuple[re.Pattern, tuple[str, str]]]


def _compile(phrases: _Phrases) -> tuple[_Phrases, _Patterns]:
    plain: _Phrases = {}
    patterns: _Patterns = []
    for source, targets in phrases.items():
        if "{" in source:
            parts = []
            for literal, slot, _, _ in Formatter().parse(source):
                parts.append(re.escape(literal))
                if slot:
                    parts.append(f"({_SLOTS[slot]})")
            patterns.append((re.compile("".join(parts)), targets))
        else:
            plain[source] = targets
            # Shared and personal prompts use the same imperative. The player
            # who is waiting sees the same action qualified by "on your turn".
            en, zh = targets
            if source.startswith("Нажми ") and en.startswith("Tap "):
                plain["В свой ход нажми " + source.removeprefix("Нажми ")] = (
                    "On your turn, tap " + en.removeprefix("Tap "),
                    "轮到你时，" + zh,
                )
    return plain, patterns


_SHARED = _compile(_COMMON)
_TABLES = {
    **dict.fromkeys(("ttt", "tttfour", "tttfive", "gomoku", "echo", "misere"), _compile(_MARKS)),
    **dict.fromkeys(("draughts", "giveaway", "pool"), _compile(_DRAUGHTS)),
    "four": _compile(_FOUR),
    "boxes": _compile(_BOXES),
    "reversi": _compile(_REVERSI),
    "chess": _compile(_CHESS),
    "snake": _compile(_SNAKE),
    "merge": _compile(_MERGE),
    "slide": _compile(_SLIDE),
    "pipes": _compile(_PIPES),
    "sudoku": _compile(_SUDOKU),
}


def _phrase(key: str, text: str, index: int) -> str | None:
    if not _RUSSIAN.search(text):
        return text
    for plain, patterns in (_TABLES[key], _SHARED):
        if text in plain:
            return plain[text][index]
        for pattern, localized in patterns:
            if match := pattern.fullmatch(text):
                return localized[index].format(*match.groups())
    return None


def translate(key: str, text: str, lang: str) -> str:
    """Preserve untouched grids, actions, unknown text and the two seat markers."""
    if lang not in ("en", "zh") or key not in _TABLES or not _RUSSIAN.search(text):
        return text
    index = 0 if lang == "en" else 1
    lines = []
    for line in text.split("\n"):
        phrases = []
        for source in _SENTENCES.split(line):
            localized = _phrase(key, source, index)
            # Reversi and giveaway add a period to the end note when it
            # precedes a second line. The same note doubles as a banner label.
            if localized is None and key in ("reversi", "giveaway") and source.endswith("."):
                note = _phrase(key, source[:-1], index)
                if note:
                    localized = note + (".", "。")[index]
            if localized is None:
                return text
            phrases.append(localized)
        lines.append((" " if lang == "en" else "").join(phrases))
    return "\n".join(lines)
