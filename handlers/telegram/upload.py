"""把本地文件或已有 file_id 发给私聊。"""

from __future__ import annotations

from pathlib import Path

from telegram import InlineKeyboardMarkup, Message
from telegram.ext import ContextTypes


async def upload_file(
	context: ContextTypes.DEFAULT_TYPE,
	*,
	chat_id: int | str,
	path: Path | None,
	file_id: str | None,
	filename: str | None,
	caption: str,
	reply_markup: InlineKeyboardMarkup | None = None,
) -> str:
	caption = (caption or "")[:1024]
	if file_id:
		message: Message = await context.bot.send_document(
			chat_id=chat_id,
			document=file_id,
			filename=filename or None,
			caption=caption or None,
			reply_markup=reply_markup,
		)
	elif path is not None:
		with path.open("rb") as handle:
			message = await context.bot.send_document(
				chat_id=chat_id,
				document=handle,
				filename=filename or path.name,
				caption=caption or None,
				reply_markup=reply_markup,
			)
	else:
		raise FileNotFoundError("没有可发送的文件")
	document = message.document
	return document.file_id if document is not None else ""
