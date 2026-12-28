"""The four independent fields of each headline card, in the engine's stable deck order."""

from app.games.tactics.fake import CARDS, Card

EN = (
    Card(
        "At the finish Vasya passed the runner in second place. Nobody else changed position.",
        "Vasya came second.",
        "Vasya won the race.",
        "Vasya took second place. The leader still finished ahead.",
    ),
    Card(
        "A clock chimes at regular intervals. From the first chime to the fourth takes 9 seconds.",
        "Seven chimes take 18 seconds.",
        "Seven chimes take 21 seconds.",
        "Four chimes have three gaps of 3 seconds each. Seven chimes have six gaps.",
    ),
    Card(
        "A bag contains 5 white, 6 blue and 7 red balls. Draw blindly without replacement.",
        "Any 4 balls include two of one color.",
        "Any 3 balls include two of one color.",
        "The first three can all be different. The fourth must repeat a color.",
    ),
    Card(
        "Ira is seventh from the front of a line and fifth from the back.",
        "There are 11 people in line.",
        "There are 12 people in line.",
        "Six are ahead of Ira and four behind. Count Ira only once.",
    ),
    Card(
        "A price falls by 20%. The new price then rises by 20%.",
        "The item costs less than it did originally.",
        "The price is back where it started.",
        "Start at 100. The discount takes it to 80. Adding 20% of 80 gives 96.",
    ),
    Card(
        "Six unbroken matches form a triangle with two matches along each side.",
        "The triangle has three corners.",
        "The triangle has six corners.",
        "The joins along straight sides do not make extra corners.",
    ),
    Card(
        "Two distinct positive integers add up to 10. One is greater than 6.",
        "Their product is at most 21.",
        "Their product must be even.",
        "The possible pairs are 1 and 9, 2 and 8, and 3 and 7. Their products are 9, 16 and 21.",
    ),
    Card(
        "If the lighthouse is lit, the port is open. The port is open.",
        "The lighthouse could be dark.",
        "The lighthouse must be lit.",
        "The rule says what happens when the light is on. It allows the port to open at other times too.",
    ),
    Card(
        "Today is Thursday. A cache will be opened exactly 100 days from now.",
        "It will be Saturday.",
        "It will be Sunday.",
        "100 days is 14 full weeks plus 2 days.",
    ),
    Card(
        "Sasha is older than Kolya. Kolya is younger than Lena. Their ages are all different.",
        "Lena could be older than Sasha.",
        "Sasha must be older than Lena.",
        "Kolya is the youngest. The other two could be in either order.",
    ),
    Card(
        "Six players played one match against each of the other players.",
        "They played 15 matches.",
        "They played 30 matches.",
        "Each player had 5 opponents. Divide 30 appearances by 2 players per match.",
    ),
    Card(
        "A cube was painted on all sides and cut into 27 equal cubes, 3 along each edge.",
        "Exactly 6 cubes have one painted face.",
        "Exactly 8 cubes have one painted face.",
        "Only the centers of the six faces have one painted side. The eight corners each have three.",
    ),
    Card(
        "A display shows each whole number from 1 to 20 exactly once.",
        "The digit 1 appears 12 times.",
        "The digit 1 appears 11 times.",
        "There are ten ones in the tens place and two in the units place, in 1 and 11.",
    ),
    Card(
        "A boat goes 12 km at 6 km/h and immediately returns the same way at 3 km/h.",
        "Its average speed is 4 km/h.",
        "Its average speed is 4.5 km/h.",
        "The two legs take 2 and 4 hours. The boat covers 24 km in 6 hours.",
    ),
    Card(
        "Three robots build three lamps in three minutes. They work independently at the same constant rate.",
        "Nine robots build 27 lamps in 9 minutes.",
        "Nine robots build 9 lamps in 9 minutes.",
        "One robot builds one lamp every 3 minutes, so each makes 3 lamps in 9 minutes.",
    ),
    Card(
        "A book has pages numbered 1 through 30, without leading zeros.",
        "The page numbers use 51 digits.",
        "The page numbers use 52 digits.",
        "Nine one-digit numbers and 21 two-digit numbers give 9 + 42 = 51.",
    ),
    Card(
        "Three books are red, blue and green. Red is left of blue. Green is not at either end.",
        "Red is left of green.",
        "Blue is left of green.",
        "Green is in the middle. The only possible order is red, green, blue.",
    ),
    Card(
        "Three consecutive integers add up to 72.",
        "The smallest is 23.",
        "The largest is 26.",
        "The middle number is the mean, 24. Its neighbors are 23 and 25.",
    ),
    Card(
        "Everyone on an island always lies or always tells the truth. Asya says of herself and Borya, “We both lie.”",
        "Borya always tells the truth.",
        "Borya always lies.",
        "An honest Asya could never say that. She lies, so her claim that both lie must be false. Borya is honest.",
    ),
    Card(
        "A bicycle and helmet cost 110 coins together. The bicycle costs 90 coins more than the helmet.",
        "The helmet costs 10 coins.",
        "The helmet costs 20 coins.",
        "Subtract the difference. The remaining 20 coins would buy two helmets.",
    ),
)

