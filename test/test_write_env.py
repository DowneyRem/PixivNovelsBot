import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def test_write_env_quotes_tokens_on_one_line(tmp_path, monkeypatch) -> None:
	monkeypatch.chdir(tmp_path)
	env = os.environ.copy()
	env.update({
		"BOT_TOKEN": "123:abc",
		"PIXIV_TOKENS": "token-a\ntoken-b",
		"TEST_CHANNEL": "-100123",
	})
	result = subprocess.run(
		[sys.executable, str(ROOT / "deploy" / "write_env.py")],
		cwd=tmp_path,
		env=env,
		capture_output=True,
		text=True,
		check=False,
	)
	assert result.returncode == 0, result.stderr
	text = (tmp_path / ".env").read_text(encoding="utf-8")
	assert 'BOT_TOKEN="123:abc"' in text
	assert 'PIXIV_TOKENS="token-a || token-b"' in text
	assert "ADMIN_IDS" not in text
	assert 'TEST_CHANNEL="-100123"' in text
	assert "\n" not in text.split("PIXIV_TOKENS=")[1].split("\n", 1)[0]


def test_write_env_fails_when_required_missing(tmp_path) -> None:
	env = os.environ.copy()
	env.update({
		"BOT_TOKEN": "123:abc",
		"PIXIV_TOKENS": "",
		"PIXIV_API": "app",
		"TEST_CHANNEL": "",
	})
	result = subprocess.run(
		[sys.executable, str(ROOT / "deploy" / "write_env.py")],
		cwd=tmp_path,
		env=env,
		capture_output=True,
		text=True,
		check=False,
	)
	assert result.returncode == 1
	assert "PIXIV_TOKENS" in result.stderr
	assert "TEST_CHANNEL" in result.stderr
