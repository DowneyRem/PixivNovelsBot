"""测试频道成员状态：管理员判定的 Telegram 适配器。

管理员身份只来自 `TEST_CHANNEL` 的 `creator` / `administrator`。
查询结果按 `CACHE_TTL` 缓存。查询失败不缓存。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from config import TEST_CHANNEL
from policy.admin import AdminPolicy


logger = logging.getLogger(__name__)

CACHE_TTL = 60.0
_cache: dict[str, tuple[float, str | None]] = {}


async def get_test_member_status(bot: Any, user_id: str | int) -> str | None:
	"""返回用户在测试频道的成员状态；未配置频道或查询失败返回 None。"""
	if bot is None or not TEST_CHANNEL:
		return None

	key = str(user_id)
	if not key.isdigit():
		return None

	now = time.monotonic()
	cached = _cache.get(key)
	if cached is not None and cached[0] > now:
		return cached[1]

	try:
		member = await bot.get_chat_member(TEST_CHANNEL, int(key))
	except Exception:
		logger.warning(
			"查询测试频道成员失败 chat=%s user=%s",
			TEST_CHANNEL, key, exc_info=True)
		return None

	status = str(getattr(member, "status", "") or "") or None
	_cache[key] = (now + CACHE_TTL, status)
	return status


def get_admin_policy(bot: Any) -> AdminPolicy:
	"""构造以测试频道成员状态为准的 `AdminPolicy`。"""
	return AdminPolicy(lambda user_id: get_test_member_status(bot, user_id))


def clear_membership_cache(user_id: str | int | None = None) -> None:
	"""清空成员状态缓存；传 `user_id` 只清该用户。"""
	if user_id is None:
		_cache.clear()
		return
	_cache.pop(str(user_id), None)
