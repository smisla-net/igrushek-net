"""Private studio cards for milestones, collectible animals and weekly play."""

from PIL import Image, ImageDraw, ImageOps

from app.graphics.brand import (
    ACCENT,
    DARK,
    INK,
    LIGHT,
    PAD,
    PAPER,
    SPAN,
    W,
    centre,
    display,
    illustration,
    jpeg,
    paste_icon,
    pose,
    sticker,
    text,
    underline,
    wordmark,
)
from app.graphics.rendering import artwork
from app.locales import t, tr


def _header(title, note, mascot, height, *, dark=False):
    colors = DARK if dark else LIGHT
    im = Image.new("RGB", (W, height), colors["paper"])
    wordmark(im, 95, dark=dark)
    display(im, [title], PAD - 2, 175, 508, 76, colors["ink"])
    text(im, note, PAD, 251, 35, colors["dim"], 518, face="Bold")
    centre(im, illustration(mascot, 256, 200, dark), 742, 171)
    return im


@artwork
def achievements(title, items):
    earned = sum(done >= goal for _, _, done, goal in items)
    note = tr("Открыто", "Unlocked", "已解锁") + f"  {earned} / {len(items)}"
    im = _header(title, note, pose("victory", "spin", "magic", "present"), 850)
    d = ImageDraw.Draw(im)
    for i, (icon, name, current, goal) in enumerate(items):
        y = 343 + i * 78
        finished = current == goal
        if i:
            d.line((PAD, y - 39, W - PAD, y - 39), fill=LIGHT["line"], width=2)
        d.ellipse((PAD, y - 32, PAD + 64, y + 32), INK if finished else LIGHT["tint"])
        paste_icon(im, icon, PAD + 32, y, 47)
        text(im, name, PAD + 82, y, 37, INK, 305, face="Bold")
        x = 501
        width = 194
        d.rounded_rectangle((x, y - 9, x + width, y + 9), 9, LIGHT["line"])
        if current:
            extent = max(18, round(width * current / goal))
            d.rounded_rectangle((x, y - 9, x + extent, y + 9), 9, ACCENT)
        text(
            im,
            f"{current} / {goal}",
            W - PAD,
            y,
            36,
            INK if finished else LIGHT["dim"],
            163,
            "r",
            face="Bold",
        )
    return jpeg(im)


@artwork
def collection(title, items):
    count = sum(unlocked for _, _, unlocked, _ in items)
    note = tr("В коллекции", "Collected", "已收集") + f"  {count} / {len(items)}"
    im = _header(title, note, pose("present", "love", "wink", "magic"), 814, dark=True)
    d = ImageDraw.Draw(im)
    gap = 15
    w = (SPAN - 2 * gap) // 3
    for i, (icon, name, unlocked, selected) in enumerate(items):
        x = PAD + i % 3 * (w + gap)
        y = 310 + i // 3 * 216
        cx = x + w // 2
        bg = ACCENT if selected else PAPER if unlocked else DARK["tint"]
        d.rounded_rectangle((x, y, x + w, y + 200), radius=30, fill=bg)
        # Keep the same silhouettes visible while the actual badge is locked.
        badge = sticker(icon, 110)
        if not unlocked:
            muted = ImageOps.grayscale(badge).convert("RGBA")
            muted.putalpha(badge.getchannel("A"))
            badge = muted
        centre(im, badge, cx, y + 78)
        if selected:
            d.ellipse((x + w - 58, y + 10, x + w - 12, y + 56), INK)
            d.line((x + w - 47, y + 33, x + w - 39, y + 41, x + w - 24, y + 24), PAPER, width=5)
        elif not unlocked:
            paste_icon(im, "🔒", cx + 52, y + 120, 42)
        text(im, name, cx, y + 161, 36, INK if unlocked else DARK["dim"], w - 32, "m", face="Bold")
    return jpeg(im)


@artwork
def week(title, date_span, stats, days):
    im = _header(title, date_span + "   UTC", pose("run", "flight", "victory", "playpad"), 826)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((PAD, 305, W - PAD, 447), 28, INK)
    for i, (label, value) in enumerate(
        ((t("Победы"), stats.wins), (t("Ничьи"), stats.draws), (t("Поражения"), stats.losses))
    ):
        x = PAD + i * SPAN // 3
        if i:
            d.line((x, 330, x, 422), fill=DARK["line"], width=2)
        centre_x = x + SPAN // 6
        text(im, str(value), centre_x, 355, 60, PAPER, 218, "m")
        text(im, label, centre_x, 407, 31, DARK["dim"], 218, "m", face="Bold")
    text(im, tr("Партий за день", "Games per day", "每日场次"), PAD, 504, 39, INK, 474, face="Bold")
    total = tr("Всего", "Total", "共") + f"  {stats.played}"
    text(im, total, W - PAD, 504, 38, INK, 275, "r", face="Bold")
    underline(im, W - PAD - 88, 531, 88)
    labels = tr(
        "Пн Вт Ср Чт Пт Сб Вс", "Mon Tue Wed Thu Fri Sat Sun", "周一 周二 周三 周四 周五 周六 周日"
    ).split()
    peak = max(days) or 1
    for i, (label, count) in enumerate(zip(labels, days, strict=True)):
        x = PAD + round(SPAN * (i + 0.5) / 7)
        h = max(6, round(116 * count / peak))
        if count:
            d.rounded_rectangle((x - 34, 700 - h, x + 34, 700), min(h // 2, 14), ACCENT)
        else:
            d.rounded_rectangle((x - 34, 694, x + 34, 700), 3, LIGHT["line"])
        text(im, str(count), x, 673 - h, 35, INK if count else LIGHT["dim"], 100, "m", face="Bold")
        text(im, label, x, 735, 32, LIGHT["dim"], 99, "m", face="Bold")
    return jpeg(im)
