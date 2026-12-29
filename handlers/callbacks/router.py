"""按钮分发。"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from handlers.callbacks.download import download
from handlers.callbacks.notice import notice_cancel, notice_confirm
from services.download_service import DownloadInvalidLinkError, DownloadService, DownloadUnsupportedLinkError
from sources.errors import SourceError


logger = logging.getLogger(__name__)

# 这两个按钮自己 answer，失败时要弹窗，不能先答掉。
SELF_ANSWER_ACTIONS = {"ncy", "ncn"}


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	query = update.callback_query
	if query is None:
		return
	data = query.data or ""
	action, _, link = data.partition(";")
	if action not in SELF_ANSWER_ACTIONS:
		await query.answer()
	if action == "ncy":
		await notice_confirm(update, context, data=data)
		return
	if action == "ncn":
		await notice_cancel(update, context, data=data)
		return
	if action == "ignore":
		try:
			await query.delete_message()
		except Exception:
			logger.warning("删除取消消息失败", exc_info=True)
		return
	if action == "ba":
		await _show_author(update, context, link)
		return
	if DownloadService.supports_action(action):
		await download(update, context, data=data)
		return
	await query.edit_message_text("这个按钮已经不用了，请重新发送链接。")


async def _show_author(update: Update, context: ContextTypes.DEFAULT_TYPE, link: str) -> None:
	from keyboards import down_author_keyboard

	query = update.callback_query
	service = DownloadService()
	try:
		offer = await service.inspect_link(link)
		author = offer if offer.kind == "author" else await service.inspect_link(offer.author_url)
	except (DownloadInvalidLinkError, DownloadUnsupportedLinkError, SourceError) as exc:
		if query is not None:
			await query.edit_message_text(str(exc))
		return
	except Exception:
		logger.exception("查看作者失败 link=%s", link)
		if query is not None:
			await query.edit_message_text("获取作者信息失败，请稍后重试。")
		return
	if query is not None:
		await query.edit_message_text(author.description, reply_markup=down_author_keyboard(author.link))
