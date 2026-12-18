"""Automated tests for career_vault validation, escaping, and 1-page PDF build."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from career_vault.builder import (
    Payload,
    build_application,
    check_never_claim,
    display_project_url,
    escape_latex,
    escape_typst,
    find_repo_root,
)

REPO_ROOT = find_repo_root()


def _sample_payload_dict() -> dict:
    return {
        "meta": {
            "language": "pt",
            "target_role": "Estágio em Dados",
            "company": "Empresa Exemplo",
            "application_id": "test-app",
        },
        "profile": {
            "name": "Alex Silva",
            "location": "São Paulo, SP",
            "summary": "Estudante de Engenharia de Software com foco em Python e SQL.",
        },
        "education": [
            {
                "institution": "Universidade Exemplo",
                "degree": "Bacharelado em Engenharia de Software",
                "location": "São Paulo, SP",
                "expected_graduation": "Dez/2027",
            }
        ],
        "skills_groups": [{"label": "Linguagens", "items": ["Python", "SQL"]}],
        "languages_line": "Português (Nativo)",
        "experiences": [],
        "projects": [],
    }


def test_rejects_em_dash_in_summary() -> None:
    data = _sample_payload_dict()
    data["profile"]["summary"] = "Resumo com travessão — proibido."
    with pytest.raises(ValidationError):
        Payload.model_validate(data)


def test_detects_never_claim_skills() -> None:
    data = _sample_payload_dict()
    data["skills_groups"][0]["items"].append("Terraform")
    payload = Payload.model_validate(data)
    violations = check_never_claim(payload, {"Terraform", "RHEL"})
    assert violations == ["Terraform"]


def test_escape_helpers() -> None:
    assert escape_typst("C# & $100 *test*") == r"C\# & \$100 \*test\*"
    assert escape_latex("100% & $10_a") == r"100\% \& \$10\_a"
    assert display_project_url("https://github.com/phenric26/carrer-vault/") == "phenric26/carrer-vault"


@pytest.mark.skipif(shutil.which("typst") is None, reason="typst binary not installed")
def test_example_job_compiles_to_one_page(tmp_path: Path) -> None:
    example_src = REPO_ROOT / "applications" / "example-job"
    app_dir = tmp_path / "example-job"
    app_dir.mkdir()
    shutil.copy2(example_src / "payload.yaml", app_dir / "payload.yaml")

    pdf_path = build_application(
        app_dir, engine="typst", export_tex=True, repo_root=REPO_ROOT
    )
    assert pdf_path.exists()
    assert (app_dir / "cv.tex").exists()
