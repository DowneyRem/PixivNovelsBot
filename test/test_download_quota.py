"""DownloadQuotaStore：按 TG 用户的每日下载作者配额与封顶。

运行（在项目根目录）:
	.venv\\Scripts\\python.exe -m pytest test/test_download_quota.py -q
"""

from __future__ import annotations

import json

from datetime import date

import config

import storage.download_quotas as quota_module
from storage.download_quotas import DownloadQuotaStore


def _store(tmp_path, **kwargs) -> DownloadQuotaStore:
	kwargs.setdefault("daily_limit", 2)
	kwargs.setdefault("max_limit", 5)
	return DownloadQuotaStore(
		path=tmp_path / "download_quotas.json", **kwargs)


def test_default_quota(tmp_path) -> None:
	store = _store(tmp_path)
	status = store.status("42")
	assert status.used == 0
	assert status.limit == 2
	assert status.remaining == 2
	assert store.consume("42") is True
	status = store.status(42)
	assert status.used == 1
	assert status.remaining == 1


def test_consume_stops_at_daily_limit(tmp_path) -> None:
	store = _store(tmp_path)
	assert store.consume("42") is True
	assert store.consume("42") is True
	assert store.consume("42") is False
	assert store.remaining("42") == 0
	assert store.status("42").used == 2


def test_refund_restores_consumed_slot(tmp_path) -> None:
	store = _store(tmp_path)
	store.consume("42")
	store.consume("42")
	store.refund("42")
	status = store.status("42")
	assert status.used == 1
	assert status.remaining == 1
	assert store.consume("42") is True
	# 无记录时退款不写坏数据，也不会变成负数
	store.refund("999")
	assert store.status("999").used == 0


def test_daily_reset_and_old_dates_are_pruned(tmp_path) -> None:
	day = ["2026-12-15"]
	store = _store(tmp_path, today=lambda: day[0])
	store.consume("42")
	store.consume("42")
	assert store.status("42").used == 2
	assert store.status("42").limit == 2

	day[0] = "2026-12-16"
	status = store.status("42")
	assert status.date == "2026-12-16"
	assert status.used == 0
	assert status.limit == 2
	assert status.remaining == 2

	store.consume("42")
	raw = json.loads(store.path.read_text(encoding="utf-8"))
	# 写盘后只保留当天记录，旧的 bonus 字段不再写出
	assert raw["quotas"] == {"42": {"date": "2026-12-16", "used": 1}}


def test_users_are_independent(tmp_path) -> None:
	store = _store(tmp_path)
	store.consume("42")
	store.consume("42")
	assert store.consume("42") is False
	assert store.remaining("43") == 2
	assert store.consume("43") is True


def test_persist_across_instances(tmp_path) -> None:
	path = tmp_path / "download_quotas.json"
	store = DownloadQuotaStore(path=path, daily_limit=2, max_limit=5)
	store.consume("42")

	other = DownloadQuotaStore(path=path, daily_limit=2, max_limit=5)
	status = other.status("42")
	assert status.used == 1
	assert status.limit == 2
	assert status.remaining == 1


def test_invalid_records_are_dropped(tmp_path) -> None:
	path = tmp_path / "download_quotas.json"
	path.write_text(
		json.dumps({
			"updated_at": "2026-12-15T00:00:00+0000",
			"quotas": {
				"bad": {"date": "not-a-date", "used": 1, "bonus": 1},
				"42": {"date": "2026-12-15", "used": "2", "bonus": 1},
			},
		}),
		encoding="utf-8",
	)
	store = DownloadQuotaStore(
		path=path, daily_limit=2, max_limit=5,
		today=lambda: "2026-12-15")
	assert store.status("bad").used == 0
	status = store.status("42")
	assert status.used == 2
	assert status.limit == 2
	# 读入时丢掉历史 bonus，下次写盘不再带这个字段
	store.consume("7")
	raw = json.loads(path.read_text(encoding="utf-8"))
	assert "bonus" not in raw["quotas"]["42"]
	assert "bonus" not in raw["quotas"]["7"]


def test_defaults_come_from_config(tmp_path) -> None:
	store = DownloadQuotaStore(path=tmp_path / "download_quotas.json")
	assert store.daily_limit == config.AUTHOR_DOWNLOAD_DAILY_LIMIT
	assert store.max_limit == config.AUTHOR_DOWNLOAD_MAX_DAILY_LIMIT
	assert store.member_bonus == config.AUTHOR_DOWNLOAD_MEMBER_BONUS
	assert store.member_max_limit == config.AUTHOR_DOWNLOAD_MEMBER_MAX_DAILY_LIMIT
	assert not hasattr(config, "AUTHOR_DOWNLOAD_SHARE_BONUS")


def test_member_limits(tmp_path) -> None:
	store = DownloadQuotaStore(
		path=tmp_path / "download_quotas.json",
		daily_limit=1, max_limit=5,
		member_bonus=5, member_max_limit=10)

	assert store.limit_for() == 1
	assert store.limit_for(is_member=True) == 6
	status = store.status("42", is_member=True)
	assert status.limit == 6
	assert status.remaining == 6
	# 同一份当天记录按非会员看（会员到期后上限立即回落）
	assert store.status("42").limit == 1


def test_member_consume_uses_member_limit_and_falls_back(tmp_path) -> None:
	store = DownloadQuotaStore(
		path=tmp_path / "download_quotas.json",
		daily_limit=1, max_limit=5,
		member_bonus=5, member_max_limit=10)
	for _ in range(6):
		assert store.consume("42", is_member=True) is True
	assert store.consume("42", is_member=True) is False
	assert store.status("42", is_member=True).used == 6

	# 会员失效后按非会员规则：上限只有基础 1，已用 6 已超限
	assert store.consume("42", is_member=False) is False
	assert store.status("42").limit == 1
	assert store.status("42").remaining == 0
	assert store.remaining("42") == 0


def test_zero_member_cap_falls_back_to_non_member_limit(tmp_path) -> None:
	"""``member_max_limit=0`` 视为关闭会员档位，按非会员规则算。"""
	store = DownloadQuotaStore(
		path=tmp_path / "download_quotas.json",
		daily_limit=1, max_limit=5,
		member_bonus=5, member_max_limit=0)
	assert store.limit_for(is_member=True) == 1
	assert store.status("42", is_member=True).limit == 1


def test_default_day_is_utc_plus_8(monkeypatch, tmp_path) -> None:
	"""不注入 today 时按 UTC+8 自然日取日期。"""
	monkeypatch.setattr(quota_module, "utc8_today", lambda: date(2026, 12, 15))
	store = DownloadQuotaStore(path=tmp_path / "download_quotas.json")
	assert store.status("42").date == "2026-12-15"


def test_zero_limit_can_disable_download(tmp_path) -> None:
	store = _store(tmp_path, daily_limit=0, max_limit=0)
	assert store.consume("42") is False
	assert store.status("42").remaining == 0


def test_daily_limit_is_capped(tmp_path) -> None:
	store = _store(tmp_path, daily_limit=8, max_limit=5)
	assert store.limit_for() == 5
	assert store.status("42").remaining == 5
