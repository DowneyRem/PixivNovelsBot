"""下载成功日志发到测试频道；频道没配或发送失败都不影响下载。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import handlers.telegram.log_channel as log_channel
from handlers.callbacks.download import download_log_text


def run(coro):
	return asyncio.run(coro)


class FakeBot:
	def __init__(self, *, fail: bool = False) -> None:
		self.messages: list[dict] = []
		self.fail = fail

	async def send_message(self, **kwargs) -> None:
		if self.fail:
			raise RuntimeError("Telegram 挂了")
		self.messages.append(kwargs)


def test_download_log_escapes_name_and_caption() -> None:
	user = SimpleNamespace(id=7, first_name="A<B", last_name=None)

	text = download_log_text("novel", user, "cap & more")

	assert text.startswith("#下载单篇 ")
	assert "A&lt;B" in text
	assert "tg://user?id=7" in text
	assert "cap &amp; more" in text


def test_log_skipped_when_channel_missing(monkeypatch) -> None:
	monkeypatch.setattr(log_channel, "TEST_CHANNEL", "")
	bot = FakeBot()

	ok = run(log_channel.log_to_test_channel(SimpleNamespace(bot=bot), "hello"))

	assert ok is False
	assert bot.messages == []


def test_log_send_failure_returns_false(monkeypatch) -> None:
	monkeypatch.setattr(log_channel, "TEST_CHANNEL", "@test")
	bot = FakeBot(fail=True)

	ok = run(log_channel.log_to_test_channel(
		SimpleNamespace(bot=bot), "<b>ok</b>", parse_mode="HTML"))

	assert ok is False


def test_log_sends_when_channel_configured(monkeypatch) -> None:
	monkeypatch.setattr(log_channel, "TEST_CHANNEL", "@test")
	bot = FakeBot()

	ok = run(log_channel.log_to_test_channel(SimpleNamespace(bot=bot), "已下载"))

	assert ok is True
	assert bot.messages == [{
		"chat_id": "@test",
		"text": "已下载",
		"parse_mode": None,
		"disable_web_page_preview": True,
	}]
