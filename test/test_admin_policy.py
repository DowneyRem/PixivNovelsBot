"""管理员只看测试频道的 creator / administrator。"""

from __future__ import annotations

import asyncio

import handlers.telegram.membership as membership
from policy.admin import AdminPolicy, is_admin_status


def run(coro):
	return asyncio.run(coro)


def policy_for(status: str | None) -> AdminPolicy:
	async def resolve(user_id: str) -> str | None:
		return status

	return AdminPolicy(resolve)


def test_is_admin_status() -> None:
	assert is_admin_status("creator") is True
	assert is_admin_status("administrator") is True
	assert is_admin_status("member") is False
	assert is_admin_status("restricted") is False
	assert is_admin_status("left") is False
	assert is_admin_status("kicked") is False
	assert is_admin_status(None) is False


def test_channel_admin_allowed() -> None:
	decision = run(policy_for("administrator").check(42))

	assert decision.allowed is True
	assert decision.status == "administrator"


def test_plain_member_denied() -> None:
	decision = run(policy_for("member").check(42))

	assert decision.allowed is False
	assert decision.status == "member"


def test_no_resolver_denied() -> None:
	assert run(AdminPolicy().check(42)).allowed is False


def test_resolver_failure_denied() -> None:
	async def boom(user_id: str) -> str | None:
		raise RuntimeError("telegram down")

	assert run(AdminPolicy(boom).check(42)).allowed is False


class FakeMember:
	def __init__(self, status: str) -> None:
		self.status = status


class FakeBot:
	def __init__(self, status: str = "administrator") -> None:
		self.status = status
		self.calls = 0

	async def get_chat_member(self, chat_id, user_id):
		self.calls += 1
		assert chat_id == "-1009"
		assert user_id == 42
		return FakeMember(self.status)


def test_member_status_is_cached(monkeypatch) -> None:
	monkeypatch.setattr(membership, "TEST_CHANNEL", "-1009")
	membership.clear_membership_cache()
	bot = FakeBot()

	first = run(membership.get_test_member_status(bot, 42))
	second = run(membership.get_test_member_status(bot, "42"))

	assert first == second == "administrator"
	assert bot.calls == 1
	decision = run(membership.get_admin_policy(bot).check(42))
	assert decision.allowed is True
	assert bot.calls == 1


def test_missing_channel_is_not_admin(monkeypatch) -> None:
	monkeypatch.setattr(membership, "TEST_CHANNEL", "")
	membership.clear_membership_cache()

	assert run(membership.get_test_member_status(FakeBot(), 42)) is None
	assert run(membership.get_admin_policy(FakeBot()).check(42)).allowed is False
