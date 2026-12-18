# Career Vault (Career-as-Code)

Template compartilhável e **100% local (sem servidor)** para gerenciar sua trajetória profissional em YAML e gerar currículos sob medida de **exatamente 1 página** com **Typst** (compilação instantânea) e exportação opcional em **LaTeX (`.tex`)**.

Projetado para funcionar no modelo **BYOK (Bring Your Own Key)** com qualquer agente de IA compatível com `AGENTS.md` (Antigravity, Claude Code, Codex, Cursor, etc.), com regras estritas contra alucinação.

---

## Principais Recursos

- **Fonte única de verdade em YAML:** `profile.yaml`, `skills.yaml`, `experiences/*.yaml` e `projects/*.yaml`.
- **Compilação instantânea com Typst:** gera `cv.pdf` limpo e compatível com ATS em milissegundos.
- **Exportação opcional em LaTeX (`--export-tex`):** exporta `cv.tex` pronto para edição manual ou uso no Overleaf.
- **Validação automática (`scripts/build_cv.py`):**
  - Valida o schema do `payload.yaml` com **Pydantic**.
  - Bloqueia automaticamente qualquer skill marcada como `never_claim` em `skills.yaml`.
  - Bloqueia travessões (`—`) no resumo e bullets.
  - Exige **exatamente 1 página** no PDF final via `pypdf`.
- **Privacidade por padrão:** o `.gitignore` já bloqueia todos os seus arquivos pessoais (`profile.yaml`, `skills.yaml`, `experiences/*.yaml`, `projects/*.yaml` e `applications/*`), mantendo apenas o template e o exemplo anônimo.

---

## Estrutura do Repositório

```text
carrer-vault/
├── AGENTS.md                        # Regras de adaptação e anti-alucinação para o agente de IA
├── README.md                        # Este guia
├── pyproject.toml                   # Configuração Python (uv)
├── requirements.txt                 # Dependências Python (pip)
├── profile.example.yaml             # Exemplo de perfil (copie para profile.yaml)
├── skills.example.yaml              # Exemplo de habilidades (copie para skills.yaml)
├── experiences/
│   └── _template.yaml               # Modelo para suas experiências reais
├── projects/
│   └── _template.yaml               # Modelo para seus projetos reais
├── templates/
│   ├── base.typ.j2                  # Template Typst + Jinja2 (padrão)
│   └── base.tex.j2                  # Template LaTeX + Jinja2 (para --export-tex / --engine latex)
├── scripts/
│   └── build_cv.py                  # Validador Pydantic + compilador Typst/LaTeX + checagem de 1 página
└── applications/
    └── example-job/                 # Candidatura de exemplo anônima para testar o setup
        ├── job.md
        └── payload.yaml
```

Em cada candidatura real (`applications/<AAAA-MM>-<empresa>-<slug>/`), o fluxo gera:
- `job.md`: descrição da vaga (entrada).
- `payload.yaml`: dados selecionados e adaptados para a vaga.
- `cv.pdf`: currículo final de 1 página.
- `cv.tex`: *(opcional)* versão LaTeX exportada com `--export-tex`.
- `form-answers.md`: respostas e skills 100% alinhadas ao PDF para portais (Workday, Gupy, Greenhouse, LinkedIn).
- `gap-report.md`: lacunas reais da vaga, pontes técnicas para entrevista e alertas antes do envio.

---

## Pré-requisitos

