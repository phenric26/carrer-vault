"""Validate payload.yaml, cross-check vault IDs, compile 1-page cv.pdf (Typst/LaTeX), and optionally export .tex."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Literal

import jinja2
import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator
from pypdf import PdfReader

LATEX_SPECIAL_CHARS = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
LATEX_ESCAPE_RE = re.compile(
    "|".join(re.escape(k) for k in LATEX_SPECIAL_CHARS.keys())
)

TYPST_SPECIAL_CHARS = {
    "\\": r"\\",
    "#": r"\#",
    "$": r"\$",
    "*": r"\*",
    "_": r"\_",
    "<": r"\<",
    ">": r"\>",
    "@": r"\@",
    "[": r"\[",
    "]": r"\]",
    "`": r"\`",
    '"': r'\"',
}
TYPST_ESCAPE_RE = re.compile(
    "|".join(re.escape(k) for k in TYPST_SPECIAL_CHARS.keys())
)


def find_repo_root(start: Path | None = None) -> Path:
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / "templates" / "base.typ.j2").exists():
            return candidate
    return Path(__file__).resolve().parent.parent.parent


def escape_latex(text: str) -> str:
    if not text:
        return ""
    return LATEX_ESCAPE_RE.sub(lambda m: LATEX_SPECIAL_CHARS[m.group(0)], text)


def escape_typst(text: str) -> str:
    if not text:
        return ""
    return TYPST_ESCAPE_RE.sub(lambda m: TYPST_SPECIAL_CHARS[m.group(0)], text)


def normalize_url(url: str) -> str:
    cleaned = url.strip()
    for prefix in ("https://", "http://"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    return cleaned.rstrip("/")


def display_project_url(url: str) -> str:
    normalized = normalize_url(url)
    for prefix in ("github.com/", "www.github.com/"):
        if normalized.startswith(prefix):
            return normalized[len(prefix) :]
    return normalized


class Meta(BaseModel):
    language: Literal["pt", "en"]
    target_role: str = Field(min_length=1)
    company: str = Field(min_length=1)
    application_id: str = Field(min_length=1)


class Profile(BaseModel):
    name: str = Field(min_length=1)
    location: str = Field(min_length=1)
    phone: str = ""
    email: str = ""
    github: str = ""
    linkedin: str = ""
    portfolio: str = ""
    summary: str = Field(min_length=1)

    @field_validator("summary")
    @classmethod
    def no_em_dash(cls, v: str) -> str:
        if "—" in v:
            raise ValueError("Travessão ('—') não é permitido no resumo.")
        return v


class EducationItem(BaseModel):
    institution: str = Field(min_length=1)
    degree: str = Field(min_length=1)
    location: str = Field(min_length=1)
    expected_graduation: str = Field(min_length=1)
    gpa: str = ""


class SkillGroup(BaseModel):
    label: str = Field(min_length=1)
    items: list[str] = Field(min_length=1)


class Bullet(BaseModel):
    label: str = ""
    text: str = Field(min_length=1)

    @field_validator("label", "text")
    @classmethod
    def no_em_dash(cls, v: str) -> str:
        if "—" in v:
            raise ValueError("Travessão ('—') não é permitido em bullets.")
        return v


class ExperienceItem(BaseModel):
    id: str = Field(min_length=1)
    org: str = Field(min_length=1)
    role: str = Field(min_length=1)
    location: str = ""
    period: str = Field(min_length=1)
    link: str = ""
    bullets: list[Bullet] = Field(min_length=1)


class ProjectItem(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    subtitle: str = ""
    year: str = Field(min_length=1)
    link: str = ""
    bullets: list[Bullet] = Field(min_length=1)


class Payload(BaseModel):
    meta: Meta
    profile: Profile
    education: list[EducationItem] = Field(min_length=1)
    skills_groups: list[SkillGroup] = Field(min_length=1)
    languages_line: str = Field(min_length=1)
    experiences: list[ExperienceItem] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)


def load_never_claim_skills(skills_path: Path) -> set[str]:
    if not skills_path.exists():
        return set()
    data = yaml.safe_load(skills_path.read_text(encoding="utf-8")) or {}
    blocked: set[str] = set()
    for item in data.get("never_claim", []) or []:
        if isinstance(item, str) and item.strip():
            blocked.add(item.strip())
    for group in data.get("groups", []) or []:
        for skill in group.get("items", []) or []:
            if isinstance(skill, dict) and skill.get("level") == "never_claim":
                name = str(skill.get("name", "")).strip()
                if name:
                    blocked.add(name)
    return blocked


def check_never_claim(payload: Payload, blocked_skills: set[str]) -> list[str]:
    if not blocked_skills:
        return []
    searchable_chunks = [
        payload.profile.summary,
        *(item for g in payload.skills_groups for item in g.items),
        *(b.text for e in payload.experiences for b in e.bullets),
        *(b.label for e in payload.experiences for b in e.bullets),
        *(b.text for p in payload.projects for b in p.bullets),
        *(b.label for p in payload.projects for b in p.bullets),
        *(p.subtitle for p in payload.projects),
    ]
    haystack = "\n".join(searchable_chunks)
    violations: list[str] = []
    for skill in sorted(blocked_skills):
        pattern = re.compile(rf"(?<!\w){re.escape(skill)}(?!\w)", re.IGNORECASE)
        if pattern.search(haystack):
            violations.append(skill)
    return violations


def check_vault_ids(payload: Payload, repo_root: Path) -> list[str]:
    """Verify that experience/project IDs referenced in payload exist in vault YAMLs."""
    missing: list[str] = []
    exp_ids: set[str] = set()
    proj_ids: set[str] = set()

    exp_dir = repo_root / "experiences"
    if exp_dir.exists():
        for path in exp_dir.glob("*.yaml"):
            if path.name.startswith("_"):
                continue
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(data, dict) and data.get("id"):
                exp_ids.add(str(data["id"]))

    proj_dir = repo_root / "projects"
    if proj_dir.exists():
        for path in proj_dir.glob("*.yaml"):
            if path.name.startswith("_"):
                continue
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(data, dict) and data.get("id"):
                proj_ids.add(str(data["id"]))

    for exp in payload.experiences:
        if exp.id not in exp_ids:
            missing.append(f"experience:{exp.id}")
    for proj in payload.projects:
        if proj.id not in proj_ids:
            missing.append(f"project:{proj.id}")
    return missing


def build_template_context(payload: Payload, esc: Callable[[str], str]) -> dict:
    return {
        "meta": payload.meta.model_dump(),
        "profile": {
            "name": esc(payload.profile.name),
            "location": esc(payload.profile.location),
            "phone": esc(payload.profile.phone),
            "email": esc(payload.profile.email),
            "email_raw": payload.profile.email.strip(),
            "github": esc(normalize_url(payload.profile.github)),
            "github_raw": normalize_url(payload.profile.github),
            "linkedin": esc(normalize_url(payload.profile.linkedin)),
            "linkedin_raw": normalize_url(payload.profile.linkedin),
            "portfolio": esc(normalize_url(payload.profile.portfolio)),
            "portfolio_raw": normalize_url(payload.profile.portfolio),
            "summary": esc(payload.profile.summary),
        },
        "education": [
            {
                "institution": esc(e.institution),
                "degree": esc(e.degree),
                "location": esc(e.location),
                "expected_graduation": esc(e.expected_graduation),
                "gpa": esc(e.gpa),
            }
            for e in payload.education
        ],
        "skills_groups": [
            {
                "label": esc(g.label),
                "items": [esc(item) for item in g.items],
            }
            for g in payload.skills_groups
        ],
        "languages_line": esc(payload.languages_line),
        "experiences": [
            {
                "id": e.id,
                "org": esc(e.org),
                "role": esc(e.role),
                "location": esc(e.location),
                "period": esc(e.period),
                "link": esc(normalize_url(e.link)) if e.link else "",
                "link_raw": normalize_url(e.link) if e.link else "",
                "bullets": [
                    {
                        "label": esc(b.label),
                        "text": esc(b.text),
                    }
                    for b in e.bullets
                ],
            }
            for e in payload.experiences
        ],
        "projects": [
            {
                "id": p.id,
                "title": esc(p.title),
                "subtitle": esc(p.subtitle),
                "year": esc(p.year),
                "link": esc(display_project_url(p.link)) if p.link else "",
                "link_raw": normalize_url(p.link) if p.link else "",
                "bullets": [
                    {
                        "label": esc(b.label),
                        "text": esc(b.text),
                    }
                    for b in p.bullets
                ],
            }
            for p in payload.projects
        ],
    }


def render_typst(context: dict, template_path: Path) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(template_path.parent)),
        block_start_string="<%",
        block_end_string="%>",
        variable_start_string="<<",
        variable_end_string=">>",
        comment_start_string="<#",
        comment_end_string="#>",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    template = env.get_template(template_path.name)
    return template.render(**context)


def render_tex(context: dict, template_path: Path) -> str:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(template_path.parent)),
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="}",
        line_statement_prefix="%%",
        line_comment_prefix="%#",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
    )
    template = env.get_template(template_path.name)
    return template.render(**context)


def compile_typst_pdf(typ_content: str, app_dir: Path) -> Path:
    build_dir = app_dir / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    typ_file = build_dir / "cv.typ"
    typ_file.write_text(typ_content, encoding="utf-8")

    if shutil.which("typst") is None:
        raise RuntimeError(
            f"typst não encontrado no PATH (arquivo salvo em {typ_file})."
        )

    final_pdf = app_dir / "cv.pdf"
    result = subprocess.run(
        ["typst", "compile", str(typ_file), str(final_pdf)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Falha na compilação Typst:\n{result.stdout}\n{result.stderr}"
        )
    return final_pdf


def compile_latex_pdf(tex_content: str, app_dir: Path) -> Path:
    build_dir = app_dir / "build"
    build_dir.mkdir(parents=True, exist_ok=True)
    tex_file = build_dir / "cv.tex"
    tex_file.write_text(tex_content, encoding="utf-8")

    if shutil.which("pdflatex") is None:
        raise RuntimeError(
            f"pdflatex não encontrado no PATH (arquivo .tex salvo em {tex_file})."
        )

    cmd = [
        "pdflatex",
        "-interaction=nonstopmode",
        "-halt-on-error",
        f"-output-directory={build_dir}",
        str(tex_file),
    ]
    for _ in range(2):
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"Falha na compilação LaTeX:\n{result.stdout[-2000:]}\n{result.stderr}"
            )

    built_pdf = build_dir / "cv.pdf"
    final_pdf = app_dir / "cv.pdf"
    shutil.copy2(built_pdf, final_pdf)
    return final_pdf


def build_application(
    app_dir: Path,
    *,
    engine: Literal["typst", "latex"] = "typst",
    export_tex: bool = False,
    strict_vault: bool = False,
    repo_root: Path | None = None,
) -> Path:
    root = repo_root or find_repo_root(app_dir)
    payload_path = app_dir / "payload.yaml"
    if not payload_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {payload_path}")

    raw_data = yaml.safe_load(payload_path.read_text(encoding="utf-8"))
    try:
        payload = Payload.model_validate(raw_data)
    except ValidationError as exc:
        raise ValueError(f"Erro de validação em {payload_path}:\n{exc}") from exc

    blocked = load_never_claim_skills(root / "skills.yaml")
    violations = check_never_claim(payload, blocked)
    if violations:
        raise ValueError(
            f"Skills marcadas como never_claim encontradas no payload: {', '.join(violations)}"
        )

    if strict_vault:
        missing = check_vault_ids(payload, root)
        if missing:
            raise ValueError(
                f"IDs não encontrados no vault local (--strict-vault): {', '.join(missing)}"
            )

    typst_tpl = root / "templates" / "base.typ.j2"
    latex_tpl = root / "templates" / "base.tex.j2"

    if export_tex:
        tex_context = build_template_context(payload, escape_latex)
        tex_content = render_tex(tex_context, latex_tpl)
        exported_tex = app_dir / "cv.tex"
        exported_tex.write_text(tex_content, encoding="utf-8")
        print(f"Exportado: {exported_tex}")

    if engine == "typst":
        typ_context = build_template_context(payload, escape_typst)
        typ_content = render_typst(typ_context, typst_tpl)
        pdf_path = compile_typst_pdf(typ_content, app_dir)
    else:
        tex_context = build_template_context(payload, escape_latex)
        tex_content = render_tex(tex_context, latex_tpl)
        pdf_path = compile_latex_pdf(tex_content, app_dir)

    reader = PdfReader(str(pdf_path))
    num_pages = len(reader.pages)
    if num_pages != 1:
        raise RuntimeError(
            f"O PDF gerado possui {num_pages} página(s). O limite estrito é exatamente 1 página."
        )

    print(
        f"OK: {pdf_path} gerado com sucesso (1 página, engine={engine}, idioma={payload.meta.language})."
    )
    return pdf_path
