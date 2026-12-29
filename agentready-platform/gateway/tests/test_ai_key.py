"""`make ai-key` changes only the AI lines of .env and never prints the key."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ai_key.py"
KEY = "sk-test-" + "a1B2" * 8


def run(tmp_path, answers):
    env = tmp_path / ".env"
    if not env.exists():
        env.write_text("# mine\nPOSTGRES_PASSWORD=secret=1\nLLM_PROVIDER=baseline\nOPENAI_API_KEY=\n")
    result = subprocess.run([sys.executable, str(SCRIPT)], input=answers, text=True, capture_output=True, check=False,
                            env={**os.environ, "AR_ENV_FILE": str(env)})
    lines = dict(line.split("=", 1) for line in env.read_text().splitlines() if "=" in line)
    return result, lines, env


def test_a_provider_and_its_key_are_saved(tmp_path):
    result, lines, env = run(tmp_path, f"1\n{KEY}\n")
    assert result.returncode == 0 and KEY not in result.stdout + result.stderr
    assert (lines["LLM_PROVIDER"], lines["LLM_EFFORT"], lines["OPENAI_API_KEY"]) == ("openai", "low", KEY)
    assert lines["POSTGRES_PASSWORD"] == "secret=1" and env.read_text().startswith("# mine\n")
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    _, lines, _ = run(tmp_path, "6\n")
    assert lines["LLM_PROVIDER"] == "baseline" and lines["OPENAI_API_KEY"] == KEY


def test_providers_with_the_same_api_get_their_own_address(tmp_path):
    _, lines, _ = run(tmp_path, "3\nAIzaSyExample0123\n")
    assert (lines["LLM_PROVIDER"], lines["LLM_MODEL"]) == ("openai", "gemini-3.8-flash")
    assert lines["OPENAI_BASE_URL"].startswith("https://generativelanguage.googleapis.com/")
    _, lines, _ = run(tmp_path, "5\nhttps://llm.example.com/v1/\nmy-model\nkey-0123456789\n")
    assert (lines["OPENAI_BASE_URL"], lines["LLM_MODEL"]) == ("https://llm.example.com/v1", "my-model")
    _, lines, _ = run(tmp_path, f"1\n{KEY}\n")
    assert lines["OPENAI_BASE_URL"] == "" and lines["OPENAI_API_KEY"] == KEY  # not the address of the last one


@pytest.mark.parametrize("answers", ["", "7\n", "5\nhttp://llm.example.com\nm\n", "2\n", "2\nshort\n", "2\nkey with spaces inside it 123\n"])
def test_an_unfinished_answer_changes_nothing(tmp_path, answers):
    (tmp_path / ".env").write_text("LLM_PROVIDER=baseline\n")
    result, lines, _ = run(tmp_path, answers)
    assert result.returncode == 1 and lines == {"LLM_PROVIDER": "baseline"}
