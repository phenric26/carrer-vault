"""Tests for platform form kit generator (Gupy, Workday, Greenhouse)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from career_vault.builder import find_repo_root
from career_vault.forms import write_form_kit

REPO_ROOT = find_repo_root()


def test_write_form_kit_gupy(tmp_path: Path) -> None:
    example_src = REPO_ROOT / "applications" / "example-job"
    app_dir = tmp_path / "example-job"
    app_dir.mkdir()
    shutil.copy2(example_src / "payload.yaml", app_dir / "payload.yaml")

    out_path, kit, steps = write_form_kit(app_dir, platform="gupy")
    assert out_path.exists()
    assert kit["platform"] == "gupy"
    assert kit["summary"]["within_limit"] is True
    assert kit["summary"]["limit"] == 5000
    assert kit["education"][0]["expected_graduation"] == "12/2027"
    assert kit["experiences"][0]["start_date"] == "03/2025"
    assert kit["experiences"][0]["is_current"] is True
    assert len(steps) >= 6

    parsed = json.loads(out_path.read_text(encoding="utf-8"))
    assert parsed["copy_steps"][0]["key"] == "summary"
