"""Importers to bootstrap the career vault from GitHub repositories and PDFs."""

from __future__ import annotations

import base64
import json
import re
import urllib.request
from pathlib import Path

import yaml
from pypdf import PdfReader


def _parse_github_slug(repo_or_url: str) -> str:
    cleaned = repo_or_url.strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) < 2:
        raise ValueError(f"Repositório GitHub inválido: {repo_or_url}")
    return f"{parts[0]}/{parts[1]}"


def _github_get(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "career-vault-cli",
            "Accept": "application/vnd.github.v3+json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "projeto"


def import_github_repo(repo_or_url: str, projects_dir: Path, *, overwrite: bool = False) -> Path:
    """Fetch GitHub repo metadata, languages, and README and write a draft project YAML."""
    full_name = _parse_github_slug(repo_or_url)
    meta = _github_get(f"https://api.github.com/repos/{full_name}")
    langs_data = _github_get(f"https://api.github.com/repos/{full_name}/languages")

    readme_excerpt = ""
    try:
        readme_data = _github_get(f"https://api.github.com/repos/{full_name}/readme")
        if isinstance(readme_data, dict) and "content" in readme_data:
            raw_readme = base64.b64decode(readme_data["content"]).decode("utf-8", errors="replace")
            lines = [line.strip() for line in raw_readme.splitlines() if line.strip() and not line.strip().startswith("![")]
            readme_excerpt = " ".join(lines[:4])[:300]
    except Exception:
        pass

    repo_name = meta.get("name") or full_name.split("/")[-1]
    slug = _slugify(repo_name)
    out_path = projects_dir / f"{slug}.yaml"
    if out_path.exists() and not overwrite:
        raise FileExistsError(f"Arquivo já existe: {out_path} (use --overwrite para substituir)")

    languages = list(langs_data.keys()) if isinstance(langs_data, dict) else []
    pushed_at = str(meta.get("pushed_at") or meta.get("created_at") or "2026")
    year = pushed_at[:4]
    description = (meta.get("description") or "").strip() or f"Projeto {repo_name}"

    facts = [f"Repositório público: github.com/{full_name}."]
    if description:
        facts.append(f"Descrição: {description}")
    if languages:
        facts.append(f"Linguagens detectadas no GitHub: {', '.join(languages[:6])}.")
    if readme_excerpt:
        facts.append(f"Trecho do README: {readme_excerpt}")

    payload = {
        "id": slug,
        "title": repo_name,
        "subtitle": {
            "pt": ", ".join(languages[:4]) if languages else "Projeto de Software",
            "en": ", ".join(languages[:4]) if languages else "Software Project",
        },
        "year": year,
        "link": f"github.com/{full_name}",
        "stack": languages[:8],
        "tags": [_slugify(t) for t in (meta.get("topics") or languages[:4])],
        "facts_verified": facts,
        "bullets": {
            "pt": [
                {
                    "label": "Resumo",
                    "text": f"TODO: revisar bullet baseado em facts_verified ({description}).",
                }
            ],
            "en": [
                {
                    "label": "Summary",
                    "text": f"TODO: review bullet based on facts_verified ({description}).",
                }
            ],
        },
    }

    projects_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return out_path


def import_pdf_text(pdf_path: Path, output_path: Path) -> Path:
    """Extract raw text from an existing CV or LinkedIn PDF export for structured vault drafting."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF não encontrado: {pdf_path}")

    reader = PdfReader(str(pdf_path))
    pages_text = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        pages_text.append(f"--- PAGE {idx} ---\n{text}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n\n".join(pages_text) + "\n", encoding="utf-8")
    return output_path
