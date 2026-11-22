"""
Property-based and example-based tests for docs/architecture-design.md and
docs/deploy-runbook.md.

Feature: moodle-docker-aws-challenge, Property 7

- Property 7 (documentacao sem pendencias):
  - Zero ocorrencias de ``<!-- TODO:`` no architecture-design.md (R5.1).
  - O conjunto de cabecalhos (nivel >= 2) do
    docs/architecture-design-template.md esta contido no conjunto de
    cabecalhos do docs/architecture-design.md (R5.2).
  - Todo caminho relativo citado no runbook resolve para um arquivo ou
    diretorio existente no repositorio (R5.5) — code fences e URLs sao
    excluidos da extracao.
  - O runbook menciona ``aws configure``, ``terraform init``, ``terraform
    plan``, ``terraform apply``, ``terraform destroy`` e ``health-check.sh``
    ao menos uma vez cada (R5.8).
  - Um diagrama Mermaid (fence ``mermaid``) existe no architecture-design.md
    (R5.3).

Hypothesis generators: strings arbitraries injetadas como caminhos falsos
jamais sao aceitas como existentes pelo resolvedor; injecoes arbitraries de
``<!-- TODO:`` sao sempre detectadas pelo contador.
"""

import re
from functools import lru_cache
from pathlib import Path

from hypothesis import assume, given, settings
from hypothesis import strategies as st

# Feature: moodle-docker-aws-challenge, Property 7

_REPO_ROOT = Path(__file__).parent.parent
_DESIGN_PATH = _REPO_ROOT / "docs" / "architecture-design.md"
_TEMPLATE_PATH = _REPO_ROOT / "docs" / "architecture-design-template.md"
_RUNBOOK_PATH = _REPO_ROOT / "docs" / "deploy-runbook.md"

# Bloco de pendencia do template: <!-- TODO: ... -->
_TODO_PATTERN = "<!-- TODO:"

# Cabecalho markdown: "#...# titulo" (nivel >= 1)
_HEADER_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)

# URL http/https (removida antes da extracao de caminhos)
_URL_RE = re.compile(r"https?://\S+")

# Fence de codigo: ```...``` (removido antes da extracao de caminhos)
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)

# Token caminho-like: inicia com letra, sem espacos, ao menos um "/"
_PATH_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-/])[A-Za-z][A-Za-z0-9_.\-]*(?:/[A-Za-z0-9_.\-]+)+/?"
)

# Linha de cabecalho markdown (removida na extracao de caminhos do runbook:
# titulos como "Deploy/Destroy" nao sao caminhos).
_HEADING_LINE_RE = re.compile(r"^#{1,6}\s+.*$", re.MULTILINE)

# CIDR / IPv4 (iniciam com digito, ja excluidos pelo regex acima, mas a
# defensiva permanece para tokens como 0.0.0.0/0 caso o regex mude).
_CIDR_RE = re.compile(r"^\d+\.\d+\.\d+\.\d+/\d+$")

# Nomes de dispositivo reservados do Windows (Path("docs/NUL").exists() e
# True em Windows — nao podem ser usados como nomes falsos no gerador).
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

# Comandos obrigatorios do fluxo, no texto bruto do runbook.
_TERRAFORM_COMMAND_RE = {
    "init": re.compile(r"terraform(\s+-chdir=\S+)?\s+init\b"),
    "plan": re.compile(r"terraform(\s+-chdir=\S+)?\s+plan\b"),
    "apply": re.compile(r"terraform(\s+-chdir=\S+)?\s+apply\b"),
    "destroy": re.compile(r"terraform(\s+-chdir=\S+)?\s+destroy\b"),
}

# Artefatos locais (gitignored) citados no runbook: resolvem via
# contraparte versionada (.example).
_LOCAL_ARTIFACT_COUNTERPART = {
    "terraform/terraform.tfvars": "terraform/terraform.tfvars.example",
}

# Diretorios/arquivos fora do repositorio versionado
_EXCLUDED_DIR_NAMES = {
    ".git",
    ".terraform",
    ".hypothesis",
    ".pytest_cache",
    "__pycache__",
}


# ---------------------------------------------------------------------------
# Carregamento e helpers
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def design_text() -> str:
    """Conteudo bruto do docs/architecture-design.md."""
    return _DESIGN_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def template_text() -> str:
    """Conteudo bruto do docs/architecture-design-template.md."""
    return _TEMPLATE_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def runbook_text() -> str:
    """Conteudo bruto do docs/deploy-runbook.md."""
    return _RUNBOOK_PATH.read_text(encoding="utf-8")


def count_todo_blocks(text: str) -> int:
    """Contador puro de blocos de pendencia ``<!-- TODO:``."""
    return text.count(_TODO_PATTERN)


