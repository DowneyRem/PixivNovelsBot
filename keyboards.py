from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def down_novel_keyboard(link: str) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[
		InlineKeyboardButton("📄 下载本章", callback_data=f"dn;{link}"),
		InlineKeyboardButton("👤 查看作者", callback_data=f"ba;{link}"),
		InlineKeyboardButton("🗑️ 取消", callback_data="ignore"),
	]])


def down_novel_series_keyboard(link: str) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([
		[
			InlineKeyboardButton("📒 下载系列 txt", callback_data=f"dst;{link}"),
			InlineKeyboardButton("📚 下载系列 zip", callback_data=f"dsz;{link}"),
			InlineKeyboardButton("🤖 自动选择", callback_data=f"ds;{link}"),
		],
		[
			InlineKeyboardButton("📄 下载本章", callback_data=f"dn;{link}"),
			InlineKeyboardButton("👤 查看作者", callback_data=f"ba;{link}"),
			InlineKeyboardButton("🗑️ 取消", callback_data="ignore"),
		],
	])


def down_series_keyboard(link: str, auto: bool = True) -> InlineKeyboardMarkup:
	row = [
		InlineKeyboardButton("📒 下载系列 txt", callback_data=f"dst;{link}"),
		InlineKeyboardButton("📚 下载系列 zip", callback_data=f"dsz;{link}"),
	]
	second = []
	if auto:
		row.append(InlineKeyboardButton("🤖 自动选择", callback_data=f"ds;{link}"))
		second.append(InlineKeyboardButton("📄 下载首章", callback_data=f"dn;{link}"))
	second.extend([
		InlineKeyboardButton("👤 查看作者", callback_data=f"ba;{link}"),
		InlineKeyboardButton("🗑️ 取消", callback_data="ignore"),
	])
	return InlineKeyboardMarkup([row, second])


def import_to_legado_keyboard(link: str) -> InlineKeyboardMarkup:
	"""开源阅读：下载客户端、导入书源、把当前作品加入书架。"""
	return InlineKeyboardMarkup([
		[
			InlineKeyboardButton(
				"🔊 Pixiv 书源频道",
				url="https://t.me/PixivSource"),
			InlineKeyboardButton(
				"⬇️ 下载 开源阅读",
				url="https://pixivsource.pages.dev/Download"),
		],
		[
			InlineKeyboardButton(
				"🚀 导入 Pixiv 书源",
				url="https://pixivsource.pages.dev/Import?src=https://cdn.jsdelivr.net/gh/DowneyRem/PixivSource@main/pixiv.json"),
			InlineKeyboardButton(
				"➕ 添加本文至书架",
				url=f"https://pixivsource.pages.dev/Import?src=legado://import/addToBookshelf?src={link}"),
		],
	])


def notice_confirm_keyboard(token: str) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[
		InlineKeyboardButton("✅ 发送", callback_data=f"ncy;{token}"),
		InlineKeyboardButton("❌ 取消", callback_data=f"ncn;{token}"),
	]])


def down_author_keyboard(author_url: str) -> InlineKeyboardMarkup:
	return InlineKeyboardMarkup([[
		InlineKeyboardButton("👤 全部下载", callback_data=f"dan;{author_url}"),
		InlineKeyboardButton("🗑️ 取消", callback_data="ignore"),
	]])
