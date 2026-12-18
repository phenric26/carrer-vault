"""Tests for BYOK `cv-vault apply` helpers (.env loading, provider resolution, JSON parsing)."""

from __future__ import annotations

from pathlib import Path

import pytest

from career_vault.apply import _extract_json, load_dotenv, resolve_provider


def test_resolve_provider_auto_and_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(RuntimeError):
        resolve_provider("auto")

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert resolve_provider("auto") == ("openai", "sk-test")

    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test")
    assert resolve_provider("auto") == ("gemini", "AIza-test")
    assert resolve_provider("openai") == ("openai", "sk-test")


def test_load_dotenv_reads_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / ".env").write_text('GEMINI_API_KEY="AIza-from-file"\n', encoding="utf-8")
    load_dotenv(tmp_path)
    assert resolve_provider("gemini") == ("gemini", "AIza-from-file")


def test_extract_json_handles_fenced_blocks() -> None:
    raw = '```json\n{"company_slug": "acme", "role_slug": "data"}\n```'
    assert _extract_json(raw) == {"company_slug": "acme", "role_slug": "data"}
