"""管理员命令：`/sync` 让 `data/` 与私有仓库双向同步。

只同步运营数据：提交本地 JSON、拉取私有仓库远端更新并按需推送。
权限只认测试频道里的管理员。
"""

from __future__ import annotations

import html
import logging

from telegram import Update
from telegram.ext import ContextTypes

from handlers.telegram.membership import get_admin_policy
from services.sync_service import SyncDataService, SyncResult


logger = logging.getLogger(__name__)

MAX_OUTPUT = 1500
DENIED = "⚠️ 仅测试频道管理员可以同步运营数据"
USAGE = "/sync：同步运营数据到私有仓库"
NOTICE = "⏳ 正在同步运营数据到私有仓库…"


def accepts_sync_args(args: list[str] | None) -> bool:
	"""省略参数，或只写 data（大小写不敏感）。其他参数不执行。"""
	if not args:
		return True
	return args[0].strip().lower() == "data"


def format_sync_result(result: SyncResult) -> str:
	"""把同步结果翻译成 Telegram HTML 文案。"""
	if result.timed_out:
		return "❌ 数据同步超时，可能正有另一个同步任务在跑，请稍后再试。" + _output(result.output)
	if result.ok and result.skipped:
		return "✅ 没有数据变动，已跳过同步。"
	if result.ok:
		return "✅ 运营数据已同步到私有仓库。"
	detail = f"（退出码 {result.returncode}）" if result.returncode else ""
	return f"❌ 数据同步失败{detail}，可稍后重试。" + _output(result.output)


def _output(text: str) -> str:
	body = (text or "").strip() or "（脚本没有输出）"
	if len(body) > MAX_OUTPUT:
		body = body[:MAX_OUTPUT] + "\n…（输出过长，已截断）"
	return f"\n<pre>{html.escape(body)}</pre>"


async def sync(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	"""/sync：仅限管理员，提交并拉取私有数据仓库。"""
	message = update.effective_message
	user = update.effective_user
	if message is None or user is None:
		return

	decision = await get_admin_policy(context.bot).check(user.id)
	if not decision.allowed:
		logger.warning(
			"非管理员尝试同步运营数据 user=%s status=%s", user.id, decision.status)
		await message.reply_text(DENIED)
		return

	if not accepts_sync_args(context.args):
		logger.warning("未知的同步参数 user=%s args=%s", user.id, context.args)
		await message.reply_text(USAGE)
		return

	notice = await message.reply_text(NOTICE)
	result = await SyncDataService().sync()
	logger.info(
		"数据同步请求 user=%s ok=%s code=%s skipped=%s",
		user.id, result.ok, result.returncode, result.skipped,
	)

	text = format_sync_result(result)
	if notice is not None:
		try:
			await notice.edit_text(text, parse_mode="HTML")
			return
		except Exception:
			logger.warning("编辑同步结果消息失败，改为新消息", exc_info=True)
	await message.reply_text(text, parse_mode="HTML")
