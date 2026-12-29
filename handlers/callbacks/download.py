"""下载按钮：dn / ds / dst / dsz / dan。"""

from __future__ import annotations

import asyncio
import html
import logging

from telegram import Update, User
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from handlers.telegram.log_channel import log_to_test_channel
from handlers.telegram.upload import upload_file
from keyboards import down_series_keyboard, import_to_legado_keyboard
from services.download_service import (
	DownloadArtifact,
	DownloadInvalidLinkError,
	DownloadOutcome,
	DownloadQuotaExceededError,
	DownloadService,
	DownloadUnsupportedActionError,
	get_author_pack_limiter,
)
from sources.errors import SourceError


logger = logging.getLogger(__name__)

STARTED = "开始打包，完成后会发到这个对话。"
BUSY = "已有一个作者整包在打包，请稍后再试。"
_KIND_TAGS = {
	"novel": "单篇",
	"series": "系列",
	"author": "作者",
}


def download_log_text(kind: str, user: User | None, caption: str) -> str:
	"""下载留档：动作 + 申请人 + 文件说明。HTML 里的昵称和说明都要转义。"""
	tag = _KIND_TAGS.get(kind, "")
	if user is not None:
		name = f"{user.first_name} {user.last_name if user.last_name else ''}".strip()
		linked = f'<a href="tg://user?id={user.id}">{html.escape(name or "未知用户")}</a>'
		header = f"#下载{tag} {linked}（#u{user.id}）"
	else:
		header = tag
	return "\n".join([header, html.escape(caption)])


def _chat_id(update: Update) -> int | str | None:
	chat = getattr(update, "effective_chat", None)
	return chat.id if chat is not None else None


def _error_text(error: Exception) -> str | None:
	if isinstance(error, DownloadInvalidLinkError):
		return "请发送一个有效的小说、系列或作者链接。"
	if isinstance(error, DownloadUnsupportedActionError):
		return "暂不支持该下载操作。"
	if isinstance(error, DownloadQuotaExceededError):
		return str(error)
	if isinstance(error, SourceError):
		return str(error)
	if isinstance(error, FileNotFoundError):
		return "没有找到生成的文件，请重试。"
	if isinstance(error, OSError):
		return "生成文件失败，请稍后重试。"
	return None


async def _tell(query, context, chat_id, text: str) -> None:
	if query is not None:
		try:
			await query.edit_message_text(text)
			return
		except Exception:
			logger.warning("编辑下载提示失败", exc_info=True)
	if chat_id is None:
		return
	try:
		await context.bot.send_message(chat_id=chat_id, text=text)
	except Exception:
		logger.warning("发送下载提示失败", exc_info=True)


async def _send(
	context,
	artifact: DownloadArtifact,
	chat_id: int | str,
	*,
	user: User | None = None,
) -> str:
	file_id = await upload_file(
		context,
		chat_id=chat_id,
		path=artifact.path,
		file_id=artifact.file_id,
		filename=artifact.filename,
		caption=artifact.caption,
		reply_markup=import_to_legado_keyboard(artifact.target_link) if artifact.target_link else None,
	)
	# 文件已经到用户手里再留档。日志发不出去不影响下载。
	caption = (artifact.caption or "").strip() or artifact.filename or artifact.kind
	await log_to_test_channel(
		context,
		download_log_text(artifact.kind, user, caption),
		parse_mode=ParseMode.HTML,
	)
	return file_id


async def choose_series_format(update: Update, link: str) -> None:
	query = update.callback_query
	text = "这个系列已有 txt 和 zip，请选择格式。"
	markup = down_series_keyboard(link, auto=False)
	if query is not None:
		await query.edit_message_text(text, reply_markup=markup)


async def _finish(query, outcome: DownloadOutcome) -> None:
	if query is not None and outcome.artifact is not None:
		try:
			await query.edit_message_text("文件已发送。")
		except Exception:
			logger.warning("更新下载完成提示失败", exc_info=True)


def _background_author_pack(action: str, user: User | None, context, service: DownloadService, link: str) -> bool:
	if action != "dan" or user is None or getattr(context, "application", None) is None:
		return False
	return not service.has_cached_author_pack(link)


async def _enqueue_author_pack(update, context, *, service: DownloadService, link: str, user: User) -> None:
	query = update.callback_query
	chat_id = _chat_id(update)
	limiter = get_author_pack_limiter()
	if not limiter.try_acquire():
		await _tell(query, context, chat_id, BUSY)
		return
	try:
		service.reserve_author_quota(user.id)
	except DownloadQuotaExceededError as error:
		limiter.release()
		await _tell(query, context, chat_id, str(error))
		return
	except Exception:
		limiter.release()
		raise
	await _tell(query, context, chat_id, STARTED)
	try:
		context.application.create_task(_run_author_pack(
			update, context, service=service, link=link, user=user, chat_id=chat_id,
		))
	except Exception:
		limiter.release()
		service.refund_author_quota(user.id)
		raise


async def _run_author_pack(update, context, *, service, link, user, chat_id) -> None:
	query = update.callback_query
	limiter = get_author_pack_limiter()
	entered = False

	async def run() -> DownloadOutcome:
		nonlocal entered
		entered = True
		return await service.deliver(
			"dan", link,
			upload=lambda artifact: _send(context, artifact, chat_id, user=user),
			user_id=user.id,
			quota_reserved=True,
		)

	try:
		try:
			outcome = await run()
		finally:
			limiter.release()
	except asyncio.CancelledError:
		if not entered:
			service.refund_author_quota(user.id)
		raise
	except Exception as error:
		text = _error_text(error) or "生成文件失败，请稍后重试。"
		if _error_text(error) is None:
			logger.exception("作者打包失败 link=%s", link)
		await _tell(query, context, chat_id, text)
		return
	if outcome.format_choice_link:
		await choose_series_format(update, outcome.format_choice_link)
		return
	await _finish(query, outcome)


async def download(update: Update, context: ContextTypes.DEFAULT_TYPE, *, data: str) -> None:
	query = update.callback_query
	user = update.effective_user
	action, _, link = data.partition(";")
	service = DownloadService()
	if not service.supports_action(action):
		await _tell(query, context, _chat_id(update), "暂不支持该下载操作。")
		return
	if user is not None and _background_author_pack(action, user, context, service, link):
		await _enqueue_author_pack(update, context, service=service, link=link, user=user)
		return
	chat_id = _chat_id(update)
	if chat_id is None:
		return
	if query is not None:
		await query.edit_message_text("正在获取文件，请稍候。")
	try:
		outcome = await service.deliver(
			action, link,
			upload=lambda artifact: _send(context, artifact, chat_id, user=user),
			user_id=user.id if user is not None else None,
		)
	except Exception as error:
		text = _error_text(error) or "生成文件失败，请稍后重试。"
		if _error_text(error) is None:
			logger.exception("下载失败 link=%s", link)
		await _tell(query, context, chat_id, text)
		return
	if outcome.format_choice_link:
		await choose_series_format(update, outcome.format_choice_link)
		return
	await _finish(query, outcome)
