"""Generate platform-ready form kits (Gupy, Workday, Greenhouse) from payload.yaml."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import yaml

from career_vault.builder import Payload, normalize_url

Platform = Literal["gupy", "workday", "greenhouse", "generic"]

PLATFORM_SUMMARY_LIMITS: dict[str, int] = {
    "gupy": 5000,
    "workday": 4000,
    "greenhouse": 3000,
    "generic": 5000,
}

MONTH_MAP = {
    "jan": "01",
    "fev": "02",
    "feb": "02",
    "mar": "03",
    "abr": "04",
    "apr": "04",
    "mai": "05",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "ago": "08",
    "aug": "08",
    "set": "09",
    "sep": "09",
    "out": "10",
    "oct": "10",
    "nov": "11",
    "dez": "12",
    "dec": "12",
}


@dataclass
class CopyStep:
    key: str
    label: str
    value: str
    hint: str = ""


def _parse_month_year(raw: str) -> str:
    cleaned = raw.strip()
    m = re.match(r"^([A-Za-z]{3})[/\s-]+(\d{4})$", cleaned)
    if m:
        month = MONTH_MAP.get(m.group(1).lower())
        if month:
            return f"{month}/{m.group(2)}"
    return cleaned


def _split_period(period: str) -> tuple[str, str, bool]:
    parts = [p.strip() for p in re.split(r"\s*[-–]\s*", period, maxsplit=1)]
    if len(parts) == 1:
        return _parse_month_year(parts[0]), "", False
    start = _parse_month_year(parts[0])
    end_raw = parts[1]
    is_current = end_raw.lower() in {"atual", "present", "current"}
    end = "" if is_current else _parse_month_year(end_raw)
    return start, end, is_current


def _format_bullets(bullets: list) -> str:
    lines: list[str] = []
    for b in bullets:
        if b.label:
            lines.append(f"- {b.label}: {b.text}")
        else:
            lines.append(f"- {b.text}")
    return "\n".join(lines)


def _full_url(url: str) -> str:
    norm = normalize_url(url)
    return f"https://{norm}" if norm else ""


def build_form_kit(app_dir: Path, platform: Platform = "gupy") -> tuple[dict, list[CopyStep]]:
    payload_path = app_dir / "payload.yaml"
    if not payload_path.exists():
        raise FileNotFoundError(f"payload.yaml não encontrado em {app_dir}")

    raw = yaml.safe_load(payload_path.read_text(encoding="utf-8"))
    payload = Payload.model_validate(raw)

    summary_limit = PLATFORM_SUMMARY_LIMITS.get(platform, 5000)
    summary_len = len(payload.profile.summary)
    summary_ok = summary_len <= summary_limit

    skills_flat: list[str] = []
    for group in payload.skills_groups:
        for item in group.items:
            if item not in skills_flat:
                skills_flat.append(item)

    experiences_kit = []
    for exp in payload.experiences:
        start, end, is_current = _split_period(exp.period)
        experiences_kit.append(
            {
                "id": exp.id,
                "org": exp.org,
                "role": exp.role,
                "location": exp.location,
                "start_date": start,
                "end_date": end,
                "is_current": is_current,
                "description": _format_bullets(exp.bullets),
                "link": _full_url(exp.link),
            }
        )

    projects_kit = []
    for proj in payload.projects:
        projects_kit.append(
            {
                "id": proj.id,
                "title": proj.title,
                "subtitle": proj.subtitle,
                "year": proj.year,
                "description": _format_bullets(proj.bullets),
                "link": _full_url(proj.link),
            }
        )

    education_kit = []
    for edu in payload.education:
        education_kit.append(
            {
                "institution": edu.institution,
                "degree": edu.degree,
                "location": edu.location,
                "expected_graduation": _parse_month_year(edu.expected_graduation),
                "gpa": edu.gpa,
            }
        )

    kit = {
        "platform": platform,
        "meta": payload.meta.model_dump(),
        "contact": {
            "name": payload.profile.name,
            "location": payload.profile.location,
            "phone": payload.profile.phone,
            "phone_digits": re.sub(r"\D+", "", payload.profile.phone),
            "email": payload.profile.email,
            "linkedin": _full_url(payload.profile.linkedin),
            "github": _full_url(payload.profile.github),
            "portfolio": _full_url(payload.profile.portfolio),
        },
        "summary": {
            "text": payload.profile.summary,
            "length": summary_len,
            "limit": summary_limit,
            "within_limit": summary_ok,
        },
        "education": education_kit,
        "experiences": experiences_kit,
        "projects": projects_kit,
        "skills": skills_flat,
        "languages": payload.languages_line,
    }

    # Build ordered clipboard steps matching typical portal order
    steps: list[CopyStep] = [
        CopyStep(
            key="summary",
            label="Resumo Profissional",
            value=payload.profile.summary,
            hint=f"{summary_len}/{summary_limit} chars ({platform})",
        )
    ]

    if education_kit:
        edu0 = education_kit[0]
        steps.append(
            CopyStep(
                key="education.institution",
                label="Formação — Instituição",
                value=edu0["institution"],
            )
        )
        steps.append(
            CopyStep(
                key="education.degree",
                label="Formação — Curso",
                value=edu0["degree"],
                hint=f"Previsão: {edu0['expected_graduation']}",
            )
        )

    for idx, exp in enumerate(experiences_kit, start=1):
        period_hint = (
            f"{exp['start_date']} até Atual"
            if exp["is_current"]
            else f"{exp['start_date']} até {exp['end_date']}"
        )
        steps.append(
            CopyStep(
                key=f"exp.{idx}.org",
                label=f"Experiência {idx} — Empresa/Org",
                value=exp["org"],
                hint=period_hint,
            )
        )
        steps.append(
            CopyStep(
                key=f"exp.{idx}.role",
                label=f"Experiência {idx} — Cargo",
                value=exp["role"],
                hint=period_hint,
            )
        )
        steps.append(
            CopyStep(
                key=f"exp.{idx}.description",
                label=f"Experiência {idx} — Descrição",
                value=exp["description"],
            )
        )

    steps.append(
        CopyStep(
            key="skills",
            label="Skills (lista completa do CV)",
            value=", ".join(skills_flat),
            hint=f"{len(skills_flat)} skills",
        )
    )

    for key, label, val in [
        ("contact.linkedin", "Link — LinkedIn", kit["contact"]["linkedin"]),
        ("contact.github", "Link — GitHub", kit["contact"]["github"]),
        ("contact.portfolio", "Link — Portfólio", kit["contact"]["portfolio"]),
    ]:
        if val:
            steps.append(CopyStep(key=key, label=label, value=val))

    return kit, steps


def write_form_kit(app_dir: Path, platform: Platform = "gupy") -> tuple[Path, dict, list[CopyStep]]:
    kit, steps = build_form_kit(app_dir, platform=platform)
    build_dir = app_dir / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    out_path = build_dir / "form-kit.json"
    kit_with_steps = {**kit, "copy_steps": [asdict(s) for s in steps]}
    out_path.write_text(
        json.dumps(kit_with_steps, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return out_path, kit, steps
