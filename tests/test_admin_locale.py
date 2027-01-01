"""Admin screens use the operator's locale. Messages and names stay literal."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from app.catalog import GAMES
from app.locales import title, using
from app.management import admin, audience, broadcast
from app.model import Invalid


@pytest.fixture
def pool(monkeypatch):
    monkeypatch.setenv("BOT_ADMIN_IDS", "100")
    monkeypatch.setattr(admin.picture, "cover", lambda *args: b"")
    return AsyncMock()


@pytest.mark.parametrize(
    "lang,active,latency,buttons,denied",
    [
        ("ru", "Активны", "Задержки", "Кнопки", "Доступ закрыт."),
        ("en", "Active", "Latency", "Buttons", "Access restricted."),
        ("zh", "活跃", "延迟", "按钮", "访问受限。"),
    ],
)
async def test_dashboard_and_metrics(pool, lang, active, latency, buttons, denied):
    with using(lang):
        pool.fetchrow.return_value = dict.fromkeys(
            ("total", "day", "week", "subscribed", "reachable", "ru", "en", "zh", "blocked"), 1
        )
        pool.fetchval.return_value = 3
        pool.fetch.return_value = [{"game": "fleet", "n": 2, "total": 2}]
        home = await admin.screen(pool, {"uid": 100, "page": "admin.home"})
        assert active in home.text and title(GAMES["fleet"]) in home.text
        assert home.keyboard.inline_keyboard[0][0].switch_inline_query_current_chat
        button = next(
            b for row in home.keyboard.inline_keyboard for b in row if b.callback_data == "a:latency"
        )
        assert latency in button.text and button.callback_data == "a:latency"

        pool.fetchrow.return_value = (1, 2.5)
        pool.fetch.return_value = [
            {"summary": {"ms": {"controls": {"300": 2}}, "events": {}, "jobs": 2, "alert": True}}
        ]
        page = await admin.screen(pool, {"uid": 100, "page": "admin.latency"})
        assert latency in page.text and buttons in page.text and "300 / 300 / 300" in page.text
        with pytest.raises(Invalid) as exc:
            await admin.screen(pool, {"uid": 101, "page": "admin.home"})
        assert str(exc.value) == denied


@pytest.mark.parametrize(
    "lang,send,queued",
    [("ru", "Отправить", "В очереди"), ("en", "Send", "Queued"), ("zh", "发送", "排队中")],
)
async def test_campaign_text_and_recipient_locale(pool, lang, send, queued):
    body = "🎲 <Test> {count} & 你好"
    with using(lang):
        pool.fetchrow.return_value = {"audience": "all", "body": body, "recipients": 1}
        page = await admin.screen(pool, {"uid": 100, "page": "admin.preview.demo"})
        assert "&lt;Test&gt; {count} &amp; 你好" in page.text
        assert send in page.keyboard.inline_keyboard[0][0].text

        pool.fetch.return_value = [
            {
                "id": "demo",
                "status": "queued",
                "send_at": datetime.now(UTC),
                "excerpt": body,
                "sent": 0,
                "total": 1,
                "failed": 0,
                "skipped": 0,
                "uncertain": 0,
            }
        ]
        page = await admin.screen(pool, {"uid": 100, "page": "admin.reports"})
        assert queued in page.text and "&lt;Test&gt;" in page.text

        pool.fetchrow.return_value = {
            "uid": 2,
            "author": 100,
            "campaign": "demo",
            "audience": "all",
            "body": body,
        }
        pool.fetchrow.side_effect = [pool.fetchrow.return_value, {"lang": "zh", "bot_id": 0}]
        bot = AsyncMock()
        await broadcast.deliver(pool, bot)
        assert bot.send_message.await_args.args == (2, body)
        assert "退订" in str(bot.send_message.await_args.kwargs["reply_markup"])
        profile = audience.settings({"lang": lang, "news": True, "uid": 100})
        assert {"ru": "Настройки", "en": "Settings", "zh": "设置"}[lang] in profile.text