def extract_headers(text: str, min_level: int = 2) -> set:
    """Conjunto de cabecalhos ``nivel + titulo`` com nivel >= min_level."""
    headers = set()
    for match in _HEADER_RE.finditer(text):
        level = len(match.group(1))
        if level >= min_level:
            headers.add(f"{match.group(1)} {match.group(2)}")
    return headers


def strip_code_fences_and_urls(text: str) -> str:
    """Texto sem fences de codigo, URLs e linhas de cabecalho (extracao de
    caminhos: titulos como 'Deploy/Destroy' nao sao caminhos)."""
    text = _FENCE_RE.sub(" ", text)
    text = _URL_RE.sub(" ", text)
    text = _HEADING_LINE_RE.sub(" ", text)
    return text


def is_repo_path_candidate(token: str) -> bool:
    """
    Filtro de sanidade: o token parece um caminho do repositorio — o
    primeiro segmento precisa ser um diretorio real na raiz do repo (ex.:
    ``terraform/``, ``docs/``, ``scripts/``, ``docker/``). Descarta
    fragmentos de prosa como ``key/secret`` ou ``falhar/timeout``.
    """
    if _CIDR_RE.match(token):
        return False
    first_segment = token.split("/")[0]
    return (_REPO_ROOT / first_segment).is_dir()


def extract_runbook_paths(text: str) -> list:
    """Candidatos a caminho relativo citados no runbook (sem fences/URLs)."""
    cleaned = strip_code_fences_and_urls(text)
    tokens = _PATH_TOKEN_RE.findall(cleaned)
    seen = []
    for token in tokens:
        token = token.rstrip("/")
        if token and is_repo_path_candidate(token) and token not in seen:
            seen.append(token)
    return seen


def path_resolves(token: str) -> bool:
    """
    Verificador puro: True se o caminho citado resolve para arquivo ou
    diretorio existente no repositorio (ou e artefato local cuja contraparte
    versionada existe).
    """
    if token in _LOCAL_ARTIFACT_COUNTERPART:
        counterpart = _LOCAL_ARTIFACT_COUNTERPART[token]
        return (_REPO_ROOT / counterpart).exists()
    if (_REPO_ROOT / token).exists():
        return True
    # Caminho relativo ao diretorio do proprio runbook (docs/).
    return (_REPO_ROOT / "docs" / token).exists()


@lru_cache(maxsize=1)
def repo_relative_files() -> set:
    """Conjunto de caminhos relativos (posix) dos arquivos do repositorio."""
    paths = set()
    for path in _REPO_ROOT.rglob("*"):
        if path.is_file() and not any(
            part in _EXCLUDED_DIR_NAMES for part in path.parts
        ):
            paths.add(path.relative_to(_REPO_ROOT).as_posix())
    return paths


@lru_cache(maxsize=1)
def repo_entry_names() -> set:
    """Nomes (basenames) de todas as entradas existentes (arquivos e
    diretorios) — usado para excluir falsos positivos do gerador."""
    names = set()
    for path in _REPO_ROOT.rglob("*"):
        if not any(part in _EXCLUDED_DIR_NAMES for part in path.parts):
            names.add(path.name)
    return names


# ---------------------------------------------------------------------------
# Property 7: Documentacao sem pendencias
# Feature: moodle-docker-aws-challenge, Property 7
# Validates: Requirements 5.1-5.5, 5.8
# ---------------------------------------------------------------------------


@given(
    prefix=st.text(min_size=0, max_size=32),
    suffix=st.text(min_size=0, max_size=32),
)
@settings(max_examples=100, deadline=None)
def test_property7_todo_injection_always_detected(prefix, suffix):
    """
    Property 7 (gerador Hypothesis): qualquer injecao de ``<!-- TODO: ... -->``
    no corpo do documento e sempre detectada pelo contador — nao existe
    payload que escape a verificacao.
    """
    assume(_TODO_PATTERN not in prefix and _TODO_PATTERN not in suffix)
    original = design_text()
    forged = f"{prefix}<!-- TODO: {suffix} -->{suffix}"
    injected = original + "\n" + forged
    assert count_todo_blocks(injected) == count_todo_blocks(original) + 1, (
        "Counter failed to detect an injected '<!-- TODO:' block."
    )
    # E o documento real permanece com zero pendencias apos a interpolacao.
    assert count_todo_blocks(original) == 0


def test_property7_design_has_zero_todo_blocks():
    """Property 7 (exemplo, R5.1): zero ocorrencias de ``<!-- TODO:`` no
    docs/architecture-design.md."""
    assert count_todo_blocks(design_text()) == 0, (
        "docs/architecture-design.md still contains '<!-- TODO:' blocks."
    )


@given(header=st.sampled_from(sorted(extract_headers(template_text()))))
@settings(max_examples=100, deadline=None)
def test_property7_template_headers_in_design(header):
    """
    Property 7 (R5.2): qualquer cabecalho (nivel >= 2) do template aparece
    no docs/architecture-design.md — nenhuma secao obrigatoria foi removida.
    """
    assert header in extract_headers(design_text()), (
        f"Template header missing from architecture-design.md: {header!r}."
    )


