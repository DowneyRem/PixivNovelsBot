import logging

from telegram import Update
from telegram.ext import ContextTypes

from keyboards import (
	down_author_keyboard,
	down_novel_keyboard,
	down_novel_series_keyboard,
	down_series_keyboard,
)
from services.download_service import (
	DownloadInvalidLinkError,
	DownloadService,
	DownloadUnsupportedLinkError,
)
from sources.errors import SourceError


logger = logging.getLogger(__name__)


async def download(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	message = update.effective_message
	if message is None or not message.text:
		return
	service = DownloadService()
	try:
		offer = await service.inspect_text(message.text)
	except DownloadInvalidLinkError:
		await message.reply_text("请发送一个 Pixiv 或 Linpx 的小说、系列或作者链接。")
		return
	except DownloadUnsupportedLinkError:
		await message.reply_text("暂不支持该链接。请发送 Pixiv 或 Linpx 的小说、系列或作者链接。")
		return
	except SourceError as exc:
		await message.reply_text(str(exc))
		return
	except Exception:
		logger.exception("检查下载链接失败")
		await message.reply_text("获取作品信息失败，请稍后重试。")
		return

	if offer.kind == "novel":
		markup = down_novel_series_keyboard(offer.link) if offer.has_series else down_novel_keyboard(offer.link)
	elif offer.kind == "series":
		markup = down_series_keyboard(offer.link)
	else:
		markup = down_author_keyboard(offer.link)
	await message.reply_text(offer.description, reply_markup=markup)
