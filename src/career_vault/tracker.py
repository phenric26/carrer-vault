"""Local application status tracker stored in applications/.tracker.yaml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

VALID_STATUSES = ("draft", "applied", "interview", "offer", "rejected")


@dataclass
class ApplicationRow:
    folder: str
    company: str
    role: str
    language: str
    has_pdf: bool
    status: str


def _tracker_path(repo_root: Path) -> Path:
    return repo_root / "applications" / ".tracker.yaml"


def load_tracker(repo_root: Path) -> dict[str, str]:
    path = _tracker_path(repo_root)
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def set_application_status(repo_root: Path, folder_or_path: str, status: str) -> Path:
    if status not in VALID_STATUSES:
        raise ValueError(
            f"Status inválido: '{status}'. Use um de: {', '.join(VALID_STATUSES)}"
        )
    folder = Path(folder_or_path).name
    app_dir = repo_root / "applications" / folder
    if not app_dir.exists():
        raise FileNotFoundError(f"Pasta de candidatura não encontrada: {app_dir}")

    tracker = load_tracker(repo_root)
    tracker[folder] = status
    path = _tracker_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(tracker, sort_keys=True, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def list_applications(repo_root: Path, *, include_example: bool = False) -> list[ApplicationRow]:
    apps_dir = repo_root / "applications"
    if not apps_dir.exists():
        return []

    tracker = load_tracker(repo_root)
    rows: list[ApplicationRow] = []
    for entry in sorted(apps_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if not include_example and entry.name == "example-job":
            continue

        company = "-"
        role = "-"
        language = "-"
        payload_path = entry / "payload.yaml"
        if payload_path.exists():
            data = yaml.safe_load(payload_path.read_text(encoding="utf-8")) or {}
            meta = data.get("meta", {}) if isinstance(data, dict) else {}
            company = str(meta.get("company") or "-")
            role = str(meta.get("target_role") or "-")
            language = str(meta.get("language") or "-")

        rows.append(
            ApplicationRow(
                folder=entry.name,
                company=company,
                role=role,
                language=language,
                has_pdf=(entry / "cv.pdf").exists(),
                status=tracker.get(entry.name, "draft"),
            )
        )
    return rows
