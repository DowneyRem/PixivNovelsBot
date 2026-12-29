from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import author_daily_cap
from services.download_service import (
	DownloadQuotaExceededError,
	DownloadService,
	DownloadUnsupportedLinkError,
)
from sources.base import Novel, NovelSource
from storage.download_quotas import DownloadQuotaStore
from storage.file_cache import FileCacheStore
from storage.members import MemberStore


class FakeSource(NovelSource):
	name = "fake"
	parse_error = ValueError

	def __init__(self, novel: Novel) -> None:
		self.novel = novel

	def is_novel_link(self, link: str) -> bool:
		return True

	def is_series_link(self, link: str) -> bool:
		return False

	def is_author_link(self, link: str) -> bool:
		return False

	def can_handle(self, link: str) -> bool:
		return link.startswith("https://www.pixiv.net/")

	async def fetch_novel(self, link: str) -> Novel:
		return self.novel

	async def fetch_series(self, link: str):
		raise AssertionError("series")

	async def fetch_author(self, link: str):
		raise AssertionError("author")


def _novel() -> Novel:
	return Novel(
		novel_id="9",
		novel_url="https://www.pixiv.net/novel/show.php?id=9",
		novel_title="标题",
		series_id=None,
		series_url=None,
		series_title=None,
		author_id="7",
		author_url="https://www.pixiv.net/users/7",
		author_name="作者",
		caption="",
		content="正文",
		tags=[],
		like_count=0,
		read_count=0,
		comment_count=0,
		create_date="",
	)


def _service(tmp_path: Path, source: FakeSource | None) -> DownloadService:
	async def save(link: str, file_type: str) -> Path:
		path = tmp_path / "out.txt"
		path.write_text("ok", encoding="utf-8")
		return path

	async def fetch(link: str):
		assert source is not None
		return await source.fetch_novel(link)

	return DownloadService(
		cache=FileCacheStore(tmp_path / "cache.json"),
		quotas=DownloadQuotaStore(tmp_path / "quota.json"),
		members=MemberStore(tmp_path / "members.json"),
		fetch_fn=fetch,
		save_fn=save,
		resolve_link_fn=lambda link, kind: link,
		resolve_source_fn=lambda link: source if source and source.can_handle(link) else None,
	)


def test_unsupported_link(tmp_path: Path) -> None:
	service = _service(tmp_path, FakeSource(_novel()))
	try:
		asyncio.run(service.inspect_link("https://example.com/1"))
	except DownloadUnsupportedLinkError:
		return
	raise AssertionError("应该拒绝非 Pixiv 链接")


def test_inspect_novel(tmp_path: Path) -> None:
	service = _service(tmp_path, FakeSource(_novel()))
	offer = asyncio.run(service.inspect_link("https://www.pixiv.net/novel/show.php?id=9"))
	assert offer.kind == "novel"
	assert offer.author_name == "作者"
	assert offer.has_series is False


def _fill_author_quota(service: DownloadService, user_id: int, *, member: bool) -> int:
	cap = author_daily_cap(member=member)
	for _ in range(cap):
		service.reserve_author_quota(user_id)
	return cap


def test_guest_author_quota_stops_at_cap(tmp_path: Path) -> None:
	service = _service(tmp_path, FakeSource(_novel()))
	cap = _fill_author_quota(service, 42, member=False)
	try:
		service.reserve_author_quota(42)
	except DownloadQuotaExceededError as exc:
		assert exc.is_member is False
		assert exc.limit == cap
		assert exc.used == cap
		return
	raise AssertionError(f"非会员第 {cap + 1} 次作者下载应该被拒绝")


def test_member_author_quota_stops_at_higher_cap(tmp_path: Path) -> None:
	service = _service(tmp_path, FakeSource(_novel()))
	expires = datetime.now(timezone.utc) + timedelta(days=30)
	service.members.set_expires_at(42, expires, months=1, action="grant")
	assert author_daily_cap(member=True) > author_daily_cap(member=False)
	cap = _fill_author_quota(service, 42, member=True)
	try:
		service.reserve_author_quota(42)
	except DownloadQuotaExceededError as exc:
		assert exc.is_member is True
		assert exc.limit == cap
		assert exc.used == cap
		return
	raise AssertionError(f"会员第 {cap + 1} 次作者下载应该被拒绝")
