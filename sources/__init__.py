from __future__ import annotations

from sources.base import Author, Novel, NovelSource, Series
from sources.pixiv import PixivSource


_SOURCES: list[NovelSource] = [
	PixivSource(),
]


def resolve_source(link: str) -> NovelSource | None:
	for source in _SOURCES:
		if source.can_handle(link):
			return source
	return None


def _require_source(link: str) -> NovelSource:
	source = resolve_source(link)
	if source is None:
		raise ValueError(f"暂不支持该链接：{link}")
	return source


async def fetch(link: str) -> Novel | Series | Author:
	source = _require_source(link)
	if source.is_novel_link(link):
		return await source.fetch_novel(link)
	if source.is_series_link(link):
		return await source.fetch_series(link)
	return await source.fetch_author(link)


async def resolve_link(link: str, kind: str) -> str:
	"""单篇要系列时换成系列链接，系列要单篇时换成首章。"""
	source = _require_source(link)
	if kind == "series" and source.is_novel_link(link):
		novel = await source.fetch_novel(link)
		return novel.series_url or link
	if kind == "novel" and source.is_series_link(link):
		series = await source.fetch_series(link)
		return series.novel_url or link
	return link
