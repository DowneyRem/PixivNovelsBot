"""handlers.sync：/sync 的管理员校验、结果文案与消息编辑。"""

from __future__ import annotations

import asyncio
import importlib

from policy.admin import AdminDecision, AdminPolicy
from services.sync_service import SyncResult


sync_module = importlib.import_module("handlers.sync")


def run(coro):
	return asyncio.run(coro)


class FakeUser:
	id = 42


class FakeNotice:
	def __init__(self) -> None:
		self.edits: list[tuple[str, dict]] = []
		self.fail = False

	async def edit_text(self, text: str, **kwargs) -> None:
		if self.fail:
			raise RuntimeError("message can't be edited")
		self.edits.append((text, kwargs))


class FakeMessage:
	def __init__(self) -> None:
		self.replies: list[tuple[str, dict]] = []
		self.notice = FakeNotice()

	async def reply_text(self, text: str, **kwargs):
		self.replies.append((text, kwargs))
		return self.notice if len(self.replies) == 1 else None


class FakeUpdate:
	def __init__(self) -> None:
		self.effective_user = FakeUser()
		self.effective_message = FakeMessage()


class FakeContext:
	def __init__(self, *args: str) -> None:
		self.args = list(args)
		self.bot = None


class FakeService:
	def __init__(self, result: SyncResult) -> None:
		self._result = result
		self.calls = 0

	async def sync(self) -> SyncResult:
		self.calls += 1
		return self._result


class FakeAdminPolicy:
	def __init__(self, allowed: bool) -> None:
		self.allowed = allowed

	async def check(self, user_id):
		return AdminDecision(str(user_id), self.allowed, "admin" if self.allowed else "user")


def patch_service(monkeypatch, result: SyncResult, *, admin: bool = True) -> FakeService:
	service = FakeService(result)
	monkeypatch.setattr(sync_module, "SyncDataService", lambda: service)
	monkeypatch.setattr(
		sync_module, "get_admin_policy",
		lambda *args, **kwargs: FakeAdminPolicy(admin))
	return service


def test_sync_command_reports_success(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(True, "数据同步到私有仓库成功！"))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	assert update.effective_message.replies[0][0].startswith("⏳")
	text, kwargs = update.effective_message.notice.edits[-1]
	assert "已同步到私有仓库" in text
	assert "数据同步到私有仓库成功！" not in text
	assert "<pre>" not in text
	assert kwargs["parse_mode"] == "HTML"


def test_sync_command_accepts_data_argument(monkeypatch) -> None:
	service = patch_service(monkeypatch, SyncResult(True, "ok"))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext("DATA")))

	assert service.calls == 1
	assert "运营数据" in update.effective_message.replies[0][0]


def test_sync_command_unknown_argument_replies_usage(monkeypatch) -> None:
	service = patch_service(monkeypatch, SyncResult(True, "ok"))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext("linpx")))

	assert len(update.effective_message.replies) == 1
	assert update.effective_message.replies[0][0] == sync_module.USAGE
	assert update.effective_message.notice.edits == []
	assert service.calls == 0


def test_accepts_sync_args() -> None:
	assert sync_module.accepts_sync_args(None) is True
	assert sync_module.accepts_sync_args([]) is True
	assert sync_module.accepts_sync_args([" Data "]) is True
	assert sync_module.accepts_sync_args(["linpx"]) is False


def test_sync_command_reports_skipped(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(True, "没有发现数据变动，跳过同步。", skipped=True))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	text, _ = update.effective_message.notice.edits[-1]
	assert "没有数据变动" in text


def test_sync_command_reports_failure(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(False, "fatal: unable to access", returncode=128))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	text, _ = update.effective_message.notice.edits[-1]
	assert "退出码 128" in text
	assert "fatal: unable to access" in text


def test_sync_command_reports_missing_script_without_fake_code(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(False, "同步脚本不存在：/tmp/sync_data.py"))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	text, _ = update.effective_message.notice.edits[-1]
	assert "数据同步失败" in text
	assert "退出码" not in text
	assert "同步脚本不存在" in text


def test_sync_command_reports_timeout(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(False, "等待其他同步任务超时", timed_out=True))
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	text, _ = update.effective_message.notice.edits[-1]
	assert "超时" in text


def test_sync_command_falls_back_when_edit_fails(monkeypatch) -> None:
	patch_service(monkeypatch, SyncResult(True, "ok"))
	update = FakeUpdate()
	update.effective_message.notice.fail = True

	run(sync_module.sync(update, FakeContext()))

	assert len(update.effective_message.replies) == 2
	assert "已同步到私有仓库" in update.effective_message.replies[-1][0]


def test_sync_command_requires_admin(monkeypatch) -> None:
	service = patch_service(monkeypatch, SyncResult(True, "ok"), admin=False)
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	assert len(update.effective_message.replies) == 1
	assert update.effective_message.replies[0][0] == sync_module.DENIED
	assert "测试频道管理员" in update.effective_message.replies[0][0]
	assert update.effective_message.notice.edits == []
	assert service.calls == 0


def test_sync_command_denies_without_channel_lookup(monkeypatch) -> None:
	service = patch_service(monkeypatch, SyncResult(True, "ok"))
	monkeypatch.setattr(
		sync_module, "get_admin_policy", lambda *args, **kwargs: AdminPolicy())
	update = FakeUpdate()

	run(sync_module.sync(update, FakeContext()))

	assert update.effective_message.replies[0][0] == sync_module.DENIED
	assert service.calls == 0


def test_format_escapes_html_and_truncates() -> None:
	text = sync_module.format_sync_result(SyncResult(False, "<b>boom</b>"))

	assert "&lt;b&gt;boom&lt;/b&gt;" in text
	assert "<b>boom</b>" not in text


def test_format_output_is_capped() -> None:
	text = sync_module.format_sync_result(SyncResult(False, "x" * 5000))

	assert "已截断" in text
	assert len(text) < 5000
