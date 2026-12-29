"""下载：检查链接、作者整包配额、缓存、抓取、落盘。不碰 Telegram。"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable, Literal

from config import AUTHOR_PACK_CONCURRENCY, LOCAL_FILE_KEEP_SECONDS, author_daily_cap
from services import packaging
from sources import fetch as sources_fetch
from sources import resolve_link as sources_resolve_link
from sources import resolve_source as sources_resolve_source
from sources.base import Author, Novel, NovelSource, Series
from storage.download_quotas import DownloadQuotaStore, get_download_quotas
from storage.file_cache import FileCacheStore, get_file_cache
from storage.members import MemberStore, get_members
from utils.json import JsonDict
from utils.links import get_id, get_url


logger = logging.getLogger(__name__)

DownloadKind = Literal["novel", "series", "author"]
UploadCallback = Callable[["DownloadArtifact"], Awaitable[str]]


class DownloadError(Exception):
	"""下载相关错误。handler 按类型写提示。"""


class DownloadInvalidLinkError(DownloadError):
	"""消息里没有可用链接，或链接里没有作品 ID。"""


class DownloadUnsupportedLinkError(DownloadError):
	"""链接不属于已注册来源。"""


class DownloadUnsupportedActionError(DownloadError):
	"""callback 动作不在下载白名单里。"""


class DownloadQuotaExceededError(DownloadError):
	"""当日作者整包次数已用完。"""

	def __init__(self, *, used: int, limit: int, is_member: bool) -> None:
		self.used = used
		self.limit = limit
		self.is_member = is_member
		member_cap = author_daily_cap(member=True)
		guest_cap = author_daily_cap(member=False)
		if is_member:
			tail = f"会员每天 {member_cap} 次"
		else:
			tail = f"非会员每天 {guest_cap} 次，会员每天 {member_cap} 次"
		super().__init__(f"今日下载作者次数已用完（{used}/{limit}）。{tail}，请明天再试。")


@dataclass(frozen=True)
class DownloadOffer:
	kind: DownloadKind
	link: str
	description: str
	author_id: str
	author_name: str
	author_url: str
	has_series: bool = False


@dataclass(frozen=True)
class FormatChoice:
	link: str


@dataclass
class DownloadArtifact:
	kind: str
	item_id: str
	file_type: str
	target_link: str
	caption: str
	cache_key: str
	path: Path | None = None
	file_id: str | None = None
	filename: str | None = None
	cleanup: bool = False
	from_cache: bool = False
	author_id: str = ""
	author_name: str = ""
	tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class DownloadOutcome:
	artifact: DownloadArtifact | None = None
	format_choice_link: str | None = None


class AuthorPackLimiter:
	def __init__(self) -> None:
		self.running = 0

	def try_acquire(self) -> bool:
		limit = AUTHOR_PACK_CONCURRENCY if AUTHOR_PACK_CONCURRENCY >= 1 else 1
		if self.running >= limit:
			return False
		self.running += 1
		return True

	def release(self) -> None:
		if self.running > 0:
			self.running -= 1

	def reset(self) -> None:
		self.running = 0


_author_pack_limiter = AuthorPackLimiter()
_locks: dict[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = {}
_held: ContextVar[frozenset[str]] = ContextVar("download_held_links", default=frozenset())


def get_author_pack_limiter() -> AuthorPackLimiter:
	return _author_pack_limiter


def _lock_for(link: str) -> asyncio.Lock:
	loop = asyncio.get_running_loop()
	return _locks.setdefault(loop, {}).setdefault(link, asyncio.Lock())


@asynccontextmanager
async def _exclusive(link: str) -> AsyncIterator[None]:
	held = _held.get()
	if link in held:
		yield
		return
	async with _lock_for(link):
		token = _held.set(held | {link})
		try:
			yield
		finally:
			_held.reset(token)


class DownloadService:
	_ACTIONS: dict[str, tuple[DownloadKind, str]] = {
		"dn": ("novel", "txt"),
		"ds": ("series", "auto"),
		"dst": ("series", "txt"),
		"dsz": ("series", "zip"),
		"dan": ("author", "zip"),
	}
	AUTO_CANDIDATES = ("txt", "zip")

	def __init__(
		self,
		cache: FileCacheStore | None = None,
		*,
		fetch_fn: Callable[[str], Awaitable[Novel | Series | Author]] | None = None,
		save_fn: Callable[[str, str], Awaitable[Path]] | None = None,
		discard_fn: Callable[[Path], Awaitable[None]] | None = None,
		resolve_link_fn: Callable[[str, str], Awaitable[str]] | None = None,
		resolve_source_fn: Callable[[str], NovelSource | None] | None = None,
		quotas: DownloadQuotaStore | None = None,
		members: MemberStore | None = None,
	) -> None:
		self._cache = cache
		self._fetch = fetch_fn or sources_fetch
		self._save = save_fn or packaging.build
		self._discard = discard_fn or packaging.discard
		self._resolve_link = resolve_link_fn or sources_resolve_link
		self._resolve_source = resolve_source_fn or sources_resolve_source
		self._quotas = quotas
		self._members = members

	@classmethod
	def supports_action(cls, action: str) -> bool:
		return action in cls._ACTIONS

	@property
	def cache(self) -> FileCacheStore:
		if self._cache is None:
			self._cache = get_file_cache()
		return self._cache

	@property
	def quotas(self) -> DownloadQuotaStore:
		if self._quotas is None:
			self._quotas = get_download_quotas()
		return self._quotas

	@property
	def members(self) -> MemberStore:
		if self._members is None:
			self._members = get_members()
		return self._members

	def _is_member(self, user_id: str | int) -> bool:
		try:
			return self.members.is_active(user_id)
		except Exception:
			logger.warning("读取会员状态失败，按非会员计算 user=%s", user_id, exc_info=True)
			return False

	async def inspect_text(self, text: str) -> DownloadOffer:
		link = get_url(text)
		if not isinstance(link, str) or not link:
			raise DownloadInvalidLinkError("请发送一个有效的小说、系列或作者链接。")
		return await self.inspect_link(link)

	async def inspect_link(self, link: str) -> DownloadOffer:
		source = self._resolve_source(link)
		if source is None:
			raise DownloadUnsupportedLinkError(f"暂不支持该链接：{link}")
		if source.is_novel_link(link):
			kind: DownloadKind = "novel"
		elif source.is_series_link(link):
			kind = "series"
		elif source.is_author_link(link):
			kind = "author"
		else:
			raise DownloadUnsupportedLinkError(f"暂不支持该链接：{link}")
		item = await self._fetch(link)
		return DownloadOffer(
			kind=kind,
			link=link,
			description=str(item),
			author_id=str(getattr(item, "author_id", "") or ""),
			author_name=str(getattr(item, "author_name", "") or ""),
			author_url=str(getattr(item, "author_url", "") or ""),
			has_series=bool(getattr(item, "series_id", "")),
		)

	async def prepare(self, action: str, link: str) -> FormatChoice | DownloadArtifact:
		if action not in self._ACTIONS:
			raise DownloadUnsupportedActionError(f"暂不支持该下载操作：{action}")
		if not link:
			raise DownloadInvalidLinkError("下载链接为空。")
		async with _exclusive(link):
			return await self._prepare(action, link)

	async def _prepare(self, action: str, link: str) -> FormatChoice | DownloadArtifact:
		kind, requested_type = self._ACTIONS[action]
		target_link = await self._resolve_link(link, kind)
		item_id = get_id(target_link)
		if not item_id:
			raise DownloadInvalidLinkError("无法从链接中解析作品 ID。")

		file_type = requested_type
		cache_key = FileCacheStore.make_key(kind, item_id, file_type)
		cached: JsonDict | None = None
		if file_type == "auto" and kind == "series":
			hits = self._find_cached(kind, item_id)
			if len(hits) > 1:
				return FormatChoice(target_link)
			if hits:
				file_type, cache_key, cached = hits[0]
		else:
			cached = self.cache.get_valid(cache_key)

		if cached:
			local = str(cached.local_path or "")
			local_path = Path(local) if local and Path(local).is_file() else None
			return self._artifact_from_cache(
				kind, item_id, file_type, target_link, cache_key, cached, local_path,
			)

		item = await self._fetch(target_link)
		caption = str(item)
		path = Path(await self._save(target_link, file_type))
		if file_type == "auto":
			file_type = path.suffix.lstrip(".").lower() or "txt"
			cache_key = FileCacheStore.make_key(kind, item_id, file_type)
			cached = self.cache.get_valid(cache_key)
		if cached:
			await self._discard(path)
			return self._artifact_from_cache(
				kind, item_id, file_type, target_link, cache_key, cached, None,
				filename=cached.file_name or path.name,
			)
		return DownloadArtifact(
			kind=kind,
			item_id=item_id,
			file_type=file_type,
			target_link=target_link,
			caption=caption,
			cache_key=cache_key,
			path=path,
			filename=path.name,
			cleanup=True,
			author_id=str(getattr(item, "author_id", "") or ""),
			author_name=str(getattr(item, "author_name", "") or ""),
			tags=tuple(getattr(item, "tags", None) or ()),
		)

	def has_cached_author_pack(self, link: str) -> bool:
		item_id = get_id(link)
		if not item_id:
			return False
		return self.cache.get_valid(FileCacheStore.make_key("author", item_id, "zip")) is not None

	def reserve_author_quota(self, user_id: str | int) -> None:
		is_member = self._is_member(user_id)
		if not self.quotas.consume(user_id, is_member=is_member):
			snapshot = self.quotas.status(user_id, is_member=is_member)
			raise DownloadQuotaExceededError(
				used=int(snapshot.used or 0),
				limit=int(snapshot.limit or 0),
				is_member=is_member,
			)

	def refund_author_quota(self, user_id: str | int | None) -> None:
		try:
			self.quotas.refund(user_id or "")
		except Exception:
			logger.exception("归还下载作者配额失败 user=%s", user_id)

	async def deliver(
		self,
		action: str,
		link: str,
		*,
		upload: UploadCallback,
		user_id: str | int | None = None,
		quota_reserved: bool = False,
	) -> DownloadOutcome:
		async with _exclusive(link):
			return await self._deliver(
				action, link, upload=upload, user_id=user_id, quota_reserved=quota_reserved,
			)

	async def _deliver(
		self,
		action: str,
		link: str,
		*,
		upload: UploadCallback,
		user_id: str | int | None,
		quota_reserved: bool,
	) -> DownloadOutcome:
		kind = self._ACTIONS.get(action, (None, ""))[0]
		owns_quota = False
		try:
			if kind == "author" and user_id is not None:
				if not quota_reserved:
					self.reserve_author_quota(user_id)
				owns_quota = True
			prepared = await self.prepare(action, link)
			if isinstance(prepared, FormatChoice):
				if owns_quota:
					self.refund_author_quota(user_id)
					owns_quota = False
				return DownloadOutcome(format_choice_link=prepared.link)
			artifact = prepared
			local_path = str(artifact.path) if artifact.path is not None else ""
			try:
				file_id = await upload(artifact)
				if not artifact.from_cache and (file_id or local_path):
					self.cache.set(
						artifact.cache_key,
						file_id or "",
						file_name=artifact.filename or "",
						caption=artifact.caption,
						link=artifact.target_link,
						author_id=artifact.author_id,
						author_name=artifact.author_name,
						tags=artifact.tags,
						local_path=local_path,
					)
				elif artifact.from_cache and file_id and not artifact.file_id:
					self.cache.update_file_id(artifact.cache_key, file_id)
			finally:
				if artifact.cleanup and artifact.path is not None:
					self._schedule_discard(artifact.path, artifact.cache_key, LOCAL_FILE_KEEP_SECONDS)
			return DownloadOutcome(artifact=artifact)
		except BaseException:
			if owns_quota:
				self.refund_author_quota(user_id)
			raise

	def _schedule_discard(self, path: Path, cache_key: str, delay_seconds: float) -> None:
		async def _run() -> None:
			try:
				if delay_seconds > 0:
					await asyncio.sleep(delay_seconds)
				await self._discard(path)
			except Exception:
				logger.exception("延迟删除本地文件失败 %s", path)
			finally:
				try:
					self.cache.clear_local_path(cache_key)
				except Exception:
					logger.exception("清理缓存 local_path 失败 %s", cache_key)

		try:
			loop = asyncio.get_running_loop()
		except RuntimeError:
			return
		loop.create_task(_run())

	def _find_cached(self, kind: str, item_id: str) -> list[tuple[str, str, JsonDict]]:
		hits: list[tuple[str, str, JsonDict]] = []
		for candidate in self.AUTO_CANDIDATES:
			cache_key = FileCacheStore.make_key(kind, item_id, candidate)
			cached = self.cache.get_valid(cache_key)
			if cached:
				hits.append((candidate, cache_key, cached))
		return hits

	@staticmethod
	def _artifact_from_cache(
		kind: str,
		item_id: str,
		file_type: str,
		target_link: str,
		cache_key: str,
		cached: JsonDict,
		local_path: Path | None,
		filename: str | None = None,
	) -> DownloadArtifact:
		return DownloadArtifact(
			kind=kind,
			item_id=item_id,
			file_type=file_type,
			target_link=target_link,
			caption=cached.caption or "",
			cache_key=cache_key,
			file_id=cached.file_id or None,
			path=local_path,
			filename=filename or cached.file_name or None,
			cleanup=False,
			from_cache=True,
			author_id=str(cached.author_id or ""),
			author_name=str(cached.author_name or ""),
			tags=tuple(cached.tags or ()),
		)
