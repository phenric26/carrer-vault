"""Tests for local ATS keyword matcher and application status tracker."""

from __future__ import annotations

from pathlib import Path

from career_vault.ats import analyze_ats
from career_vault.tracker import list_applications, set_application_status


def test_ats_classifies_covered_missed_and_gaps(tmp_path: Path) -> None:
    (tmp_path / "skills.yaml").write_text(
        "groups:\n  - category: {pt: Tech, en: Tech}\n    items:\n"
        "      - {name: Python, level: project}\n"
        "      - {name: Docker, level: project}\n",
        encoding="utf-8",
    )
    app_dir = tmp_path / "applications" / "2026-12-acme-data"
    app_dir.mkdir(parents=True)
    (app_dir / "job.md").write_text(
        "Requisitos: Python, Docker e Power BI.\n", encoding="utf-8"
    )
    (app_dir / "payload.yaml").write_text(
        "profile:\n  summary: Experiência prática em Python.\n", encoding="utf-8"
    )

    report = analyze_ats(app_dir, tmp_path)
    assert "Python" in report.covered
    assert "Docker" in report.missed_in_vault
    assert "Power BI" in report.real_gaps
    assert report.total_detected == 3


def test_tracker_lists_and_updates_status(tmp_path: Path) -> None:
    app_dir = tmp_path / "applications" / "2026-12-acme-data"
    app_dir.mkdir(parents=True)
    (app_dir / "payload.yaml").write_text(
        "meta:\n  language: pt\n  company: Acme\n  target_role: Data Intern\n",
        encoding="utf-8",
    )
    (app_dir / "cv.pdf").write_bytes(b"%PDF-1.4")

    rows = list_applications(tmp_path)
    assert len(rows) == 1
    assert rows[0].status == "draft"
    assert rows[0].has_pdf is True

    set_application_status(tmp_path, "2026-12-acme-data", "applied")
    rows_after = list_applications(tmp_path)
    assert rows_after[0].status == "applied"