1. **Python 3.11+** e **[uv](https://docs.astral.sh/uv/)** (recomendado) ou `pip`.
2. **[Typst](https://typst.app/)** instalado no `PATH`:
   - Linux / Nix: `nix profile install nixpkgs#typst` ou via gerenciador da sua distro
   - macOS: `brew install typst`
   - Windows: `winget install Typst.Typst`
3. *(Opcional)* **TeX Live (`pdflatex`)** apenas se quiser compilar PDFs diretamente com `--engine latex`.

---

## Quickstart (Como Começar)

### 1. Crie sua cópia privada
Clique em **"Use this template"** no GitHub e crie um repositório **privado** na sua conta, depois clone-o localmente:

```bash
git clone git@github.com:<seu-usuario>/<seu-repo>.git
cd <seu-repo>
```

### 2. Instale o comando `cv-vault` (uma única vez)
Para não precisar digitar `uv run` ou `pip` toda vez, instale a CLI em modo editável:

```bash
uv tool install --editable .
# ou com pip: pip install -e .
```

Teste o ambiente com o exemplo anônimo:
```bash
cv-vault build applications/example-job
```

Se tudo estiver certo, você verá:
```text
OK: .../applications/example-job/cv.pdf gerado com sucesso (1 página, engine=typst, idioma=pt).
```

*(Opcional) Se quiser atalhos ainda mais curtos no seu `~/.bashrc` ou `~/.zshrc`:*
```bash
alias cva="cv-vault apply"
alias cvc="cv-vault copy"
alias cvs="cv-vault status"
```

### 3. Preencha seu Vault pessoal
Copie os arquivos de exemplo e preencha **apenas com fatos reais e verificáveis**:

```bash
cp profile.example.yaml profile.yaml
cp skills.example.yaml skills.yaml
```

Depois crie seus arquivos em `experiences/<slug>.yaml` e `projects/<slug>.yaml` usando `_template.yaml` como base.

> **Dica:** se você estiver usando este repositório como cópia **privada** para versionar seus próprios dados, remova a seção `# Dados pessoais do vault` do `.gitignore`.

### 4. Gere currículos para vagas reais
Crie uma pasta em `applications/<AAAA-MM>-<empresa>-<slug>/` com o arquivo `job.md` (descrição da vaga) e peça ao seu agente de IA (lendo `AGENTS.md`) para gerar `payload.yaml`, compilar o `cv.pdf` e criar `form-answers.md` e `gap-report.md`.

---

## Comandos Úteis (`cv-vault` CLI)

```bash
# Fluxo rápido em 1 comando (BYOK: copie .env.example para .env com GEMINI_API_KEY ou OPENAI_API_KEY)
cv-vault apply                           # Copie a vaga -> Enter -> gera pasta, payload.yaml, cv.pdf, ATS e form-kit
cv-vault apply --provider openai         # Força uso da OpenAI (ou --provider gemini)

# 1. Wizard interativo para criar profile.yaml e skills.yaml sem editar YAML na mão
cv-vault init

# 2. Importar projetos direto do GitHub (gera rascunhos em projects/*.yaml)
cv-vault import github owner/repo1 https://github.com/owner/repo2

# 3. Extrair texto de um CV antigo ou PDF do LinkedIn para rascunho (.tmp/imported_cv.txt)
cv-vault import pdf caminho/para/linkedin.pdf

# 4. Criar pasta de candidatura já puxando a vaga da área de transferência
cv-vault new empresa estagio-dados --clipboard

# 5. Compilar PDF de 1 página com Typst (padrão)
cv-vault build applications/<pasta>

# 6. Compilar PDF com Typst + exportar cv.tex + validar IDs contra o vault local
cv-vault build applications/<pasta> --export-tex --strict-vault

# 7. Analisar aderência ATS (palavras-chave da vaga vs. CV e Vault)
cv-vault ats applications/<pasta>

# 8. Acompanhar status de todas as candidaturas
cv-vault status
cv-vault status set <pasta> applied   # draft | applied | interview | offer | rejected

# 9. Gerar kit de preenchimento para Gupy/Workday/Greenhouse e copiar campo por campo
cv-vault form applications/<pasta> --platform gupy
cv-vault copy applications/<pasta> --platform gupy

# 10. Verificar ambiente (typst/pdflatex) e integridade de todos os YAMLs
cv-vault doctor
```

*(O comando legado `uv run scripts/build_cv.py applications/<pasta>` continua funcionando como wrapper de `cv-vault build`.)*

---

## Licença

O template de currículo base é adaptado de [devcelio/resume-template](https://github.com/devcelio/resume-template) (Apache 2.0).
