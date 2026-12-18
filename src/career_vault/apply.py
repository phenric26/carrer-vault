"""One-shot `cv-vault apply` pipeline supporting Gemini and OpenAI (BYOK)."""

from __future__ import annotations

import datetime
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Literal

import yaml

from career_vault.ats import analyze_ats
from career_vault.builder import build_application
from career_vault.forms import Platform, write_form_kit

Provider = Literal["auto", "gemini", "openai"]


def load_dotenv(repo_root: Path) -> None:
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val


def resolve_provider(provider: Provider) -> tuple[Literal["gemini", "openai"], str]:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()

    if provider == "gemini":
        if not gemini_key:
            raise RuntimeError("GEMINI_API_KEY não definida no ambiente ou em .env.")
        return "gemini", gemini_key
    if provider == "openai":
        if not openai_key:
            raise RuntimeError("OPENAI_API_KEY não definida no ambiente ou em .env.")
        return "openai", openai_key

    if gemini_key:
        return "gemini", gemini_key
    if openai_key:
        return "openai", openai_key
    raise RuntimeError(
        "Nenhuma chave de API encontrada. Defina GEMINI_API_KEY ou OPENAI_API_KEY no arquivo .env."
    )


def _post_json_with_retry(
    url: str,
    body: dict,
    headers: dict[str, str],
    provider_label: str,
    retries: int = 3,
) -> dict:
    payload_bytes = json.dumps(body).encode("utf-8")
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url,
            data=payload_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                wait_s = 2 * attempt
                print(
                    f"API {provider_label} ocupada ({exc.code}). Tentando novamente em {wait_s}s ({attempt}/{retries})..."
                )
                time.sleep(wait_s)
                continue
            raise RuntimeError(
                f"Erro na API {provider_label} ({exc.code}): {err_body}"
            ) from exc
    raise RuntimeError(f"Erro inesperado na API {provider_label}.")


def _call_gemini(api_key: str, model: str, system_prompt: str, user_prompt: str) -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={api_key}"
    )
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    data = _post_json_with_retry(
        url, body, {"Content-Type": "application/json"}, "Gemini"
    )
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Resposta vazia da API Gemini: {data}")
    parts = candidates[0].get("content", {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts)


def _call_openai(api_key: str, model: str, system_prompt: str, user_prompt: str) -> str:
    url = "https://api.openai.com/v1/chat/completions"
    body = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    data = _post_json_with_retry(
        url,
        body,
        {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        "OpenAI",
    )
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError(f"Resposta vazia da API OpenAI: {data}")
    return choices[0].get("message", {}).get("content", "")


def _extract_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def _load_vault_bundle(repo_root: Path) -> str:
    sections: list[str] = []
    for name in ("AGENTS.md", "profile.yaml", "skills.yaml"):
        p = repo_root / name
        if p.exists():
            sections.append(f"=== {name} ===\n{p.read_text(encoding='utf-8')}")

    for folder in ("experiences", "projects"):
        d = repo_root / folder
        if d.exists():
            for p in sorted(d.glob("*.yaml")):
                if not p.name.startswith("_"):
                    sections.append(
                        f"=== {folder}/{p.name} ===\n{p.read_text(encoding='utf-8')}"
                    )
    return "\n\n".join(sections)


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "vaga"


def run_apply(
    repo_root: Path,
    job_text: str,
    *,
    provider: Provider = "auto",
    model: str | None = None,
    platform: Platform = "gupy",
    export_tex: bool = False,
    app_dir: Path | None = None,
    max_retries: int = 2,
) -> Path:
    load_dotenv(repo_root)
    chosen_provider, api_key = resolve_provider(provider)
    chosen_model = model or (
        "gemini-3.5-flash-lite" if chosen_provider == "gemini" else "gpt-4o-mini"
    )

    vault_bundle = _load_vault_bundle(repo_root)
    system_prompt = (
        "Você é um assistente de Career-as-Code. Siga estritamente todas as regras do AGENTS.md "
        "(zero alucinação, zero skills never_claim, zero travessões '—', exatamente 1 página). "
        "Responda EXCLUSIVAMENTE com um objeto JSON válido contendo as chaves: "
        "'company_slug' (string curta kebab-case), 'role_slug' (string curta kebab-case), "
        "'payload' (objeto compatível com payload.yaml do AGENTS.md), "
        "'form_answers_md' (string markdown) e 'gap_report_md' (string markdown)."
    )

    base_user_prompt = (
        f"VAULT DO CANDIDATO:\n{vault_bundle}\n\n"
        f"DESCRIÇÃO DA VAGA:\n{job_text}\n\n"
        "Gere o JSON completo adaptando o currículo para exatamente 1 página."
    )

    call_fn = _call_gemini if chosen_provider == "gemini" else _call_openai
    print(f"Gerando candidatura via {chosen_provider} ({chosen_model})...")

    feedback = ""
    target_dir = app_dir
    for attempt in range(1, max_retries + 2):
        prompt = base_user_prompt
        if feedback:
            prompt += (
                f"\n\nCORREÇÃO OBRIGATÓRIA (tentativa {attempt}):\n{feedback}\n"
                "Corrija o JSON (enxugue bullets/itens se passou de 1 página) e retorne novamente."
            )

        raw_response = call_fn(api_key, chosen_model, system_prompt, prompt)
        result = _extract_json(raw_response)

        if target_dir is None:
            ym = datetime.date.today().strftime("%Y-%m")
            c_slug = _slugify(str(result.get("company_slug") or "empresa"))
            r_slug = _slugify(str(result.get("role_slug") or "vaga"))
            target_dir = repo_root / "applications" / f"{ym}-{c_slug}-{r_slug}"

        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / "job.md").write_text(job_text.strip() + "\n", encoding="utf-8")

        payload_obj = result.get("payload")
        if not isinstance(payload_obj, dict):
            feedback = "A chave 'payload' precisa ser um objeto JSON válido."
            continue

        (target_dir / "payload.yaml").write_text(
            yaml.safe_dump(payload_obj, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        if result.get("form_answers_md"):
            (target_dir / "form-answers.md").write_text(
                str(result["form_answers_md"]).strip() + "\n", encoding="utf-8"
            )
        if result.get("gap_report_md"):
            (target_dir / "gap-report.md").write_text(
                str(result["gap_report_md"]).strip() + "\n", encoding="utf-8"
            )

        try:
            pdf_path = build_application(
                target_dir,
                engine="typst",
                export_tex=export_tex,
                repo_root=repo_root,
            )
        except Exception as exc:
            feedback = str(exc)
            print(f"Tentativa {attempt} falhou na validação/build ({feedback}). Ajustando...")
            continue

        kit_path, _, _ = write_form_kit(target_dir, platform=platform)
        ats = analyze_ats(target_dir, repo_root)
        print(f"ATS: {ats.coverage_pct:.0f}% ({len(ats.covered)}/{ats.total_detected} termos técnicos)")
        print(f"Form-kit ({platform}): {kit_path}")
        print(f"Pronto! PDF em: {pdf_path}")
        return pdf_path

    raise RuntimeError(f"Falha após {max_retries + 1} tentativas. Último erro: {feedback}")
