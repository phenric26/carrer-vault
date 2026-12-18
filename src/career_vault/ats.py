"""Local ATS keyword matcher comparing job.md against payload.yaml and the local vault."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

# Common technical & domain terms to detect in job descriptions even if absent from skills.yaml
COMMON_TECH_TERMS = [
    "Python",
    "SQL",
    "TypeScript",
    "JavaScript",
    "Java",
    "Go",
    "Rust",
    "C++",
    "Bash",
    "Docker",
    "Docker Compose",
    "Kubernetes",
    "Terraform",
    "Ansible",
    "Linux",
    "Git",
    "GitHub Actions",
    "CI/CD",
    "AWS",
    "GCP",
    "Azure",
    "PostgreSQL",
    "MySQL",
    "SQLite",
    "Redis",
    "MongoDB",
    "FastAPI",
    "Django",
    "NestJS",
    "React",
    "Next.js",
    "Angular",
    "Flutter",
    "Pandas",
    "NumPy",
    "SciPy",
    "Plotly",
    "Streamlit",
    "PyTorch",
    "TensorFlow",
    "Scikit-learn",
    "OpenCV",
    "LangChain",
    "Apache Airflow",
    "Airflow",
    "Apache Superset",
    "Superset",
    "Power BI",
    "Tableau",
    "Looker",
    "Excel",
    "Google Sheets",
    "Spark",
    "dbt",
    "Kafka",
    "ETL",
    "LGPD",
    "REST",
    "GraphQL",
    "pytest",
    "Playwright",
    "Networking",
    "Firewall",
    "VPN",
]


@dataclass
class ATSReport:
    covered: list[str]
    missed_in_vault: list[str]
    real_gaps: list[str]

    @property
    def total_detected(self) -> int:
        return len(self.covered) + len(self.missed_in_vault) + len(self.real_gaps)

    @property
    def coverage_pct(self) -> float:
        if self.total_detected == 0:
            return 100.0
        return (len(self.covered) / self.total_detected) * 100.0


def _contains_term(text: str, term: str) -> bool:
    pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
    return bool(pattern.search(text))


def _load_vault_terms(repo_root: Path) -> set[str]:
    terms: set[str] = set()
    skills_path = repo_root / "skills.yaml"
    if skills_path.exists():
        data = yaml.safe_load(skills_path.read_text(encoding="utf-8")) or {}
        for group in data.get("groups", []) or []:
            for item in group.get("items", []) or []:
                if isinstance(item, dict) and item.get("level") != "never_claim":
                    name = str(item.get("name", "")).strip()
                    if name:
                        terms.add(name)
    return terms


def _load_vault_text(repo_root: Path) -> str:
    chunks: list[str] = []
    for folder in ("experiences", "projects"):
        d = repo_root / folder
        if d.exists():
            for p in d.glob("*.yaml"):
                if not p.name.startswith("_"):
                    chunks.append(p.read_text(encoding="utf-8"))
    skills_path = repo_root / "skills.yaml"
    if skills_path.exists():
        chunks.append(skills_path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def analyze_ats(app_dir: Path, repo_root: Path) -> ATSReport:
    job_path = app_dir / "job.md"
    payload_path = app_dir / "payload.yaml"
    if not job_path.exists():
        raise FileNotFoundError(f"job.md não encontrado em {app_dir}")
    if not payload_path.exists():
        raise FileNotFoundError(f"payload.yaml não encontrado em {app_dir}")

    job_text = job_path.read_text(encoding="utf-8")
    payload_text = payload_path.read_text(encoding="utf-8")
    vault_terms = _load_vault_terms(repo_root)
    vault_text = _load_vault_text(repo_root)

    # Deduplicate candidate terms case-insensitively while preserving display casing
    candidates_map: dict[str, str] = {}
    for term in [*COMMON_TECH_TERMS, *sorted(vault_terms)]:
        key = term.lower()
        if key not in candidates_map:
            candidates_map[key] = term

    covered: list[str] = []
    missed_in_vault: list[str] = []
    real_gaps: list[str] = []

    for term in sorted(candidates_map.values(), key=str.lower):
        if not _contains_term(job_text, term):
            continue
        if _contains_term(payload_text, term):
            covered.append(term)
        elif term in vault_terms or _contains_term(vault_text, term):
            missed_in_vault.append(term)
        else:
            real_gaps.append(term)

    return ATSReport(
        covered=covered,
        missed_in_vault=missed_in_vault,
        real_gaps=real_gaps,
    )