ZH = (
    Card(
        "瓦夏在终点前超过了排第二的选手，其他名次没有变化。",
        "瓦夏获得第二名。",
        "瓦夏赢得了比赛。",
        "瓦夏取代了第二名，第一名仍在他前面。",
    ),
    Card(
        "钟声的间隔相同。从第一响到第四响经过了9秒。",
        "敲7响需要18秒。",
        "敲7响需要21秒。",
        "4响之间有3个间隔，每个3秒。7响之间有6个间隔。",
    ),
    Card(
        "袋中有5个白球、6个蓝球和7个红球。闭眼摸球，取出后不放回。",
        "任意4个球中都有两个同色。",
        "任意3个球中都有两个同色。",
        "前三个球可以各不相同，第四个球的颜色必然会重复。",
    ),
    Card(
        "伊拉排队时，从前往后数第七，从后往前数第五。",
        "队里有11人。",
        "队里有12人。",
        "伊拉前面有6人，后面有4人，她自己只算一次。",
    ),
    Card(
        "一件商品先降价20%，再按降价后的价格涨价20%。",
        "商品比最初便宜。",
        "价格回到了原价。",
        "假设原价为100，降价后是80。再加上80的20%，得到96。",
    ),
    Card(
        "用六根完整的火柴摆出一个三角形，每条边由两根火柴组成。",
        "三角形有三个角。",
        "三角形有六个角。",
        "直边上的接缝不会产生新的顶角。",
    ),
    Card(
        "两个不同的正整数之和为10，其中一个大于6。",
        "它们的乘积不超过21。",
        "它们的乘积一定是偶数。",
        "只有1和9、2和8、3和7三种组合。乘积依次是9、16和21。",
    ),
    Card(
        "如果灯塔亮着，港口就开放。现在港口开放了。",
        "灯塔可能没亮。",
        "灯塔一定亮着。",
        "条件只保证灯塔亮时港口开放，并没有规定港口开放时灯塔一定亮。",
    ),
    Card(
        "今天是星期四。恰好100天后将打开一个密藏。",
        "那天是星期六。",
        "那天是星期日。",
        "100天等于14个整星期再加2天。",
    ),
    Card(
        "萨沙比科利亚大，科利亚比列娜小。三人的年龄各不相同。",
        "列娜可能比萨沙大。",
        "萨沙一定比列娜大。",
        "科利亚最小，另外两人谁更大还不确定。",
    ),
    Card(
        "六名选手两两对战，每对选手只比一场。",
        "一共比了15场。",
        "一共比了30场。",
        "每人有5个对手，共30人次。每场两人，所以共有15场。",
    ),
    Card(
        "把正方体的六面涂上颜色，再切成27个相同的小正方体，每条棱分成3段。",
        "恰好6块只有一个面涂了颜色。",
        "恰好8块只有一个面涂了颜色。",
        "只有六个面的中心块各有一个面涂色。八个角块各有三个面涂色。",
    ),
    Card(
        "屏幕从1到20依次显示整数，每个数只出现一次。",
        "数字1出现了12次。",
        "数字1出现了11次。",
        "十位上的1出现10次，个位上的1出现在1和11中，共2次。",
    ),
    Card(
        "船以每小时6公里的速度航行12公里，随即沿原路以每小时3公里的速度返回。",
        "全程平均速度为每小时4公里。",
        "全程平均速度为每小时4.5公里。",
        "去程用了2小时，回程用了4小时。全程24公里，共6小时。",
    ),
    Card(
        "三台机器人用三分钟组装三盏灯。每台独立工作，速度相同且恒定。",
        "九台机器人9分钟能组装27盏灯。",
        "九台机器人9分钟能组装9盏灯。",
        "每台机器人每3分钟组装一盏灯，9分钟能组装三盏。",
    ),
    Card(
        "一本书的页码从1编到30，数字前面不补零。",
        "写页码共用51个数字。",
        "写页码共用52个数字。",
        "9个一位数和21个两位数，共有9 + 42 = 51个数字。",
    ),
    Card(
        "书架上并排放着红、蓝、绿三本书。红书在蓝书左边，绿书不在两端。",
        "红书在绿书左边。",
        "蓝书在绿书左边。",
        "绿书在中间。因此从左到右依次是红、绿、蓝。",
    ),
    Card(
        "三个连续整数之和为72。",
        "最小的数是23。",
        "最大的数是26。",
        "中间的数就是平均数24，另外两个数是23和25。",
    ),
    Card(
        "岛上每个人要么总说谎，要么总说真话。阿夏说自己和鲍里亚「我们俩都说谎」。",
        "鲍里亚总说真话。",
        "鲍里亚总说谎。",
        "如果阿夏说真话，她就不能这样说。她在说谎，所以两人不可能都说谎，鲍里亚说真话。",
    ),
    Card(
        "自行车和头盔一共值110枚硬币。自行车比头盔贵90枚硬币。",
        "头盔值10枚硬币。",
        "头盔值20枚硬币。",
        "减去差价，剩下20枚硬币，正好是两个头盔的价格。",
    ),
)

FACTS = tuple(part for cards in zip(CARDS, EN, ZH, strict=True) for part in zip(*cards, strict=True))
