"""未捕获异常上报：把 ``logs/bot.log`` 发到测试频道。

从 ``bot.py`` 抽出，供全局 ``error_handler`` 复用。
不再往测试频道发 traceback 文字；上传副本会脱敏，本机日志原文件不改。
本模块只依赖 ``config`` / ``utils``，不 import ``bot``，避免循环依赖。
"""

from __future__ import annotations

import logging
from io import BytesIO
from pathlib import Path

from telegram.error import NetworkError

from config import BOT_TOKEN, PIXIV_TOKENS, TEST_CHANNEL
from utils.error_report import (
	ErrorReporter,
	error_signature,
	redact_secrets,
	update_line,
)


logger = logging.getLogger(__name__)

BOT_LOG_FILE = Path("logs/bot.log")
_error_reporter = ErrorReporter()
# 日志里可能带请求 URL / 刷新令牌，上传前统一替换成 ***
_ERROR_SECRETS = (BOT_TOKEN, *PIXIV_TOKENS)
_CAPTION = "⚠️ Bot 报错，见附件 bot.log"


def _caption(suppressed: int) -> str:
	if suppressed:
		return f"{_CAPTION}\n另有 {suppressed} 条同类错误触发限流未单独发送"
	return _CAPTION


def flush_log_files() -> None:
	"""把已写进内存的日志刷到 bot.log，保证刚发生的异常进得了上传副本。"""
	for handler in logging.getLogger().handlers:
		try:
			handler.flush()
		except Exception:
			logger.debug("刷新日志失败", exc_info=True)


def read_log_for_upload(path: Path, secrets: tuple[str, ...]) -> bytes | None:
	"""读日志并脱敏；文件不存在或为空时返回 None。"""
	if not path.is_file():
		return None
	text = path.read_text(encoding="utf-8", errors="replace")
	if not text:
		return None
	return redact_secrets(text, secrets).encode("utf-8")


async def send_error_report(context, *, caption: str) -> None:
	"""把 bot.log 发到测试频道；失败只写日志，绝不影响 Bot 运行。"""
	try:
		flush_log_files()
		payload = read_log_for_upload(BOT_LOG_FILE, _ERROR_SECRETS)
		if payload is None:
			logger.warning("错误上报跳过：%s 不存在或为空", BOT_LOG_FILE)
			return
		document = BytesIO(payload)
		document.name = BOT_LOG_FILE.name
		await context.bot.send_document(
			chat_id=TEST_CHANNEL,
			document=document,
			filename=BOT_LOG_FILE.name,
			caption=caption,
		)
	except Exception:
		logger.exception("错误上报发送失败")


def report_unhandled_error(update, context, error: BaseException) -> bool:
	"""把未处理异常按限流上报为 bot.log；返回是否已排队发送。"""
	if not TEST_CHANNEL:
		return False
	if not _error_reporter.should_send(error_signature(error)):
		return False

	suppressed = _error_reporter.take_suppressed()
	note = update_line(update)
	if suppressed:
		note += f"\n另有 {suppressed} 条同类错误触发限流未单独发送"
	logger.error(
		"未处理异常，准备把 bot.log 发到测试频道：%s\n%s",
		error_signature(error), note)
	application = getattr(context, "application", None)
	if application is None:
		logger.warning("没有 Application，错误上报已跳过")
		return False
	application.create_task(
		send_error_report(context, caption=_caption(suppressed)))
	return True


def _polling_network_blip(update, error: BaseException | None) -> bool:
	"""拉更新失败时 PTB 传入的 update 是 None，轮询循环会自己重试。

	带更新的网络错误（例如回复用户时握手失败）仍按未处理异常上报。
	"""
	return update is None and isinstance(error, NetworkError)


async def error_handler(update, context) -> None:
	"""未捕获异常：写日志，并按限流把 bot.log 发到测试频道。

	拉更新时的网络抖动只记警告。给用户的短回复在 ``bot.py`` 里另发。
	"""
	error = context.error
	if _polling_network_blip(update, error):
		logger.warning("拉更新时网络中断，将自动重试: %s", error)
		return
	logger.error("更新处理出错: %s", error, exc_info=error)
	report_unhandled_error(update, context, error)
