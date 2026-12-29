from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from telegram import LinkPreviewOptions, Update
from telegram.ext import (
	Application,
	CallbackQueryHandler,
	CommandHandler,
	Defaults,
	MessageHandler,
	TypeHandler,
	filters,
)

import config
from handlers import (
	button_callback,
	download,
	gencode,
	grant_cmd,
	help_cmd,
	ping,
	notice,
	redeem,
	revokecode,
	sponsor,
	start,
	sync,
	track_user,
)
from handlers.telegram.commands import setup_bot_commands
from handlers.telegram.error_report import error_handler as upload_error_log
from handlers.telegram.request import RetryingHTTPXRequest
from services.packaging import clear_work_root


LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_FILE = "logs/bot.log"
ALLOWED_UPDATES = ("message", "callback_query")
logger = logging.getLogger(__name__)

def setup_logging() -> None:
	handlers: list[logging.Handler] = [logging.StreamHandler()]
	try:
		path = Path(LOG_FILE)
		path.parent.mkdir(parents=True, exist_ok=True)
		handlers.append(RotatingFileHandler(
			path, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8",
		))
	except OSError:
		print(f"日志文件 {LOG_FILE} 打不开，只写 stderr", flush=True)
	logging.basicConfig(format=LOG_FORMAT, level=logging.INFO, handlers=handlers, force=True)
	logging.getLogger("httpx").setLevel(logging.WARNING)


async def setup_commands(application: Application) -> None:
	await setup_bot_commands(application.bot)


async def error_handler(update: object, context) -> None:
	"""记日志、按限流把 bot.log 发到测试频道，再给用户一句短回复。"""
	await upload_error_log(update, context)
	message = getattr(update, "effective_message", None)
	if message is None:
		return
	try:
		await message.reply_text("处理失败，请稍后重试。")
	except Exception:
		logger.warning("发送错误提示失败", exc_info=True)


def build_app() -> Application:
	defaults = Defaults(link_preview_options=LinkPreviewOptions(is_disabled=True))
	app = (
		Application.builder()
		.token(config.BOT_TOKEN)
		.request(RetryingHTTPXRequest())
		.defaults(defaults)
		.concurrent_updates(config.CONCURRENT_UPDATES)
		.post_init(setup_commands)
		.build()
	)
	app.add_handler(CommandHandler("start", start))
	app.add_handler(CommandHandler("help", help_cmd))
	app.add_handler(CommandHandler("ping", ping))
	app.add_handler(CommandHandler("sponsor", sponsor))
	app.add_handler(CommandHandler("down", download))
	app.add_handler(CommandHandler("redeem", redeem))
	app.add_handler(CommandHandler("codeadd", gencode))
	app.add_handler(CommandHandler("coderemove", revokecode))
	app.add_handler(CommandHandler("grant", grant_cmd))
	app.add_handler(CommandHandler("notice", notice))
	app.add_handler(CommandHandler("sync", sync))
	app.add_handler(TypeHandler(Update, track_user), group=-1)
	app.add_handler(MessageHandler(
		filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE,
		download,
	))
	app.add_handler(CallbackQueryHandler(button_callback))
	app.add_error_handler(error_handler)
	return app


def main() -> None:
	setup_logging()
	errors = config.config_errors()
	if errors:
		raise SystemExit("配置有误，请检查 .env：\n- " + "\n- ".join(errors))
	clear_work_root()
	app = build_app()
	logger.info("Bot 启动中")
	app.run_polling(drop_pending_updates=False, allowed_updates=ALLOWED_UPDATES)


if __name__ == "__main__":
	main()
