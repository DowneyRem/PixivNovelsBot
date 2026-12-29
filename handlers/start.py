from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from config import GITHUB_URL, SPONSOR_URL, author_daily_cap
from handlers.telegram.commands import refresh_private_menu
from handlers.telegram.membership import get_admin_policy


USER_COMMANDS = (
	"/start - 开始使用",
	"/help - 查看命令",
	"/down <链接> - 下载 Pixiv 或 Linpx 的小说、系列或作者",
	"/sponsor - 购买会员",
	"/redeem <激活码> - 激活或查询会员（私聊）",
)

ADMIN_COMMANDS = (
	"",
	"管理员：",
	"/sync - 把运营数据同步到私有仓库",
	"/notice <内容> - 向私聊用户群发公告",
	"/codeadd [月数] [数量] - 生成或查看激活码",
	"/coderemove <激活码> - 作废激活码",
	"/grant <用户ID> <月数> - 手动增减会员",
)


def help_text(*, is_admin: bool) -> str:
	lines = [
		"<参数> 为必需，[参数] 为可选。",
		"直接发送 Pixiv 或 Linpx 的小说、系列或作者链接也可以下载。",
		"",
		*USER_COMMANDS,
	]
	if is_admin:
		lines.extend(ADMIN_COMMANDS)
	return "\n".join(lines)


def sponsor_text() -> str:
	member_cap = author_daily_cap(member=True)
	guest_cap = author_daily_cap(member=False)
	return "\n".join([
		"🎁 当前会员权益：",
		f"作者打包下载：",
		f"👑 会员用户：每天 {member_cap} 次（已计入补偿）",
		f"👤 一般用户：每天 {guest_cap} 次（已计入补偿）",
		f"近期因 Bot 服务过于不稳定，现增加1次作为补偿",
		"",
		"💜 购买会员激活码（爱发电）：",
		SPONSOR_URL,
		"付款后在爱发电收到激活码 → 私聊 Bot 发送：/redeem <激活码>",
		"⚠️ 注意：@FurryReadingBot 与 @PixivNBot 会员不通用",
		"会员费用将优先用于续费下一年度的服务器",
		"",
		"💖 Github Sponsor：",
		GITHUB_URL,
	])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	message = update.effective_message
	if message is None:
		return
	await message.reply_text("\n".join([
		f"你好，我是 Pixiv 小说下载 Bot",
		f"向我发送 Pixiv 小说链接即可下载小说",
	]))


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	message = update.effective_message
	user = update.effective_user
	if message is None or user is None:
		return
	decision = await get_admin_policy(context.bot).check(user.id)
	chat = update.effective_chat
	kind = getattr(getattr(chat, "type", None), "value", getattr(chat, "type", None))
	if str(kind or "") == "private":
		await refresh_private_menu(context.bot, user.id, decision)
	await message.reply_text(help_text(is_admin=decision.allowed))


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	message = update.effective_message
	user = update.effective_user
	if message is None or user is None:
		return
	await message.reply_text(f"user_id: {user.id}\nlanguage: {user.language_code or ''}")


async def sponsor(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
	message = update.effective_message
	if message is None:
		return
	await message.reply_text(sponsor_text())
