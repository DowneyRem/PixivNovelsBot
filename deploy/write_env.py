#!/usr/bin/env python3
"""从环境变量生成仓库根目录的 .env，供 GitHub Actions 在服务器上调用。

每个 KEY 只写一行。PIXIV_TOKENS 和 PIXIV_COOKIE 里的换行收成 ``a || b``。
值用双引号包裹。BOT_TOKEN、PIXIV_TOKENS、TEST_CHANNEL 为空时退出码为 1。
PIXIV_COOKIE 可空。PIXIV_API 空着时写成 app。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


KEYS = ("BOT_TOKEN", "PIXIV_TOKENS", "PIXIV_COOKIE", "PIXIV_API", "TEST_CHANNEL")
ALWAYS_REQUIRED = ("BOT_TOKEN", "TEST_CHANNEL")


def one_line(value: str, separator: str) -> str:
	parts: list[str] = []
	text = value.replace("\r\n", "\n").replace("\r", "\n")
	for line in text.split("\n"):
		for piece in line.split(separator):
			item = piece.strip()
			if item and item not in parts:
				parts.append(item)
	return f" {separator} ".join(parts) if separator == "||" else separator.join(parts)


def quote_env(value: str) -> str:
	return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main() -> int:
	values = {
		"BOT_TOKEN": (os.environ.get("BOT_TOKEN") or "").strip(),
		"PIXIV_TOKENS": one_line(os.environ.get("PIXIV_TOKENS") or "", "||"),
		"PIXIV_COOKIE": one_line(os.environ.get("PIXIV_COOKIE") or "", "||"),
		"PIXIV_API": ((os.environ.get("PIXIV_API") or "app").strip().lower() or "app"),
		"TEST_CHANNEL": " ".join((os.environ.get("TEST_CHANNEL") or "").split()),
	}
	path = Path.cwd() / ".env"
	lines = [f"{key}={quote_env(values[key])}" for key in KEYS]
	path.write_text("\n".join(lines) + "\n", encoding="utf-8")
	mode = values["PIXIV_API"]
	required = list(ALWAYS_REQUIRED)
	if mode == "app":
		required.append("PIXIV_TOKENS")
	elif mode == "auto" and not values["PIXIV_TOKENS"] and not values["PIXIV_COOKIE"]:
		required.extend(["PIXIV_TOKENS", "PIXIV_COOKIE"])
	elif mode not in {"app", "web", "auto"}:
		required.append("PIXIV_API")
		values["PIXIV_API"] = ""
	missing = [key for key in required if not values[key].strip()]
	if missing:
		print(".env 已写入，但以下必需项为空: " + ", ".join(missing), file=sys.stderr)
		return 1
	print(f"wrote {path} ({len(lines)} keys)", file=sys.stderr)
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
