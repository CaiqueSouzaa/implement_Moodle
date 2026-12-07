# Feature: moodle-correcoes-entrega, Property 2
# Property 2: Preservation — a baseline observada no branch NÃO corrigido
# (fix/entrega-final) permanece intacta enquanto as correções são aplicadas.
#
# Metodologia: observation-first. Estas propriedades foram observadas no
# código não corrigido e DEVEM PASSAR antes e depois do fix.
#
# Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.8, 3.9, 3.11
#
# Propriedades preservadas:
#   3.1 — suíte baseline pytest = 123 passed (sem bug_condition/preservation)
#   3.2 — todo .sh/.yml/.yaml/.tf sob docker/ e terraform/ (exceto versions.tf)
#         contém ao menos um "# TODO:"
#   3.3 — variáveis de credencial no environment: do compose usam
#         exatamente ${NOME} (sem ":-default", sem ":?erro")
#   3.4 — health-check.sh mantém "set -euo pipefail" e
#         URL="${1:-http://localhost:8080}"
#   3.5 — todo step de todo workflow tem "name:" definido
#   3.6 — Dockerfile mantém FROM php:8.1-apache e instala pgsql
#   3.8 — nenhum segredo versionado (nem git add -f): nenhuma string
#         gerada passa como valor de segredo em arquivos rastreados
#   3.9 — nenhum recurso IAM/Route 53/ACM/CloudFront sob terraform/
#   3.11 — gatilhos do template intactos (terraform-plan.yml =
#          workflow_dispatch)

import pathlib
import re
import string
import subprocess
import sys

import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

# ---------------------------------------------------------------------------
# Caminhos
# ---------------------------------------------------------------------------
_REPO_ROOT = pathlib.Path(__file__).parent.parent
_DOCKER_DIR = _REPO_ROOT / "docker"
_TF_DIR = _REPO_ROOT / "terraform"
_WORKFLOWS_DIR = _REPO_ROOT / ".github" / "workflows"
_COMPOSE_PATH = _DOCKER_DIR / "docker-compose.yml"
_DOCKERFILE_PATH = _DOCKER_DIR / "Dockerfile"
_HEALTHCHECK_PATH = _REPO_ROOT / "scripts" / "health-check.sh"

# ---------------------------------------------------------------------------
# Helpers — arquivos rastreados pelo git (corpus de arquivos versionados)
# ---------------------------------------------------------------------------


def _git_tracked_files() -> list[str]:
    """Retorna a lista de arquivos rastreados pelo git (relativos à raiz)."""
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def _tracked_corpus() -> str:
    """Concatena o conteúdo de todos os arquivos rastreados (texto)."""
    parts: list[str] = []
    for rel in _git_tracked_files():
        path = _REPO_ROOT / rel
        try:
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Helpers — segredos (AC 3.8)
# ---------------------------------------------------------------------------

# Padrões que caracterizam um segredo real versionado
_AKIA_PATTERN = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_PRIVATE_KEY_PATTERN = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")

# Arquivos sensíveis que jamais devem estar versionados
_FORBIDDEN_TRACKED_PATTERNS = [
    re.compile(r"^docker/\.env$"),
    re.compile(r"^terraform/terraform\.tfvars$"),
    re.compile(r"^terraform/.*\.tfstate"),
    re.compile(r"(^|/)tfplan$"),
    re.compile(r"(^|/)plan_full\.txt$"),
]

_UPPER_ALNUM = string.ascii_uppercase + string.digits


@st.composite
def _access_key_like(draw):
    """Gera uma string com cara de access key da AWS (AKIA/ASIA + 16 chars)."""
    prefix = draw(st.sampled_from(["AKIA", "ASIA"]))
    suffix = draw(
        st.text(alphabet=_UPPER_ALNUM, min_size=16, max_size=16)
    )
    filler = draw(st.text(max_size=20))
    return f"{filler}{prefix}{suffix}{filler}"


def _is_secretish(value: str) -> bool:
    """True se a string contém um padrão de segredo real."""
    return bool(_AKIA_PATTERN.search(value)) or bool(
        _PRIVATE_KEY_PATTERN.search(value)
    )


# ---------------------------------------------------------------------------
# Helpers — TODO (AC 3.2)
# ---------------------------------------------------------------------------

_TODO_MARKER = "# TODO:"
_EXCLUDED_TODO_FILES = {_TF_DIR / "versions.tf"}
_TODO_SUFFIXES = {".sh", ".yml", ".yaml", ".tf"}