def test_property7_header_sets_contained():
    """Property 7 (exemplo, R5.2): o conjunto de cabecalhos do template
    (nivel >= 2) esta contido no conjunto do documento final."""
    template_headers = extract_headers(template_text())
    design_headers = extract_headers(design_text())
    assert template_headers, "Template has no level>=2 headers to compare."
    missing = template_headers - design_headers
    assert not missing, (
        f"Headers from the template missing in architecture-design.md: "
        f"{sorted(missing)}."
    )


@given(token=st.sampled_from(extract_runbook_paths(runbook_text())))
@settings(max_examples=100, deadline=None)
def test_property7_every_runbook_path_resolves(token):
    """
    Property 7 (R5.5): qualquer caminho relativo citado no runbook resolve
    para arquivo ou diretorio existente no repositorio.
    """
    assert path_resolves(token), (
        f"Path cited in docs/deploy-runbook.md does not resolve: {token!r}."
    )


def test_property7_runbook_has_extractable_paths():
    """Property 7 (exemplo): a extracao encontra caminhos no runbook (o
    teste de resolucao ficaria vazio de outra forma)."""
    tokens = extract_runbook_paths(runbook_text())
    assert tokens, "No repo-relative paths extracted from the runbook."
    for token in tokens:
        assert path_resolves(token), (
            f"Path cited in docs/deploy-runbook.md does not resolve: "
            f"{token!r}."
        )


@given(command=st.sampled_from(["aws configure", "health-check.sh"]))
@settings(max_examples=100, deadline=None)
def test_property7_cli_commands_mentioned(command):
    """Property 7 (R5.8): ``aws configure`` e ``health-check.sh`` aparecem
    ao menos uma vez no runbook."""
    assert command in runbook_text(), (
        f"Command {command!r} is not mentioned in docs/deploy-runbook.md."
    )


@given(command=st.sampled_from(sorted(_TERRAFORM_COMMAND_RE)))
@settings(max_examples=100, deadline=None)
def test_property7_terraform_commands_mentioned(command):
    """
    Property 7 (R5.8): cada estagio Terraform (init, plan, apply, destroy)
    aparece ao menos uma vez no runbook — com ou sem ``-chdir=``.
    """
    pattern = _TERRAFORM_COMMAND_RE[command]
    assert pattern.search(runbook_text()) is not None, (
        f"Terraform command 'terraform {command}' is not mentioned in "
        f"docs/deploy-runbook.md."
    )


@given(
    command=st.sampled_from(sorted(_TERRAFORM_COMMAND_RE)),
    chdir=st.sampled_from(["", " ", "-chdir=terraform "]),
)
@settings(max_examples=100, deadline=None)
def test_property7_terraform_command_detector_is_sound(command, chdir):
    """
    Property 7 (gerador Hypothesis): o detector reconhece ``terraform
    [<chdir>] <cmd>`` em qualquer variacao — nenhum uso real do runbook
    escapa a verificacao.
    """
    forged = f"terraform {chdir}{command}\n"
    pattern = _TERRAFORM_COMMAND_RE[command]
    assert pattern.search(forged) is not None, (
        f"Detector failed to match 'terraform {chdir}{command}'."
    )


def test_property7_mermaid_diagram_present():
    """Property 7 (exemplo, R5.3): um diagrama Mermaid (fence ``mermaid``)
    existe no docs/architecture-design.md."""
    assert "```mermaid" in design_text(), (
        "docs/architecture-design.md must contain a '```mermaid' fenced "
        "diagram."
    )


@given(
    fake_name=st.from_regex(
        r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,47}", fullmatch=True
    ),
)
@settings(max_examples=100, deadline=None)
def test_property7_fake_paths_never_resolve(fake_name):
    """
    Property 7 (gerador Hypothesis): strings arbitrarias inseridas como
    caminhos falsos sob ``docs/`` jamais sao aceitas pelo resolvedor como
    existentes — o verificador nao tem falsos positivos.
    """
    # Exclui nomes de dispositivos reservados do Windows (docs/NUL "existe").
    assume(fake_name.upper() not in _WINDOWS_RESERVED)
    # Exclui o proprio nome de qualquer entrada existente (arquivo OU
    # diretorio) do repositorio.
    assume(fake_name not in repo_entry_names())
    fake = f"docs/{fake_name}"
    assume(fake not in repo_relative_files())
    assert not path_resolves(fake), (
        f"Resolver wrongly accepted a fake path as existing: {fake!r}."
    )


def test_property7_docs_exist():
    """Property 7 (exemplo): os tres documentos analisados existem."""
    assert _DESIGN_PATH.is_file()
    assert _TEMPLATE_PATH.is_file()
    assert _RUNBOOK_PATH.is_file()
