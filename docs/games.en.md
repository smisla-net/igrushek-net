[Русский](games.md) · **English** · [简体中文](games.zh-CN.md)

# Rules and example moves

[← Catalog](../CATALOG.en.md)

<a id="ttt"></a>

## ❌ Tic-Tac-Toe

① plays ❌, ② plays ⭕. Tap an empty square to place a mark. Get 3 or more in a row across, down or diagonally. A full board with no winning line is a draw.

> **Example** · If you hold two opposite corners, tap the empty center to win on the diagonal.

`@krestikinolikigamebot ttt` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="tttfour"></a>

## 🔲 Tic-Tac-Toe 4×4

① plays ❌, ② plays ⭕. Tap an empty square to place a mark. Get 4 or more in a row across, down or diagonally. A full board with no winning line is a draw.

> **Example** · Three crosses across the top are not enough. Tap the last empty spot in that row to win.

`@krestikinolikigamebot tttfour` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="tttfive"></a>

## 🔳 Tic-Tac-Toe 5×5

① plays ❌, ② plays ⭕. Tap an open square. Line up 4 or more marks across, down or diagonally. A full board with no winning line is a draw.

> **Example** · Your marks fill squares 2, 3 and 4 of the row. Tap square 5 to win. Square 1 can stay empty.

`@krestikinolikigamebot tttfive` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="gomoku"></a>

## 🟤 Gomoku

① plays ❌, ② plays ⭕. Tap an open square. Line up at least 5 marks across, down or diagonally. A full board with no winning line is a draw.

> **Example** · Four of your marks in a diagonal? Tap an empty square at either end to make five.

`@krestikinolikigamebot gomoku` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="echo"></a>

## 💨 Fading Tic-Tac-Toe

Line up 3 marks. Your fourth replaces the oldest, which stays on the board until you choose an open square. A third occurrence of a position or 60 moves without a win is a draw.

> **Example** · You have 3 marks. If your line needs the oldest one, remember that it disappears as soon as you play.

`@krestikinolikigamebot echo` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="misere"></a>

## 🙃 Reverse Tic-Tac-Toe

① plays ❌, ② plays ⭕. Tap an empty square to place a mark. The first to make a line of three loses, even on a diagonal. A full board with no line is a draw.

> **Example** · Already have two crosses in the top row? A third there loses the game. Tap a spot in another row.

`@krestikinolikigamebot misere` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="four"></a>

## 🔴 Four in a Row

① plays 🔴, ② plays 🟡. Tap a column number. Your disc drops to the bottom or lands on another disc. Line up 4 of your discs across, down or diagonally.

> **Example** · Tap 3 to drop your disc into the third column. If a disc is at the bottom, yours lands right on top.