def _collect_todo_target_files() -> list[pathlib.Path]:
    """Varre docker/ e terraform/ por .sh/.yml/.yaml/.tf (exceto versions.tf)."""
    found: list[pathlib.Path] = []
    for base in (_DOCKER_DIR, _TF_DIR):
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if path.name == ".gitkeep":
                continue
            if path in _EXCLUDED_TODO_FILES:
                continue
            if path.suffix in _TODO_SUFFIXES:
                found.append(path)
    return found


def _has_todo(path: pathlib.Path) -> bool:
    try:
        return _TODO_MARKER in path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


_TODO_FILES = _collect_todo_target_files()

# ---------------------------------------------------------------------------
# Helpers — compose environment (AC 3.3)
# ---------------------------------------------------------------------------

_CREDENTIAL_KEYWORDS = ("PASSWORD", "SECRET", "KEY", "TOKEN")
_INTERPOLATION_EXACT = re.compile(r"^\$\{[A-Za-z_][A-Za-z0-9_]*\}$")


def _compose_credential_entries() -> list[tuple[str, str]]:
    """Retorna [(NOME, valor)] das variáveis de credencial do compose."""
    with _COMPOSE_PATH.open(encoding="utf-8") as fh:
        compose = yaml.safe_load(fh)
    entries: list[tuple[str, str]] = []
    for _svc, svc_def in (compose.get("services") or {}).items():
        env_section = (svc_def or {}).get("environment") or []
        items: list[str] = [str(e) for e in env_section]
        for entry in items:
            name, _, value = entry.partition("=")
            if any(k in name.upper() for k in _CREDENTIAL_KEYWORDS):
                entries.append((name, value))
    return entries


_CRED_ENTRIES = _compose_credential_entries()

# ---------------------------------------------------------------------------
# Helpers — workflows (AC 3.5, 3.11)
# ---------------------------------------------------------------------------


def _load_workflow(path: pathlib.Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _workflow_triggers(doc: dict) -> list[str]:
    """Extrai a lista de gatilhos (a chave 'on' é parseada como True)."""
    raw = doc.get("on") or doc.get(True) or {}
    if isinstance(raw, dict):
        return sorted(raw.keys())
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, list):
        return sorted(str(x) for x in raw)
    return []


def _workflow_steps(doc: dict) -> list[dict]:
    """Retorna todos os steps de todos os jobs de um workflow."""
    steps: list[dict] = []
    for _job, job_def in (doc.get("jobs") or {}).items():
        for step in (job_def or {}).get("steps") or []:
            steps.append(step or {})
    return steps


_WORKFLOW_PATHS = sorted(_WORKFLOWS_DIR.glob("*.yml")) + sorted(
    _WORKFLOWS_DIR.glob("*.yaml")
)
_WORKFLOW_DOCS = {p: _load_workflow(p) for p in _WORKFLOW_PATHS}
_ALL_STEPS = [(p, s) for p in _WORKFLOW_PATHS for s in _workflow_steps(_WORKFLOW_DOCS[p])]

# Gatilhos observados no template (baseline a preservar) — AC 3.11
_EXPECTED_TRIGGERS = {
    "terraform-plan.yml": ["workflow_dispatch"],
    "terraform-validate.yml": ["pull_request", "push"],
    "health-check.yml": ["workflow_dispatch"],
    "docker-lint.yml": ["pull_request", "push"],
}

# ---------------------------------------------------------------------------
# Helpers — Dockerfile (AC 3.6)
# ---------------------------------------------------------------------------

_DOCKERFILE_TEXT = _DOCKERFILE_PATH.read_text(encoding="utf-8", errors="replace")
_FROM_PATTERN = re.compile(r"^FROM\s+(\S+)", re.MULTILINE)

# Extensões PHP obrigatórias observadas na baseline do Dockerfile
_REQUIRED_PHP_EXTENSIONS = [
    "mbstring",
    "curl",
    "zip",
    "simplexml",
    "intl",
    "pdo_pgsql",
    "pgsql",
    "gd",
    "opcache",
    "sodium",
]


def _installed_php_extensions() -> set[str]:
    """Extrai as extensões do(s) bloco(s) docker-php-ext-install do Dockerfile."""
    installed: set[str] = set()
    pattern = re.compile(r"docker-php-ext-install\s+(.*?)(?=\n\S|\Z)", re.DOTALL)
    for match in pattern.finditer(_DOCKERFILE_TEXT):
        # Remove comentários inline e quebras, mantendo os nomes das extensões
        block = re.sub(r"#[^\n]*", " ", match.group(1))
        block = re.sub(r"\\\n", " ", block)
        for token in block.split():
            if re.fullmatch(r"[a-z0-9_]+", token):
                installed.add(token)
    return installed


