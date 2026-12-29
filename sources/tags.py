"""标签只做去空白和去重。这个机器人不维护兽人词表。"""

from __future__ import annotations

from collections.abc import Iterable


def canonicalize_tags(tags: Iterable[str] | None) -> list[str]:
	seen: list[str] = []
	for tag in tags or []:
		text = str(tag).strip()
		if text and text not in seen:
			seen.append(text)
	return seen