`@krestikinolikigamebot four` · [Implementation](../app/games/boards/lines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="draughts"></a>

## ⚪ Russian Checkers

Leave your rival no moves. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. Reach the far row to crown at once. Kings slide along diagonals.

> **Example** · Pick a movable checker, then a green diagonal square. If you can jump over an opponent’s checker, you must take it.

`@krestikinolikigamebot draughts` · [Implementation](../app/games/boards/draughts.py) · [↑ Catalog](../CATALOG.en.md)

<a id="giveaway"></a>

## 🎁 Giveaway Checkers

Lose all your pieces or get blocked. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. Crown at once on the far row. Kings slide diagonally.

> **Example** · Offer your last piece where your rival can jump it. Captures are compulsory, so you win if they take it.

`@krestikinolikigamebot giveaway` · [Implementation](../app/games/boards/draughts.py) · [↑ Catalog](../CATALOG.en.md)

<a id="pool"></a>

## 🔘 Pool Checkers

Leave your rival no moves. Tap a piece, then 🟢. Move diagonally forward. All jumps are mandatory, even backward. End on the far row to earn a king. Kings slide along diagonals.

> **Example** · Jump onto the far row, then jump back off it in the same turn. Your piece stays uncrowned.

`@krestikinolikigamebot pool` · [Implementation](../app/games/boards/draughts.py) · [↑ Catalog](../CATALOG.en.md)

<a id="reversi"></a>

## ⚫ Reversi

① plays ⚫, ② plays ⚪. Tap 🟢 to flip all discs trapped between yours in a straight line, including diagonals. No move means a pass. Win by finishing with more discs.

> **Example** · Playing black? Tap 🟢 in ⚫ ⚪ 🟢. The white disc flips, giving you ⚫ ⚫ ⚫.

`@krestikinolikigamebot reversi` · [Implementation](../app/games/boards/reversi.py) · [↑ Catalog](../CATALOG.en.md)

<a id="boxes"></a>

## ✏️ Dots and Boxes

Tap a free edge between adjacent dots. Close a square to play again. A single edge can complete two squares. Most squares wins.

> **Example** · Three sides are in place. Tap between the two dots on the open side to score and play again.

`@krestikinolikigamebot boxes` · [Implementation](../app/games/boards/boxes.py) · [↑ Catalog](../CATALOG.en.md)

<a id="chess"></a>

## ♟️ Chess

① plays White, ② Black. Your side faces you on your turn. Pick a piece, then 🟢 to move or 🎯 to capture. Move the king two squares to castle. Checkmate wins. Stalemate is a draw.

> **Example** · White can open by tapping the pawn on e2, then 🟢 on e4. A 🎯 marks a capture.

`@krestikinolikigamebot chess` · [Implementation](../app/games/boards/chess_game.py) · [↑ Catalog](../CATALOG.en.md)

<a id="pairs"></a>

## 🍒 Find a Pair

Tap two cards. A match gives you the pair and another turn. A miss passes the turn. Your rival can reopen either card. Find more pairs in 36 shared attempts or before all 8 pairs are gone.

> **Example** · Card 3 and card 9 both show a cherry. Take the pair, then choose your next card.

`@krestikinolikigamebot pairs` · [Implementation](../app/games/duels/puzzles.py) · [↑ Catalog](../CATALOG.en.md)

<a id="capture"></a>

## 🏰 Territory Clash

① is 🔵 and ② is 🟠. Pick an open cell next to yours. You take that cell and any rival pieces directly above, below, left and right. Forts 🟦 and 🟧 keep their colors. If you cannot move, you pass. Most cells wins.

> **Example** · Take a square beside a rival piece to flip it. Only side neighbors flip. Forts keep their colors.

`@krestikinolikigamebot capture` · [Implementation](../app/games/tactics/capture.py) · [↑ Catalog](../CATALOG.en.md)

<a id="mines"></a>

## 💣 Minefield Duel

Open a square. The first move is safe. Each safe turn earns +1. A mine costs 2. Numbers count nearby mines, including diagonals and explosions. Blanks are open.
Tap Flag, then a square to place or remove a shared flag for free. You get up to 6. If no moves remain, the oldest flag comes off.
When all mines or all safe squares are open, high score wins.

> **Example** · Only one covered square beside a 1 and no explosions nearby? The mine is there. Tap Flag or Predict, then that square. You keep the turn.

`@krestikinolikigamebot mines` · [Implementation](../app/games/tactics/mines.py) · [↑ Catalog](../CATALOG.en.md)

<a id="sudoku"></a>

## 🧩 Sudoku 4×4

Tap +, then 1 to 4. No repeats in a row, column or 2×2 box. Score +1 if correct and +1 per group you finish. A mistake costs 1 point and reveals the digit. Highest score wins.

> **Example** · In a row showing 1, 2, +, 4, tap + and then 3. A correct answer that finishes the row earns at least 2 points.

`@krestikinolikigamebot sudoku` · [Implementation](../app/games/arcade/sudoku.py) · [↑ Catalog](../CATALOG.en.md)

<a id="merge"></a>

## ➕ Number Merge

Tap two matching numbers that share a side. Score their sum. It stays on the second tile you tapped in a row or the lower tile in a column. Tiles fall. Out of pairs? Highest score wins.

> **Example** · Two 2s share a row. Tap the left one, then the right one. A 4 appears on the right and you score 4. Diagonal pairs do not count.

`@krestikinolikigamebot merge` · [Implementation](../app/games/arcade/merge.py) · [↑ Catalog](../CATALOG.en.md)

<a id="rps"></a>

## ✊ Rock, Paper, Scissors

Tap a gesture. Both picks appear together. Rock beats scissors, scissors beat paper, and paper beats rock. A win earns 1 point. A tie earns none. First to 3 wins, or the higher score after 9 rounds.

> **Example** · You pick paper and your rival picks rock. Paper covers rock, so you get 1 point.

`@krestikinolikigamebot rps` · [Implementation](../app/games/duels/simultaneous.py) · [↑ Catalog](../CATALOG.en.md)

<a id="bullets"></a>

## 💥 Three Shots

Both pick secretly. Load adds 1 round of ammo, up to 3. Fire costs 1 and beats Load. Two shots cancel out. Shield blocks a shot and cannot be used twice in a row. A hit wins the game. No hits in 12 rounds means a draw.

> **Example** · You load while your rival shields. You now have 1 shot and they cannot shield next round.

`@krestikinolikigamebot bullets` · [Implementation](../app/games/duels/simultaneous.py) · [↑ Catalog](../CATALOG.en.md)

<a id="auction"></a>

## 🪙 Secret Auction

Bid secretly or tap 0 to pass. Only the higher bidder pays and scores the lot’s points. Equal bids cancel the sale. After 7 lots or when both run out of coins, high score wins. Spare coins break a tie.

> **Example** · You bid 12, your rival bids 8. You pay 12 for the lot. Your rival keeps all their coins.

`@krestikinolikigamebot auction` · [Implementation](../app/games/duels/simultaneous.py) · [↑ Catalog](../CATALOG.en.md)

<a id="tug"></a>

## 🚩 Tug of War

One player pulls left, the other right. Secretly spend 0 to 5 energy. Both pay, and the flag moves one step toward the higher bid. Reach your edge or lead after 7 rounds or when both run out. A centered flag means a draw.

> **Example** · Spend 3 against 2. Both pay their bids and the flag moves one step toward you.

`@krestikinolikigamebot tug` · [Implementation](../app/games/duels/simultaneous.py) · [↑ Catalog](../CATALOG.en.md)

<a id="cipher"></a>

## 🔐 Three Digits

Each player has a secret code. Tap 3 distinct digits from 1 to 6 to guess your rival’s. The third tap submits it. Green counts exact matches, blue counts correct digits elsewhere. You each get 7 tries. Solve on the same turn number for a draw.

> **Example** · Code 123, guess 142. Green 1 for the first digit, blue 1 for the 2 in the wrong place.

`@krestikinolikigamebot cipher` · [Implementation](../app/games/duels/puzzles.py) · [↑ Catalog](../CATALOG.en.md)

<a id="elements"></a>

## 🌿 Five Elements

Choose in secret. The element on the left beats both on the right. Win 1 point per round, none for ties. First to 3 wins, or lead after 9 rounds.
• 🔥 → 🌿 ❄️
• 💧 → 🔥 🪨
• 🌿 → 💧 🪨
• ❄️ → 💧 🌿
• 🪨 → 🔥 ❄️

> **Example** · Fire beats forest and ice, but loses to water and rock.

`@krestikinolikigamebot elements` · [Implementation](../app/games/duels/simultaneous.py) · [↑ Catalog](../CATALOG.en.md)

<a id="nim"></a>

## 🔥 The Last Match

Choose a single row and take 1 to 3 matches. You must take at least one. Whoever takes the very last match on the board loses.

> **Example** · B −2 removes two matches from row B. If B holds 6, it will have 4 left.

`@krestikinolikigamebot nim` · [Implementation](../app/games/duels/puzzles.py) · [↑ Catalog](../CATALOG.en.md)

<a id="bluff"></a>

## 🎲 Dice Bluff

Each player sees 5 of the 10 dice. Bid a quantity, then a face. Bluff if you like. Raise the quantity or keep it and raise the face. Tap Challenge to reveal all dice. If the count falls short, you score. Otherwise your rival scores. Reroll after each check. First to 2 wins.

> **Example** · 3 × 6 claims at least three sixes in total. If you challenge and find only two, you score.

`@krestikinolikigamebot bluff` · [Implementation](../app/games/duels/table.py) · [↑ Catalog](../CATALOG.en.md)

<a id="twenty"></a>

## 🃏 Twenty-One

Tap My hand to see your private cards. Hit to draw, Stand to keep your total. Aces count as 1 or 11, face cards as 10. Going over 21 loses the hand. Ties score nothing. Win 2 hands or lead after 5 deals.

> **Example** · An ace and an 8 make 19. Drawing a 5 changes the ace to 1, so your new total is 14.

`@krestikinolikigamebot twenty` · [Implementation](../app/games/duels/table.py) · [↑ Catalog](../CATALOG.en.md)

<a id="unique"></a>

## 🔣 Lowest Unique

Secretly pick 3 different numbers from 1 to 9 and confirm. Cancel numbers you both picked. The lowest remaining number wins the round. Identical sets score nothing. Your picks sit out the next round. Prizes are 1, 2, 1, 2 and 3 points. High score wins.

> **Example** · Choose 1, 2, 3 against 1, 3, 4. Cancel 1 and 3. Your 2 beats 4.

`@krestikinolikigamebot unique` · [Implementation](../app/games/duels/extra.py) · [↑ Catalog](../CATALOG.en.md)

<a id="balloon"></a>

## 🎈 Don’t Pop It

Each player gets 3 balloons. The first 2 pumps are safe. Bank to score and pass the turn. A pop scores 0 for that balloon. Use the valve once per game to protect your current points on one pump. Each balloon is worth up to 36. High total wins.

> **Example** · You have 6 points at stake. Pump with the valve. If it pops, you still bank 6.

`@krestikinolikigamebot balloon` · [Implementation](../app/games/duels/extra.py) · [↑ Catalog](../CATALOG.en.md)

<a id="fleet"></a>

## ⚓ Fleet Duel

Sink 3 ships of lengths 3, 2 and 1. Ships never touch, even diagonally. Choose a target. After 💥 or ☠️ shoot again. A miss 🔹 switches to your opponent’s shots. Empty cells are ruled out. 🗺 shows your map and ⚓ lists your ship coordinates. Only you see them.

> **Example** · Pick the second cell in row 3. That’s Б3. Hit? Shoot next to it. Miss? You’ll see the other player’s shots.

`@krestikinolikigamebot fleet` · [Implementation](../app/games/tactics/fleet.py) · [↑ Catalog](../CATALOG.en.md)

<a id="courier"></a>

## 🚲 Courier Race

① delivers to 🔵 and ② to 🟠. Both secretly choose an arrow to move 1 or 2 squares. Check My route for destinations. Cross an edge to reappear on the opposite side. Only the landing square counts. Land together and you swap destinations before deliveries are checked. First to 2 deliveries wins. After 12 rounds, the higher total wins. Ties are draws.

> **Example** · Move left from А1 by one square to reach Д1. Passing another courier on the way is safe.

`@krestikinolikigamebot courier` · [Implementation](../app/games/tactics/courier.py) · [↑ Catalog](../CATALOG.en.md)

<a id="trail"></a>

## 🧭 Hot on the Trail

① hides the treasure, then ② starts in the center and has 5 steps. Move one square horizontally or vertically. The hider says warmer if the path got shorter, colder if longer. The hider can lie once per hunt. My journal shows clues to the seeker and the hiding place to the hider. Switch roles. Faster find wins. If both miss, closer finish wins. Ties are draws.

> **Example** · From В3 to В2, a warmer clue points north. Check your other clues before trusting it.

`@krestikinolikigamebot trail` · [Implementation](../app/games/tactics/trail.py) · [↑ Catalog](../CATALOG.en.md)

<a id="ferry"></a>

## ⛴ Last Ferry

Score the most points over 5 trips. Secretly choose a ferry and 1 to 3 passengers each trip. The board shows seats and points per passenger. You each earn points for your own passengers unless you pick the same ferry and exceed its capacity. Then you both score 0. Seat counts may change each trip.

> **Example** · Ferry B has 4 seats at 2 points each. Taking 3 passengers scores 6 if your rival brings at most 1 on B.

`@krestikinolikigamebot ferry` · [Implementation](../app/games/tactics/ferry.py) · [↑ Catalog](../CATALOG.en.md)

<a id="fake"></a>

## 📰 Fact or Fake

Each player publishes 4 headlines and checks 4. The editor taps My headlines and publishes a fact or a fake. Each has 2 fakes. A correct call scores a point for the checker, a wrong one for the editor. Once per game each checker can tap ×2, giving the round winner 2 points. An explanation follows each answer. Highest score after 8 rounds wins.

> **Example** · If you spot a false claim and tap False ×2, you score 2. If it was true, the editor scores 2.

`@krestikinolikigamebot fake` · [Implementation](../app/games/tactics/fake.py) · [↑ Catalog](../CATALOG.en.md)

<a id="snake"></a>

## 🐍 Snake Duel

Tap an arrow to move one square. You can move onto your own tail tip. Apples make you grow. Eat 4 🍎 or trap your rival to win. After 40 moves, whoever ate more apples wins.

> **Example** · Apple just to the right of your head? Tap → to eat it and grow. Eat 4 apples or trap the other snake.

`@krestikinolikigamebot snake` · [Implementation](../app/games/arcade/snake.py) · [↑ Catalog](../CATALOG.en.md)

<a id="wave"></a>

## 🌊 In Sync

Each enter a new word linking the pair. Match to win. Different answers become the next pair. No repeats. You have 4 rounds. Use the alphabet on the board.

> **Example** · If you see film and corn, you could both think of popcorn. Choose the same word to win.

`@krestikinolikigamebot wave` · [Implementation](../app/games/duels/words.py) · [↑ Catalog](../CATALOG.en.md)

<a id="radio"></a>

## 📡 Two Radio Operators

Sail from А6 to port Е1 in 8 moves. Both tap My radar. ① sees mines and picks a neighboring square. ② sees currents and can drift one more square, spend one of 3 anchors to stop on the first square, or change course for free. Check both squares together. A mine on either square sinks you. There is no drift in port.

> **Example** · For А5 → Б5, check both squares. If only Б5 is mined, drop anchor at А5. If А5 is mined, change course.

`@krestikinolikigamebot radio` · [Implementation](../app/games/tactics/radio.py) · [↑ Catalog](../CATALOG.en.md)

<a id="dig"></a>

## 🏺 Archaeologists

Open any 2 of 3 tombs in 6 days. Discuss your move and tap a square each. Both picks appear together. Split up to survey more ground. A number counts nearby tombs, including diagonals and opened tombs. One explorer finds an entrance 🏺. Both picking the same tomb on the same day opens it 🏆, even if it was hidden. The expedition ends when too few days remain.

> **Example** · If one player finds 🏺 at Б3, both choose Б3 the next day to open the tomb.

`@krestikinolikigamebot dig` · [Implementation](../app/games/tactics/dig.py) · [↑ Catalog](../CATALOG.en.md)

<a id="stars"></a>

## 🌌 Constellations

Light every star in 8 moves. Take turns tapping any square. ① flips it and its immediate neighbors to the left and right. ② flips it and its neighbors above and below. Dots light up and stars go dark. At an edge you may flip only two squares. Plan together.

> **Example** · ① tapping Б2 flips А2, Б2 and В2. For ② the same tap flips Б1, Б2 and Б3.

`@krestikinolikigamebot stars` · [Implementation](../app/games/tactics/stars.py) · [↑ Catalog](../CATALOG.en.md)

<a id="fifth"></a>

## 🔠 The Fifth Letter

Find 5 distinct characters. Share your private clues. Both pick one test group in each of 3 rounds. The captain breaks ties. You take turns being captain. Each new character revealed counts once. Positions stay hidden. Reveal at least 3 and then both pick the correct answer.

> **Example** · If a test reveals A and L, both letters belong to the answer. Their positions are still unknown.

`@krestikinolikigamebot fifth` · [Implementation](../app/games/tactics/fifth.py) · [↑ Catalog](../CATALOG.en.md)

<a id="slide"></a>

## 🔢 Sliding Tiles 3×3

Build 1 2 3 / 4 5 6 / 7 8 □ before you run out of moves. Take turns tapping a tile with an arrow to slide it into the gap. Green tiles are in place.

> **Example** · If 8 is just left of the gap, tap 8 → to slide it right. Leave the bottom right corner empty.

`@krestikinolikigamebot slide` · [Implementation](../app/games/arcade/slide.py) · [↑ Catalog](../CATALOG.en.md)

<a id="pipes"></a>

## 🚰 Water Pipes

Connect 💧 to 🌱 through all 16 squares before you run out of moves. Tap a pipe to turn it 90° clockwise. Arrows show where to connect the ends. Blue shows the water flow.

> **Example** · Tap a horizontal pipe to turn it upright. If water reaches 🌱 but some pipes are dry, reroute it through those pipes too.

`@krestikinolikigamebot pipes` · [Implementation](../app/games/arcade/pipes.py) · [↑ Catalog](../CATALOG.en.md)

<a id="keys"></a>

## 🔑 Two Keys

Tap My key and share the clue and letter with your partner. Take turns. You get 4 tries. Each miss reveals one letter. After two misses you also get a clue. Start at 100 points, lose 20 per miss and earn a bonus for speed.

> **Example** · You see “On a hike” and your partner sees “Helps you stay on course”. Compare letters. Could it be COMPASS?

`@krestikinolikigamebot keys` · [Implementation](../app/games/duels/words.py) · [↑ Catalog](../CATALOG.en.md)

<a id="letters"></a>

## 🔤 Letter Hunt

Tap a letter to score 1 point per match. You can try the whole word twice. A solved word earns 1 point per hidden letter plus 1. Take turns. Highest score wins, even if your rival solves the word.

> **Example** · If your letter appears twice, you get 2 points. Solving with 3 blanks left earns 4 points.

`@krestikinolikigamebot letters` · [Implementation](../app/games/duels/words.py) · [↑ Catalog](../CATALOG.en.md)

<a id="clues"></a>

## 💡 Three Clues

Take turns guessing one noun at a time. You share 3 attempts. A miss reveals another clue. After 3 misses you see the answer. Get 3 of the 5 words right to win.

> **Example** · The clue says “Falls from the sky”. There are 4 blanks. Try RAIN.

`@krestikinolikigamebot clues` · [Implementation](../app/games/duels/words.py) · [↑ Catalog](../CATALOG.en.md)