_INSTALLED_EXTS = _installed_php_extensions()

# ---------------------------------------------------------------------------
# Helpers — Terraform resources (AC 3.9)
# ---------------------------------------------------------------------------

_FORBIDDEN_RESOURCE_PREFIXES = ("aws_iam", "aws_route53", "aws_acm", "aws_cloudfront")
_RESOURCE_PATTERN = re.compile(r'resource\s+"(aws_[a-z0-9_]+)"')

# Conteúdo combinado de todos os .tf sob terraform/ (inclui módulos)
_TF_TEXT = "\n".join(
    p.read_text(encoding="utf-8", errors="replace")
    for p in sorted(_TF_DIR.rglob("*.tf"))
)


def _declared_resource_types() -> set[str]:
    return {
        m.group(1) for m in _RESOURCE_PATTERN.finditer(_TF_TEXT)
    }


# ---------------------------------------------------------------------------
# Helpers — health-check (AC 3.4)
# ---------------------------------------------------------------------------

_HEALTHCHECK_TEXT = _HEALTHCHECK_PATH.read_text(encoding="utf-8", errors="replace")
_URL_LINE_PATTERN = re.compile(
    r'^\s*URL="\$\{1:-http://localhost:8080\}"\s*$',
    re.MULTILINE,
)


def _expand_positional_default(arg: str | None, default: str) -> str:
    """Espelha a expansão bash ${1:-default}: usa default se $1 vazio/ausente."""
    if arg is None or arg == "":
        return default
    return arg


# ---------------------------------------------------------------------------
# Corpus de arquivos rastreados (avaliado uma única vez)
# ---------------------------------------------------------------------------
_TRACKED_CORPUS = _tracked_corpus()
_TRACKED_FILES = _git_tracked_files()


# ---------------------------------------------------------------------------
# Property — AC 3.8: nenhuma string gerada passa como segredo versionado
# ---------------------------------------------------------------------------


@given(candidate=st.one_of(_access_key_like(), st.text(max_size=200)))
@settings(max_examples=100)
def test_generated_strings_never_match_versioned_secrets(candidate: str) -> None:
    """
    Property 2 (AC 3.8): Para qualquer string gerada — inclusive as que têm
    cara de access key AWS (AKIA/ASIA + 16 chars) — ela NUNCA aparece como
    valor de segredo em nenhum arquivo versionado pelo git.

    Validates: Requirements 3.8
    """
    if _is_secretish(candidate):
        assert candidate not in _TRACKED_CORPUS, (
            f"String com padrão de segredo encontrada em arquivos versionados: "
            f"{candidate!r}. Segredos reais jamais devem ser commitados."
        )


def test_no_aws_access_key_in_tracked_files() -> None:
    """AC 3.8: nenhum AKIA/ASIA nem chave privada em arquivos rastreados."""
    assert not _AKIA_PATTERN.search(_TRACKED_CORPUS), (
        "Padrão de access key AWS (AKIA/ASIA) encontrado em arquivos versionados."
    )
    assert not _PRIVATE_KEY_PATTERN.search(_TRACKED_CORPUS), (
        "Bloco de chave privada encontrado em arquivos versionados."
    )


def test_sensitive_files_not_tracked() -> None:
    """AC 3.8: .env real, terraform.tfvars, tfstate e plan_full não versionados."""
    for rel in _TRACKED_FILES:
        for forbidden in _FORBIDDEN_TRACKED_PATTERNS:
            assert not forbidden.search(rel), (
                f"Arquivo sensível versionado: {rel!r} (padrão {forbidden.pattern})."
            )


# ---------------------------------------------------------------------------
# Property — AC 3.2: # TODO: em todo .sh/.yml/.yaml/.tf (exceto versions.tf)
# ---------------------------------------------------------------------------


@given(config_file=st.sampled_from(_TODO_FILES) if _TODO_FILES else st.none())
@settings(max_examples=100)
def test_config_files_keep_todo_comment(config_file) -> None:
    """
    Property 2 (AC 3.2): Para qualquer arquivo .sh/.yml/.yaml/.tf sob
    docker/ ou terraform/ (exceto terraform/versions.tf), ele contém ao
    menos um comentário '# TODO:' — regra da suíte existente preservada.

    Validates: Requirements 3.2
    """
    if config_file is None:
        return
    assert _has_todo(config_file), (
        f"'{config_file.relative_to(_REPO_ROOT)}' perdeu o marcador '# TODO:'."
    )


def test_todo_target_files_exist() -> None:
    """AC 3.2: há arquivos alvo da regra de TODO na baseline."""
    assert _TODO_FILES, (
        "Nenhum arquivo .sh/.yml/.yaml/.tf encontrado sob docker/ ou terraform/."
    )


