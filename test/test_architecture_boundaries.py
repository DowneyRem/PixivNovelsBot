"""分层边界：下层不能 import 上层，services 不能 import telegram。"""

from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def _imported_roots(path: Path) -> set[str]:
	tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
	names: set[str] = set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Import):
			for alias in node.names:
				parts = alias.name.split(".")
				names.add(parts[0])
				if len(parts) > 1:
					names.add(f"{parts[0]}.{parts[1]}")
		elif isinstance(node, ast.ImportFrom) and node.module:
			parts = node.module.split(".")
			names.add(parts[0])
			if len(parts) > 1:
				names.add(f"{parts[0]}.{parts[1]}")
	return names


def _iter_py(directory: str) -> list[Path]:
	root = ROOT / directory
	if not root.exists():
		return []
	return sorted(root.rglob("*.py"))


def _assert_forbidden(files: list[Path], forbidden: set[str], reason: str) -> None:
	offenders: list[str] = []
	for path in files:
		hits = sorted(_imported_roots(path) & forbidden)
		if hits:
			offenders.append(f"{path.relative_to(ROOT)}: {hits}")
	assert offenders == [], f"{reason}：\n" + "\n".join(offenders)


def test_infra_has_no_upper_layer_dependencies() -> None:
	_assert_forbidden(
		_iter_py("infra"),
		{"storage", "sources", "policy", "services", "handlers", "telegram"},
		"infra 不能依赖上层",
	)


def test_services_do_not_import_telegram_or_handlers() -> None:
	_assert_forbidden(
		_iter_py("services"),
		{"telegram", "handlers"},
		"services 不能依赖 telegram / handlers",
	)


def test_domain_policy_storage_do_not_depend_on_upper_layers() -> None:
	for layer in ("policy", "sources", "storage"):
		_assert_forbidden(
			_iter_py(layer),
			{"services", "handlers", "telegram"},
			f"{layer} 不能依赖 services / handlers / telegram",
		)


def test_download_handlers_do_not_touch_storage() -> None:
	for rel in ("handlers/download.py", "handlers/callbacks/download.py", "handlers/callbacks/router.py"):
		hits = sorted(_imported_roots(ROOT / rel) & {"storage"})
		assert hits == [], f"{rel} 应通过 services 编排，不应直接导入 {hits}"
