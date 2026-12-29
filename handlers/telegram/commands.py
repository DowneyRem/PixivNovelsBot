"""命令菜单：普通用户一套，测试频道管理员每人一套私聊菜单。"""

from __future__ import annotations

import logging
from typing import Any, Iterable

from telegram import BotCommand, BotCommandScopeChat

from config import TEST_CHANNEL
from policy.admin import AdminDecision


logger = logging.getLogger(__name__)

USER_COMMANDS: tuple[BotCommand, ...] = (
	BotCommand("start", "开始使用"),
	BotCommand("help", "查看命令"),
	BotCommand("down", "下载 Pixiv 链接"),
	BotCommand("sponsor", "购买会员"),
	BotCommand("redeem", "激活或查询会员"),
)
ADMIN_COMMANDS: tuple[BotCommand, ...] = USER_COMMANDS + (
	BotCommand("codeadd", "生成激活码"),
	BotCommand("coderemove", "作废激活码"),
	BotCommand("notice", "群发公告"),
	BotCommand("grant", "手动增减会员"),
	BotCommand("sync", "同步运营数据"),
)

# True 表示这个进程已经给该用户写过管理员菜单。
_menu_synced: dict[str, bool] = {}


def clear_command_menu_cache(user_id: str | int | None = None) -> None:
	if user_id is None:
		_menu_synced.clear()
		return
	_menu_synced.pop(str(user_id), None)


def _parse_user_id(user_id: Any) -> int | None:
	if isinstance(user_id, bool) or user_id is None:
		return None
	raw = str(user_id).strip()
	if not raw.isdigit():
		return None
	uid = int(raw)
	return uid if uid > 0 else None


def _human_admin_ids(members: Iterable[Any], *, bot_id: Any = None) -> list[int]:
	self_id = _parse_user_id(bot_id)
	ids: list[int] = []
	seen: set[int] = set()
	for member in members:
		user = getattr(member, "user", None)
		if user is None or getattr(user, "is_bot", False):
			continue
		uid = _parse_user_id(getattr(user, "id", None))
		if uid is None or uid == self_id or uid in seen:
			continue
		seen.add(uid)
		ids.append(uid)
	return ids


async def set_admin_commands(bot: Any, user_id: str | int) -> bool:
	uid = _parse_user_id(user_id)
	if bot is None or uid is None:
		return False
	try:
		await bot.set_my_commands(
			list(ADMIN_COMMANDS),
			scope=BotCommandScopeChat(chat_id=uid),
		)
		_menu_synced[str(uid)] = True
		return True
	except Exception:
		logger.warning("设置管理员命令菜单失败 user=%s", uid, exc_info=True)
		return False


async def clear_admin_commands(bot: Any, user_id: str | int) -> bool:
	uid = _parse_user_id(user_id)
	if bot is None or uid is None:
		return False
	try:
		await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=uid))
		_menu_synced[str(uid)] = False
		return True
	except Exception:
		logger.warning("清除管理员命令菜单失败 user=%s", uid, exc_info=True)
		return False


async def sync_channel_admin_commands(bot: Any) -> tuple[int, int]:
	"""启动时按测试频道管理员列表写入专属菜单。"""
	if bot is None or not TEST_CHANNEL:
		logger.info("未配置测试频道，跳过管理员命令菜单")
		return 0, 0
	try:
		members = list(await bot.get_chat_administrators(TEST_CHANNEL))
	except Exception:
		logger.warning("查询测试频道管理员失败，跳过管理员命令菜单", exc_info=True)
		return 0, 0
	admin_ids = _human_admin_ids(members, bot_id=getattr(bot, "id", None))
	synced = 0
	for uid in admin_ids:
		if await set_admin_commands(bot, uid):
			synced += 1
	return synced, len(admin_ids)


async def setup_bot_commands(bot: Any) -> None:
	if bot is None:
		return
	try:
		await bot.set_my_commands(list(USER_COMMANDS))
	except Exception:
		logger.warning("设置公开命令菜单失败", exc_info=True)
	synced, total = await sync_channel_admin_commands(bot)
	logger.info("已设置公开命令菜单及 %d/%d 位管理员专属菜单", synced, total)


async def refresh_private_menu(bot: Any, user_id: str | int, decision: AdminDecision) -> None:
	"""私聊里按当前身份补菜单。新管理员不用等重启；被撤权的人下次 /help 会丢掉专属菜单。"""
	uid = _parse_user_id(user_id)
	if bot is None or uid is None:
		return
	key = str(uid)
	if decision.allowed:
		if _menu_synced.get(key) is True:
			return
		await set_admin_commands(bot, uid)
		return
	if decision.status is None or _menu_synced.get(key) is False:
		return
	await clear_admin_commands(bot, uid)