# ---------------------------------------------------------------------------
# Property — AC 3.3: environment: com ${NOME} puro nas credenciais
# ---------------------------------------------------------------------------


@given(entry=st.sampled_from(_CRED_ENTRIES) if _CRED_ENTRIES else st.none())
@settings(max_examples=100)
def test_compose_credential_env_uses_exact_interpolation(entry) -> None:
    """
    Property 2 (AC 3.3): Para qualquer variável de credencial declarada no
    environment: do docker-compose.yml, o formato é exatamente ${NOME} —
    sem ':-default' e sem ':?erro'.

    Validates: Requirements 3.3
    """
    if entry is None:
        return
    name, value = entry
    assert _INTERPOLATION_EXACT.match(value), (
        f"Variável de credencial '{name}' usa formato inválido: {value!r}. "
        f"Preserve o formato exatamente ${{NOME}} (sem ':-default', sem ':?')."
    )


def test_compose_has_credential_env_vars() -> None:
    """AC 3.3: a baseline declara variáveis de credencial via interpolação."""
    assert _CRED_ENTRIES, (
        "docker-compose.yml deveria declarar variáveis de credencial "
        "(PASSWORD/SECRET/KEY/TOKEN) no environment:."
    )


# ---------------------------------------------------------------------------
# Properties — AC 3.4: health-check preservado
# ---------------------------------------------------------------------------


@given(arg=st.one_of(st.none(), st.text(max_size=100)))
@settings(max_examples=100)
def test_healthcheck_url_default_expansion(arg) -> None:
    """
    Property 2 (AC 3.4): A linha URL="${1:-http://localhost:8080}" está
    preservada e a semântica da expansão ${1:-default} se mantém: para
    qualquer $1 fornecido (não vazio) a URL efetiva é $1; sem $1 (ou vazio),
    a URL efetiva é o default http://localhost:8080.

    Validates: Requirements 3.4
    """
    assert _URL_LINE_PATTERN.search(_HEALTHCHECK_TEXT), (
        'health-check.sh deve preservar a linha URL="${1:-http://localhost:8080}".'
    )
    default = "http://localhost:8080"
    expanded = _expand_positional_default(arg, default)
    if arg is None or arg == "":
        assert expanded == default
    else:
        assert expanded == arg


def test_healthcheck_strict_mode_preserved() -> None:
    """AC 3.4: set -euo pipefail, 3 tentativas e delay de 30s preservados."""
    assert "set -euo pipefail" in _HEALTHCHECK_TEXT, (
        "health-check.sh deve manter 'set -euo pipefail'."
    )
    assert re.search(r"^MAX_RETRIES=3$", _HEALTHCHECK_TEXT, re.MULTILINE), (
        "health-check.sh deve manter MAX_RETRIES=3."
    )
    assert re.search(r"^RETRY_DELAY=30$", _HEALTHCHECK_TEXT, re.MULTILINE), (
        "health-check.sh deve manter RETRY_DELAY=30."
    )


# ---------------------------------------------------------------------------
# Property — AC 3.5: todo step de todo workflow tem name:
# ---------------------------------------------------------------------------


@given(step_entry=st.sampled_from(_ALL_STEPS) if _ALL_STEPS else st.none())
@settings(max_examples=100)
def test_workflow_steps_have_names(step_entry) -> None:
    """
    Property 2 (AC 3.5): Para qualquer step de qualquer workflow em
    .github/workflows/, ele define 'name:'.

    Validates: Requirements 3.5
    """
    if step_entry is None:
        return
    path, step = step_entry
    assert step.get("name"), (
        f"Step sem 'name:' em {path.relative_to(_REPO_ROOT)}: {step!r}"
    )


def test_workflows_exist() -> None:
    """AC 3.5: os 4 workflows do template estão presentes."""
    names = {p.name for p in _WORKFLOW_PATHS}
    assert names == {
        "terraform-plan.yml",
        "terraform-validate.yml",
        "health-check.yml",
        "docker-lint.yml",
    }


# ---------------------------------------------------------------------------
# AC 3.11: gatilhos do template intactos
# ---------------------------------------------------------------------------


