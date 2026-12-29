"""运行配置。密钥只来自环境变量或同目录 `.env`。"""

from __future__ import annotations

import os

from dotenv import load_dotenv


load_dotenv()


def _split_list(raw: str) -> list[str]:
	text = (raw or "").replace("||", "\n").replace(",", "\n")
	return [part.strip() for part in text.splitlines() if part.strip()]


BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
PIXIV_TOKENS = _split_list(os.environ.get("PIXIV_TOKENS", ""))

PIXIV_API = (os.environ.get("PIXIV_API") or "app").strip().lower() or "app"
PIXIV_COOKIE = (os.environ.get("PIXIV_COOKIE") or "").strip()
TEST_CHANNEL = os.environ.get("TEST_CHANNEL", "").strip()

# update 并发。越高越容易撞 Telegram 限流。作者整包另有自己的同时个数，避免和这个数叠乘打满 Pixiv。
CONCURRENT_UPDATES = 8


# 同一链接的来源响应缓存小时数。目前没有接上磁盘缓存，重复下载靠文件缓存。
FETCH_CACHE_TTL_HOURS = 24
# Telegram file_id 可直接复用的天数，过期后重新上传。
FILE_CACHE_TTL_DAYS = 3
# 本地 txt/zip 与 file_id 同寿。延迟删除作兜底；进程重启后靠清理工作目录。
LOCAL_FILE_KEEP_SECONDS = int(FILE_CACHE_TTL_DAYS * 24 * 3600)


# 只有作者整包计次，按 UTC+8 自然日。单篇和系列不扣。没有公开分享加次。
# 非会员当天上限 = min(基础, 非会员封顶)。
AUTHOR_DOWNLOAD_DAILY_LIMIT = 2
# 非会员封顶。基础次数调高时不会超过这个数。
AUTHOR_DOWNLOAD_MAX_DAILY_LIMIT = 5
# 会员在基础上额外增加的次数。
AUTHOR_DOWNLOAD_MEMBER_BONUS = 5
# 会员封顶。0 表示关闭会员档，按非会员规则算。
AUTHOR_DOWNLOAD_MEMBER_MAX_DAILY_LIMIT = 10
# 未命中文件缓存的作者整包同时进行个数。1 = 同时只打一个。
AUTHOR_PACK_CONCURRENCY = 1


# 兑换码可选月数。
ACTIVATION_CODE_PLANS = (1, 3, 6, 12)
# 兑换码分段数，形如 XXXX-XXXX-XXXX-XXXX-XXXX。
ACTIVATION_CODE_GROUPS = 5
# 每一段的字符数。
ACTIVATION_CODE_GROUP_LEN = 4
# 窗口内最多错误兑换次数，超过后进入冷却。
ACTIVATION_MAX_ATTEMPTS = 5
# 错误次数统计窗口（秒）。
ACTIVATION_ATTEMPT_WINDOW_SECONDS = 60
# 连续错误后的冷却（秒）。
ACTIVATION_COOLDOWN_SECONDS = 300
# /codeadd 单次最多生成的兑换码数量。
ACTIVATION_MAX_BATCH = 100

# /sponsor 里的爱发电链接。
SPONSOR_URL = "https://afdian.com/a/DowneyRem"
# /start 和帮助里的本仓库地址。
GITHUB_URL = "https://github.com/DowneyRem/PixivNovelsBot"


def author_daily_cap(*, member: bool) -> int:
	"""当天作者整包上限。会员走会员封顶，否则走非会员封顶。"""
	if member and AUTHOR_DOWNLOAD_MEMBER_MAX_DAILY_LIMIT > 0:
		return min(
			AUTHOR_DOWNLOAD_DAILY_LIMIT + AUTHOR_DOWNLOAD_MEMBER_BONUS,
			AUTHOR_DOWNLOAD_MEMBER_MAX_DAILY_LIMIT,
		)
	return min(AUTHOR_DOWNLOAD_DAILY_LIMIT, AUTHOR_DOWNLOAD_MAX_DAILY_LIMIT)


def config_errors() -> list[str]:
	errors: list[str] = []
	if not BOT_TOKEN:
		errors.append("BOT_TOKEN 未配置")
	if PIXIV_API not in {"app", "web", "auto"}:
		errors.append("PIXIV_API 只能是 app、web 或 auto")
	if PIXIV_API == "app" and not PIXIV_TOKENS:
		errors.append("PIXIV_TOKENS 未配置")
	if PIXIV_API == "auto" and not PIXIV_TOKENS and not PIXIV_COOKIE:
		errors.append("PIXIV_API=auto 时至少要配置 PIXIV_TOKENS 或 PIXIV_COOKIE")
	if not TEST_CHANNEL:
		errors.append("TEST_CHANNEL 未配置")
	return errors
