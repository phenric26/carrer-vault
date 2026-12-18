"""Unified CLI (`cv-vault`) for Career-as-Code."""

from __future__ import annotations

import argparse
import datetime
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from career_vault.builder import build_application, find_repo_root
from career_vault.importers import import_github_repo, import_pdf_text


def _read_clipboard() -> str:
    candidates = [
        ["wl-paste", "--no-newline"],
        ["xclip", "-o", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--output"],
        ["pbpaste"],
    ]
    for cmd in candidates:
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
    raise RuntimeError(
        "Não foi possível ler a área de transferência (instale wl-clipboard, xclip ou xsel)."
    )


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "vaga"


def cmd_init(args: argparse.Namespace) -> int:
    root = find_repo_root()
    profile_path = root / "profile.yaml"
    skills_path = root / "skills.yaml"

    if profile_path.exists() and not args.force:
        print(f"Aviso: {profile_path} já existe (use --force para sobrescrever).")
        return 0

    print("=== Configuração inicial do Career Vault ===")
    name = input("Nome completo: ").strip() or "Seu Nome"
    location = input("Cidade, UF (ex: Brasília, DF): ").strip() or "Brasília, DF"
    phone = input("Telefone (opcional): ").strip()
    email = input("Email: ").strip()
    github = input("GitHub (ex: github.com/seu-usuario): ").strip()
    linkedin = input("LinkedIn (ex: linkedin.com/in/seu-usuario): ").strip()
    portfolio = input("Portfólio (opcional): ").strip()
    institution = input("Universidade/Instituição: ").strip() or "Sua Universidade"
    degree = input("Curso (ex: Bacharelado em Engenharia de Software): ").strip() or "Seu Curso"
    expected_grad = input("Previsão de formatura (ex: Jul/2028): ").strip() or "Dez/2028"
    languages_pt = (
        input("Idiomas PT (ex: Português (Nativo), Inglês (Intermediário)): ").strip()
        or "Português (Nativo)"
    )

    profile_data = {
        "name": name,
        "location": location,
        "phone": phone,
        "email": email,
        "github": github,
        "linkedin": linkedin,
        "portfolio": portfolio,
        "education": [
            {
                "institution": {"pt": institution, "en": institution},
                "degree": {"pt": degree, "en": degree},
                "location": location,
                "expected_graduation": expected_grad,
                "gpa": "",
            }
        ],
        "languages": {"pt": languages_pt, "en": languages_pt},
    }
    profile_path.write_text(
        yaml.safe_dump(profile_data, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    print(f"OK: {profile_path} criado.")

    if not skills_path.exists():
        example_skills = root / "skills.example.yaml"
        if example_skills.exists():
            shutil.copy2(example_skills, skills_path)
            print(f"OK: {skills_path} criado a partir de skills.example.yaml.")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    root = find_repo_root()
    if args.source == "github":
        for repo in args.repos:
            try:
                out = import_github_repo(
                    repo, root / "projects", overwrite=args.overwrite
                )
                print(f"OK: importado {repo} -> {out}")
            except Exception as exc:
                print(f"Erro ao importar {repo}: {exc}", file=sys.stderr)
                return 1
        return 0

    if args.source == "pdf":
        out_path = Path(args.output) if args.output else root / ".tmp" / "imported_cv.txt"
        try:
            saved = import_pdf_text(Path(args.pdf_file), out_path)
            print(f"OK: texto extraído para {saved}")
            return 0
        except Exception as exc:
            print(f"Erro ao extrair PDF: {exc}", file=sys.stderr)
            return 1
    return 1


def cmd_new(args: argparse.Namespace) -> int:
    root = find_repo_root()
    ym = datetime.date.today().strftime("%Y-%m")
    folder_name = f"{ym}-{_slugify(args.company)}-{_slugify(args.slug)}"
    app_dir = root / "applications" / folder_name
    app_dir.mkdir(parents=True, exist_ok=True)
    job_md = app_dir / "job.md"

    if args.clipboard:
        try:
            content = _read_clipboard()
        except RuntimeError as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        job_md.write_text(
            f"# {args.slug} — {args.company}\n\n{content}\n", encoding="utf-8"
        )
    else:
        if not job_md.exists():
            job_md.write_text(
                f"# {args.slug} — {args.company}\n\nCole aqui a descrição completa da vaga.\n",
                encoding="utf-8",
            )

    print(f"OK: candidatura criada em {app_dir}")
    print(f"Próximo passo: preencha {job_md} e gere {app_dir / 'payload.yaml'}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    try:
        build_application(
            Path(args.application_dir).resolve(),
            engine=args.engine,
            export_tex=args.export_tex,
            strict_vault=args.strict_vault,
        )
        return 0
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    root = find_repo_root()
    ok = True

    print(f"=== Career Vault Doctor ({root}) ===")
    for binary, required in [("typst", True), ("pdflatex", False)]:
        found = shutil.which(binary)
        status = f"OK ({found})" if found else ("AUSENTE (obrigatório)" if required else "ausente (opcional)")
        print(f"- {binary}: {status}")
        if required and not found:
            ok = False

    for fname in ["profile.yaml", "skills.yaml"]:
        fpath = root / fname
        if fpath.exists():
            try:
                yaml.safe_load(fpath.read_text(encoding="utf-8"))
                print(f"- {fname}: OK")
            except Exception as exc:
                print(f"- {fname}: ERRO YAML ({exc})")
                ok = False
        else:
            print(f"- {fname}: não encontrado (rode `cv-vault init` ou copie o .example.yaml)")

    for folder in ["experiences", "projects"]:
        dpath = root / folder
        files = [p for p in sorted(dpath.glob("*.yaml")) if not p.name.startswith("_")] if dpath.exists() else []
        bad = 0
        for p in files:
            try:
                yaml.safe_load(p.read_text(encoding="utf-8"))
            except Exception as exc:
                print(f"- {folder}/{p.name}: ERRO YAML ({exc})")
                bad += 1
                ok = False
        print(f"- {folder}/: {len(files)} arquivo(s) verificado(s), {bad} erro(s)")

    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cv-vault",
        description="Career-as-Code CLI: gerencie seu vault e compile currículos de 1 página.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Wizard interativo para criar profile.yaml e skills.yaml.")
    p_init.add_argument("--force", action="store_true", help="Sobrescreve profile.yaml existente.")
    p_init.set_defaults(func=cmd_init)

    p_imp = sub.add_parser("import", help="Importa projetos do GitHub ou texto de um PDF/LinkedIn.")
    imp_sub = p_imp.add_subparsers(dest="source", required=True)

    p_gh = imp_sub.add_parser("github", help="Importa repositórios do GitHub para projects/*.yaml.")
    p_gh.add_argument("repos", nargs="+", help="URLs ou slugs owner/repo do GitHub.")
    p_gh.add_argument("--overwrite", action="store_true", help="Sobrescreve arquivos existentes.")
    p_gh.set_defaults(func=cmd_import)

    p_pdf = imp_sub.add_parser("pdf", help="Extrai texto de um CV ou PDF exportado do LinkedIn.")
    p_pdf.add_argument("pdf_file", help="Caminho do arquivo PDF.")
    p_pdf.add_argument("-o", "--output", help="Arquivo de saída (padrão: .tmp/imported_cv.txt).")
    p_pdf.set_defaults(func=cmd_import)

    p_new = sub.add_parser("new", help="Cria pasta de candidatura em applications/<AAAA-MM>-<empresa>-<slug>/.")
    p_new.add_argument("company", help="Nome da empresa.")
    p_new.add_argument("slug", help="Slug curto da vaga (ex: estagio-dados).")
    p_new.add_argument("--clipboard", action="store_true", help="Preenche job.md com o conteúdo da área de transferência.")
    p_new.set_defaults(func=cmd_new)

    p_build = sub.add_parser("build", help="Valida payload.yaml e compila cv.pdf de 1 página.")
    p_build.add_argument("application_dir", help="Pasta da candidatura.")
    p_build.add_argument("--export-tex", action="store_true", help="Exporta também cv.tex.")
    p_build.add_argument("--engine", choices=["typst", "latex"], default="typst", help="Motor de compilação.")
    p_build.add_argument("--strict-vault", action="store_true", help="Exige que todos os IDs existam em experiences/ e projects/.")
    p_build.set_defaults(func=cmd_build)

    p_doc = sub.add_parser("doctor", help="Verifica ambiente (typst/pdflatex) e integridade dos YAMLs.")
    p_doc.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
