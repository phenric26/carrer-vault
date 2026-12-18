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

from career_vault.apply import run_apply
from career_vault.ats import analyze_ats
from career_vault.builder import build_application, find_repo_root
from career_vault.forms import PLATFORM_SUMMARY_LIMITS, write_form_kit
from career_vault.importers import import_github_repo, import_pdf_text
from career_vault.tracker import VALID_STATUSES, list_applications, set_application_status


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


def _write_clipboard(text: str) -> str:
    candidates = [
        (["wl-copy"], "wl-copy"),
        (["xclip", "-selection", "clipboard"], "xclip"),
        (["xsel", "--clipboard", "--input"], "xsel"),
        (["pbcopy"], "pbcopy"),
    ]
    for cmd, name in candidates:
        if shutil.which(cmd[0]):
            res = subprocess.run(cmd, input=text, text=True, capture_output=True)
            if res.returncode == 0:
                return name
    raise RuntimeError(
        "Não foi possível copiar para a área de transferência (instale wl-clipboard, xclip ou xsel)."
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


def cmd_ats(args: argparse.Namespace) -> int:
    root = find_repo_root()
    app_dir = Path(args.application_dir).resolve()
    try:
        report = analyze_ats(app_dir, root)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print(f"=== ATS Match ({app_dir.name}) ===")
    print(f"Cobertura: {report.coverage_pct:.0f}% ({len(report.covered)}/{report.total_detected} termos técnicos detectados)")
    print(f"- Cobertos no CV: {', '.join(report.covered) if report.covered else '(nenhum)'}")
    print(f"- Disponíveis no Vault (fora do CV): {', '.join(report.missed_in_vault) if report.missed_in_vault else '(nenhum)'}")
    print(f"- Lacunas reais (ausentes do Vault): {', '.join(report.real_gaps) if report.real_gaps else '(nenhuma)'}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    root = find_repo_root()
    if args.action == "set":
        try:
            set_application_status(root, args.folder, args.new_status)
            print(f"OK: status de '{Path(args.folder).name}' atualizado para '{args.new_status}'.")
            return 0
        except Exception as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1

    rows = list_applications(root, include_example=args.all)
    if not rows:
        print("Nenhuma candidatura encontrada em applications/.")
        return 0

    print(f"{'PASTA':<34} {'STATUS':<10} {'LANG':<5} {'PDF':<4} {'EMPRESA / VAGA'}")
    print("-" * 92)
    for r in rows:
        pdf_flag = "OK" if r.has_pdf else "--"
        print(f"{r.folder:<34} {r.status:<10} {r.language:<5} {pdf_flag:<4} {r.company} - {r.role}")
    return 0


def cmd_form(args: argparse.Namespace) -> int:
    app_dir = Path(args.application_dir).resolve()
    try:
        out_path, kit, steps = write_form_kit(app_dir, platform=args.platform)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    summary = kit["summary"]
    limit_flag = "OK" if summary["within_limit"] else "ACIMA DO LIMITE"
    print(f"OK: form-kit salvo em {out_path}")
    print(f"- Plataforma: {kit['platform']}")
    print(f"- Resumo: {summary['length']}/{summary['limit']} chars ({limit_flag})")
    print(f"- Experiências: {len(kit['experiences'])} | Skills: {len(kit['skills'])} | Passos de cópia: {len(steps)}")
    print(f"Próximo passo: rode `uv run cv-vault copy {args.application_dir} --platform {args.platform}` para colar campo por campo.")
    return 0


def cmd_copy(args: argparse.Namespace) -> int:
    app_dir = Path(args.application_dir).resolve()
    try:
        _, _, steps = write_form_kit(app_dir, platform=args.platform)
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    if not steps:
        print("Nenhum campo disponível para cópia.")
        return 0

    print(f"=== Modo Copia-e-Cola Guiado ({args.platform}) ===")
    print("Controles: [Enter] próximo | [p] anterior | [q] sair\n")

    idx = 0
    total = len(steps)
    while 0 <= idx < total:
        step = steps[idx]
        try:
            tool = _write_clipboard(step.value)
        except RuntimeError as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1

        hint_str = f" ({step.hint})" if step.hint else ""
        preview = step.value.replace("\n", " | ")
        if len(preview) > 95:
            preview = preview[:92] + "..."
        print(f"[{idx + 1}/{total}] {step.label}{hint_str} -> COPIADO ({tool})")
        print(f"    {preview}")
        try:
            choice = input("    > ").strip().lower()
        except EOFError:
            break

        if choice == "q":
            break
        if choice == "p":
            idx = max(0, idx - 1)
        else:
            idx += 1

    print("Concluído.")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    root = find_repo_root()
    target_dir: Path | None = None

    if args.dir:
        target_dir = Path(args.dir).resolve()
        job_file = target_dir / "job.md"
        if not job_file.exists():
            print(f"Erro: job.md não encontrado em {target_dir}", file=sys.stderr)
            return 1
        job_text = job_file.read_text(encoding="utf-8")
    elif args.file:
        job_file = Path(args.file).resolve()
        if not job_file.exists():
            print(f"Erro: arquivo não encontrado: {job_file}", file=sys.stderr)
            return 1
        job_text = job_file.read_text(encoding="utf-8")
    else:
        print("1. Copie a descrição completa da vaga no navegador (Ctrl+C).")
        choice = input(
            "2. Pressione [Enter] para ler do clipboard (ou digite 'editor' para abrir seu editor): "
        ).strip().lower()
        if choice == "editor":
            import os
            import tempfile

            editor = os.environ.get("EDITOR") or shutil.which("nvim") or shutil.which("nano") or "vi"
            with tempfile.NamedTemporaryFile(suffix=".md", delete=False, mode="w", encoding="utf-8") as tf:
                tf.write("# Cole a descrição da vaga abaixo, salve e feche o editor\n\n")
                temp_path = Path(tf.name)
            try:
                subprocess.run([editor, str(temp_path)], check=False)
                job_text = temp_path.read_text(encoding="utf-8").strip()
            finally:
                temp_path.unlink(missing_ok=True)
        else:
            try:
                job_text = _read_clipboard()
            except RuntimeError as exc:
                print(f"Erro: {exc}", file=sys.stderr)
                return 1
        if not job_text:
            print("Erro: nenhuma descrição de vaga informada.", file=sys.stderr)
            return 1

    try:
        run_apply(
            root,
            job_text,
            provider=args.provider,
            model=args.model,
            platform=args.platform,
            export_tex=args.export_tex,
            app_dir=target_dir,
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

    p_ats = sub.add_parser("ats", help="Analisa cobertura de palavras-chave técnicas entre job.md, payload.yaml e o vault.")
    p_ats.add_argument("application_dir", help="Pasta da candidatura.")
    p_ats.set_defaults(func=cmd_ats)

    p_status = sub.add_parser("status", help="Lista candidaturas e gerencia status (draft, applied, interview, offer, rejected).")
    p_status.add_argument("--all", action="store_true", help="Inclui example-job na listagem.")
    p_status.set_defaults(func=cmd_status, action="list")
    status_sub = p_status.add_subparsers(dest="action")
    p_status_set = status_sub.add_parser("set", help="Atualiza o status de uma candidatura.")
    p_status_set.add_argument("folder", help="Nome ou caminho da pasta da candidatura.")
    p_status_set.add_argument("new_status", choices=list(VALID_STATUSES), help="Novo status.")
    p_status_set.set_defaults(func=cmd_status, action="set")

    p_form = sub.add_parser("form", help="Gera build/form-kit.json estruturado para Gupy, Workday, Greenhouse ou genérico.")
    p_form.add_argument("application_dir", help="Pasta da candidatura.")
    p_form.add_argument(
        "--platform",
        choices=list(PLATFORM_SUMMARY_LIMITS.keys()),
        default="gupy",
        help="Plataforma alvo (padrão: gupy).",
    )
    p_form.set_defaults(func=cmd_form)

    p_copy = sub.add_parser("copy", help="Modo copia-e-cola guiado: copia cada campo do formulário para o clipboard.")
    p_copy.add_argument("application_dir", help="Pasta da candidatura.")
    p_copy.add_argument(
        "--platform",
        choices=list(PLATFORM_SUMMARY_LIMITS.keys()),
        default="gupy",
        help="Plataforma alvo (padrão: gupy).",
    )
    p_copy.set_defaults(func=cmd_copy)

    p_apply = sub.add_parser(
        "apply",
        help="Fluxo único (BYOK): cole a vaga e gere pasta, payload.yaml, cv.pdf (1 página), ATS e form-kit.",
    )
    p_apply.add_argument("--file", help="Arquivo .md/.txt com a descrição da vaga (se omitido, lê do terminal).")
    p_apply.add_argument("--dir", help="Reutiliza uma pasta existente em applications/ contendo job.md.")
    p_apply.add_argument(
        "--provider",
        choices=["auto", "gemini", "openai"],
        default="auto",
        help="Provedor LLM (padrão: auto, detecta GEMINI_API_KEY ou OPENAI_API_KEY).",
    )
    p_apply.add_argument("--model", help="Modelo específico (ex: gemini-3.5-flash-lite ou gpt-4o-mini).")
    p_apply.add_argument(
        "--platform",
        choices=list(PLATFORM_SUMMARY_LIMITS.keys()),
        default="gupy",
        help="Plataforma para o form-kit (padrão: gupy).",
    )
    p_apply.add_argument("--export-tex", action="store_true", help="Exporta também cv.tex.")
    p_apply.set_defaults(func=cmd_apply)

    p_doc = sub.add_parser("doctor", help="Verifica ambiente (typst/pdflatex) e integridade dos YAMLs.")
    p_doc.set_defaults(func=cmd_doctor)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