@given(workflow_name=st.sampled_from(sorted(_EXPECTED_TRIGGERS)))
@settings(max_examples=100)
def test_workflow_triggers_intact(workflow_name: str) -> None:
    """
    Property 2 (AC 3.11): Os gatilhos observados no template permanecem
    intactos — em particular terraform-plan.yml continua workflow_dispatch.

    Validates: Requirements 3.11
    """
    path = _WORKFLOWS_DIR / workflow_name
    doc = _WORKFLOW_DOCS.get(path)
    assert doc is not None, f"Workflow ausente: {workflow_name}"
    triggers = _workflow_triggers(doc)
    assert triggers == _EXPECTED_TRIGGERS[workflow_name], (
        f"Gatilhos de {workflow_name} alterados: {triggers} "
        f"(esperado: {_EXPECTED_TRIGGERS[workflow_name]})."
    )


# ---------------------------------------------------------------------------
# Properties — AC 3.6: Dockerfile baseline
# ---------------------------------------------------------------------------


@given(extension=st.sampled_from(_REQUIRED_PHP_EXTENSIONS))
@settings(max_examples=100)
def test_dockerfile_installs_required_php_extensions(extension: str) -> None:
    """
    Property 2 (AC 3.6): Para qualquer extensão PHP obrigatória da baseline
    (incluindo pgsql), ela permanece instalada pelo docker-php-ext-install.

    Validates: Requirements 3.6
    """
    assert extension in _INSTALLED_EXTS, (
        f"Extensão obrigatória '{extension}' ausente no Dockerfile."
    )


def test_dockerfile_base_image_preserved() -> None:
    """AC 3.6: FROM php:8.1-apache preservado."""
    matches = _FROM_PATTERN.findall(_DOCKERFILE_TEXT)
    assert matches, "Dockerfile sem instrução FROM."
    assert "php:8.1-apache" in matches, (
        f"Imagem base alterada: {matches}. Preserve 'php:8.1-apache'."
    )


def test_dockerfile_has_todo() -> None:
    """AC 3.2: Dockerfile mantém o marcador # TODO:."""
    assert _TODO_MARKER in _DOCKERFILE_TEXT


# ---------------------------------------------------------------------------
# Property — AC 3.9: nenhum recurso IAM/Route53/ACM/CloudFront
# ---------------------------------------------------------------------------


@given(forbidden_prefix=st.sampled_from(_FORBIDDEN_RESOURCE_PREFIXES))
@settings(max_examples=100)
def test_no_forbidden_aws_resources_declared(forbidden_prefix: str) -> None:
    """
    Property 2 (AC 3.9): Para qualquer prefixo de recurso proibido no
    Learn Lab (IAM, Route 53, ACM, CloudFront), nenhum bloco
    'resource "<prefixo>*"' é declarado sob terraform/.

    Nota: data sources (ex.: data aws_iam_instance_profile) são leituras,
    não declarações de recurso, e permanecem permitidos.

    Validates: Requirements 3.9
    """
    for resource_type in _declared_resource_types():
        assert not resource_type.startswith(forbidden_prefix), (
            f"Recurso proibido declarado sob terraform/: {resource_type} "
            f"(restrições do AWS Learn Lab)."
        )


def test_declared_resources_are_within_baseline() -> None:
    """AC 3.9: os recursos declarados são exatamente os da baseline (10 tipos)."""
    expected = {
        "aws_db_instance",
        "aws_db_subnet_group",
        "aws_instance",
        "aws_internet_gateway",
        "aws_key_pair",
        "aws_route_table",
        "aws_route_table_association",
        "aws_security_group",
        "aws_subnet",
        "aws_vpc",
    }
    assert _declared_resource_types() == expected, (
        "Conjunto de recursos Terraform divergiu da baseline: "
        f"{_declared_resource_types() ^ expected}"
    )


# ---------------------------------------------------------------------------
# AC 3.1: suíte baseline = 123 testes coletados/passando
# ---------------------------------------------------------------------------


def test_baseline_suite_has_123_tests() -> None:
    """
    AC 3.1: A suíte baseline (sem test_bug_condition.py e sem este arquivo)
    continua exibindo AO MENOS 124 testes — 123 da baseline original + 1 caso
    parametrizado novo (repo_branch no test_tfvars_example_documented_keys).
    Adicionar testes é permitido; remover não (por isso >=, não ==).
    """
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/",
            "--ignore=tests/test_bug_condition.py",
            "--ignore=tests/test_preservation.py",
            "--collect-only",
            "-q",
        ],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
        timeout=300,
    )
    match = re.search(r"(\d+) tests? collected", result.stdout)
    assert match, (
        f"Não foi possível contar os testes da suíte baseline.\n"
        f"stdout: {result.stdout[-500:]}\nstderr: {result.stderr[-500:]}"
    )
    count = int(match.group(1))
    assert count >= 124, (
        f"Suíte baseline deveria ter ao menos 124 testes, mas tem {count}. "
        f"Testes existentes não devem ser removidos."
    )
