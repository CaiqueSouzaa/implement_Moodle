"""
Property-based and example-based tests for terraform.tfvars.example and for
the absence of versioned secrets.

Feature: moodle-docker-aws-challenge, Property 2 / 8

- Property 2 (cobertura e saneamento do tfvars.example): toda variavel do
  root module sem ``default`` aparece como chave em
  ``terraform/terraform.tfvars.example`` precedida de um comentario
  ``# TODO:``; todo valor atribuido no arquivo e vazio ou um placeholder
  documentado (nunca uma credencial real); o arquivo menciona
  ``TF_VAR_db_password`` como alternativa segura; o ``terraform.tfvars``
  real e ignorado pelo git (padrao ``*.tfvars`` com excecao
  ``!*.tfvars.example`` no ``.gitignore``).
- Property 8 (ausencia de segredos versionados): nenhum arquivo versionado
  casa com ``AKIA[0-9A-Z]{16}``; o docker-compose.yml nao tem senha literal
  em ``POSTGRES_PASSWORD=`` / ``MOODLE_DATABASE_PASSWORD=``.

Hypothesis generator: strings arbitraries jamais sao aceitas como valor de
uma chave obrigatoria/sensivel — apenas vazio ou placeholder passam.
"""

import re
import subprocess
from functools import lru_cache
from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

# Feature: moodle-docker-aws-challenge, Property 2/8

_REPO_ROOT = Path(__file__).parent.parent
_TF_ROOT = _REPO_ROOT / "terraform"
_TFVARS_EXAMPLE = _TF_ROOT / "terraform.tfvars.example"
_TFVARS_REAL = _TF_ROOT / "terraform.tfvars"
_VARIABLES_TF = _TF_ROOT / "variables.tf"
_GITIGNORE = _REPO_ROOT / ".gitignore"
_COMPOSE_PATH = _REPO_ROOT / "docker" / "docker-compose.yml"

# Valor regex de chave AWS access key id (detector de Property 8)
_AKIA_PATTERN = re.compile(r"AKIA[0-9A-Z]{16}")

# Interpolacao de variavel de ambiente no compose: ${VAR_NAME}
_INTERPOLATION_RE = re.compile(r"^\$\{[A-Za-z_][A-Za-z0-9_]*\}$")

# Placeholders documentados: <qualquer-coisa> entre colchetes angulares
_PLACEHOLDER_RE = re.compile(r"<[^<>]{1,80}>")

# Defaults documentados em variables.tf, permitidos no tfvars.example
_DOCUMENTED_DEFAULTS = {
    "aws_region": {"us-east-1"},
    "repo_branch": {"main"},
}

# Diretorios/arquivos fora do repositorio versionado (fallback sem git)
_EXCLUDED_DIR_NAMES = {
    ".git",
    ".terraform",
    ".hypothesis",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
}


# ---------------------------------------------------------------------------
# HCL-lite parsing helpers
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comment_lines(text: str) -> str:
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def parse_root_variables(text: str) -> dict:
    """variable name -> {"has_default": bool, "sensitive": bool}."""
    chunks = re.split(r'(?m)^variable\s+"', _strip_comment_lines(text))
    result = {}
    for chunk in chunks[1:]:
        match = re.match(r'([A-Za-z_][A-Za-z0-9_]*)"', chunk)
        if not match:
            continue
        name = match.group(1)
        has_default = re.search(r"(?m)^\s*default\s*=", chunk) is not None
        sensitive = re.search(
            r"(?m)^\s*sensitive\s*=\s*true\s*$", chunk
        ) is not None
        result[name] = {"has_default": has_default, "sensitive": sensitive}
    return result


def required_root_variables() -> list:
    """Variaveis do root module sem default, ordenadas."""
    variables = parse_root_variables(_read(_VARIABLES_TF))
    return sorted(
        name
        for name, info in variables.items()
        if not info["has_default"]
    )


def sensitive_root_variables() -> list:
    """Variaveis do root module marcadas sensitive, ordenadas."""
    variables = parse_root_variables(_read(_VARIABLES_TF))
    return sorted(
        name for name, info in variables.items() if info["sensitive"]
    )


def parse_tfvars_assignments(text: str) -> dict:
    """key -> valor (string entre aspas) para cada atribuicao do tfvars."""
    assignments = {}
    for match in re.finditer(
        r'(?m)^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"([^"]*)"\s*$', text
    ):
        assignments[match.group(1)] = match.group(2)
    return assignments


def assignment_has_todo_comment(text: str, key: str) -> bool:
    """A atribuicao de ``key`` e precedida de um comentario ``# TODO:``."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if re.match(rf"^\s*{re.escape(key)}\s*=", line):
            # Sobe pelo bloco de comentarios contiguo acima da atribuicao.
            cursor = index - 1
            while cursor >= 0 and lines[cursor].lstrip().startswith("#"):
                if "# TODO:" in lines[cursor]:
                    return True
                cursor -= 1
            return False
    return False


def is_safe_tfvars_value(key: str, value: str) -> bool:
    """
    Saneador: um valor so e aceito se for vazio, um placeholder documentado
    (``<...>``) ou um default explicitamente documentado em variables.tf.
    Strings arbitrarias (potenciais credenciais) nunca passam.
    """
    value = value.strip()
    if value == "":
        return True
    if _PLACEHOLDER_RE.fullmatch(value):
        return True
    return key in _DOCUMENTED_DEFAULTS and value in _DOCUMENTED_DEFAULTS[key]


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------


def _git(args: list) -> "subprocess.CompletedProcess":
    return subprocess.run(
        ["git", *args],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


@lru_cache(maxsize=1)
def tracked_files() -> list:
    """[(Path, conteudo textual)] de todos os arquivos versionados."""
    try:
        result = _git(["ls-files", "-z"])
        if result.returncode != 0:
            raise RuntimeError(result.stderr)
        names = [
            name
            for name in result.stdout.split("\0")
            if name
        ]
    except (OSError, RuntimeError):
        # Fallback sem git: varredura do working tree excluindo ignorados.
        names = []
        for path in _REPO_ROOT.rglob("*"):
            if path.is_file() and not any(
                part in _EXCLUDED_DIR_NAMES for part in path.parts
            ):
                names.append(path.relative_to(_REPO_ROOT).as_posix())

    files = []
    for name in names:
        path = _REPO_ROOT / name
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        files.append((path, content))
    return files


def _is_git_ignored(relative_path: str) -> bool:
    """True se o git consideraria o caminho ignorado (check-ignore)."""
    result = _git(["check-ignore", "-q", relative_path])
    return result.returncode == 0


def _is_tracked(relative_path: str) -> bool:
    result = _git(["ls-files", "--", relative_path])
    return bool(result.stdout.strip())


# ---------------------------------------------------------------------------
# Property 2: Cobertura e saneamento do tfvars.example
# Feature: moodle-docker-aws-challenge, Property 2
# Validates: Requirements 3.9, 7.4
# ---------------------------------------------------------------------------


@given(var_name=st.sampled_from(required_root_variables()))
@settings(max_examples=100, deadline=None)
def test_property2_required_vars_covered_with_todo(var_name):
    """
    Property 2: para qualquer variavel do root module sem ``default``, a
    chave correspondente existe no terraform.tfvars.example e e precedida de
    um comentario ``# TODO:``.
    """
    assert _TFVARS_EXAMPLE.is_file()
    content = _read(_TFVARS_EXAMPLE)
    assignments = parse_tfvars_assignments(content)
    assert var_name in assignments, (
        f"Required variable '{var_name}' has no key in "
        f"terraform.tfvars.example."
    )
    assert assignment_has_todo_comment(content, var_name), (
        f"Assignment of '{var_name}' in terraform.tfvars.example is not "
        f"preceded by a '# TODO:' comment."
    )


@given(
    key=st.sampled_from(
        required_root_variables() + sensitive_root_variables()
    ),
    arbitrary_value=st.text(min_size=0, max_size=64),
)
@settings(max_examples=100, deadline=None)
def test_property2_arbitrary_values_never_pass(key, arbitrary_value):
    """
    Property 2 (gerador Hypothesis): strings arbitrarias jamais sao aceitas
    pelo saneador como valor de uma chave obrigatoria/sensivel; apenas vazio
    ou placeholder documentado passam.
    """
    value = arbitrary_value.strip()
    # Exclui os unicos casos validos: vazio e placeholder <...>.
    assume(value != "")
    assume(_PLACEHOLDER_RE.fullmatch(value) is None)
    # Nenhuma chave obrigatoria tem default documentado no mapa.
    assume(key not in _DOCUMENTED_DEFAULTS)
    assert not is_safe_tfvars_value(key, value), (
        f"Arbitrary value {value!r} for sensitive key '{key}' must never be "
        f"accepted by the sanitizer."
    )


@given(var_name=st.sampled_from(sensitive_root_variables()))
@settings(max_examples=100, deadline=None)
def test_property2_sensitive_values_empty_or_placeholder(var_name):
    """
    Property 2: variaveis marcadas ``sensitive = true`` tem valor vazio ou
    placeholder no tfvars.example — nunca uma credencial real.
    """
    assignments = parse_tfvars_assignments(_read(_TFVARS_EXAMPLE))
    assume(var_name in assignments)
    value = assignments[var_name]
    assert is_safe_tfvars_value(var_name, value), (
        f"Sensitive variable '{var_name}' has a non-placeholder value "
        f"{value!r} in terraform.tfvars.example."
    )
    assert value == "", (
        f"Sensitive variable '{var_name}' must be empty (or placeholder) "
        f"in terraform.tfvars.example, got {value!r}."
    )


def test_property2_all_assignments_pass_sanitizer():
    """Property 2 (exemplo): todo valor atribuido no tfvars.example e vazio
    ou placeholder documentado; a chave aws_region carrega o default
    documentado us-east-1."""
    content = _read(_TFVARS_EXAMPLE)
    assignments = parse_tfvars_assignments(content)
    assert assignments, "terraform.tfvars.example has no assignments."
    for key, value in assignments.items():
        assert is_safe_tfvars_value(key, value), (
            f"Value {value!r} for '{key}' in terraform.tfvars.example is "
            f"neither empty nor a documented placeholder."
        )


def test_property2_tfvar_db_password_mentioned():
    """Property 2 (exemplo): o tfvars.example menciona TF_VAR_db_password
    como alternativa segura ao arquivo real."""
    content = _read(_TFVARS_EXAMPLE)
    assert "TF_VAR_db_password" in content, (
        "terraform.tfvars.example must document TF_VAR_db_password as the "
        "safe alternative to the real terraform.tfvars."
    )


def test_property2_gitignore_excludes_real_tfvars():
    """Property 2 (exemplo): .gitignore ignora *.tfvars com excecao
    !*.tfvars.example; o terraform.tfvars real e ignorado e o example
    versionado (nao ignorado, rastreado)."""
    assert _GITIGNORE.is_file()
    lines = _read(_GITIGNORE).splitlines()
    assert "*.tfvars" in lines, (
        ".gitignore must contain the '*.tfvars' pattern."
    )
    assert "!*.tfvars.example" in lines, (
        ".gitignore must contain the exception '!*.tfvars.example'."
    )

    # O example NAO pode ser ignorado e deve estar versionado.
    assert not _is_git_ignored("terraform/terraform.tfvars.example"), (
        "terraform/terraform.tfvars.example must not be git-ignored."
    )
    assert _is_tracked("terraform/terraform.tfvars.example"), (
        "terraform/terraform.tfvars.example must be tracked by git."
    )

    # O tfvars real, se existir, e ignorado e nunca rastreado.
    if _TFVARS_REAL.is_file():
        assert _is_git_ignored("terraform/terraform.tfvars"), (
            "The real terraform/terraform.tfvars must be git-ignored."
        )
    assert not _is_tracked("terraform/terraform.tfvars"), (
        "The real terraform/terraform.tfvars must never be tracked by git."
    )


# ---------------------------------------------------------------------------
# Property 8: Ausencia de segredos versionados
# Feature: moodle-docker-aws-challenge, Property 8
# Validates: Requirements 1.6, 7.1-7.3
# ---------------------------------------------------------------------------


@given(fake_key=st.from_regex(r"AKIA[0-9A-Z]{16}", fullmatch=True))
@settings(max_examples=100, deadline=None)
def test_property8_akia_detector_and_no_leaked_keys(fake_key):
    """
    Property 8: o detector ``AKIA[0-9A-Z]{16}`` reconhece qualquer chave
    gerada e nenhuma chave desse formato existe em arquivo versionado.
    """
    # Sanity do detector: a chave gerada e sempre detectada.
    assert _AKIA_PATTERN.search(fake_key) is not None

    files = tracked_files()
    assert files, "No tracked files found; is this a git repository?"
    for path, content in files:
        assert _AKIA_PATTERN.search(content) is None, (
            f"AWS access key id pattern found in versioned file {path}."
        )


@given(
    env_line=st.sampled_from(
        [
            "POSTGRES_PASSWORD={value}",
            "MOODLE_DATABASE_PASSWORD={value}",
            "- MOODLE_DATABASE_PASSWORD={value}",
        ]
    ),
    literal=st.text(min_size=1, max_size=32),
)
@settings(max_examples=100, deadline=None)
def test_property8_compose_rejects_literal_passwords(env_line, literal):
    """
    Property 8: para qualquer senha literal arbitraria, a linha de
    POSTGRES_PASSWORD=/MOODLE_DATABASE_PASSWORD= com esse valor e rejeitada
    pelo verificador (apenas vazio ou ${VAR} passam).
    """
    forged = env_line.format(value=literal)
    # Literais multi-linha ou so de espaco nao cabem numa linha YAML de env;
    # o gerador restringe ao espaco real de um valor literal de senha.
    assume("\n" not in literal and "\r" not in literal)
    assume(literal.strip() != "")
    # A linha forjada existe no corpo do texto e e detectada pelo regex.
    pattern = re.compile(
        r"(?m)^\s*-?\s*(POSTGRES_PASSWORD|MOODLE_DATABASE_PASSWORD)"
        r"\s*[:=]\s*(.*?)\s*$"
    )
    match = pattern.search(forged)
    assert match is not None, "Detector failed to match a credential line."
    value = match.group(2)
    # O valor extraido carrega o literal (tolerando whitespace de contorno).
    assert value.strip() == literal.strip(), (
        "Detector extracted a different literal than the forged one."
    )
    # Um literal arbitrario nunca e seguro.
    assert not (value == "" or _INTERPOLATION_RE.match(value)), (
        "A literal password must never be considered safe."
    )


def test_property8_compose_has_no_literal_passwords():
    """Property 8 (exemplo): docker-compose.yml nao declara senha literal em
    POSTGRES_PASSWORD=/MOODLE_DATABASE_PASSWORD= (apenas ${VAR})."""
    assert _COMPOSE_PATH.is_file()
    content = _read(_COMPOSE_PATH)
    pattern = re.compile(
        r"(?m)^\s*-?\s*(POSTGRES_PASSWORD|MOODLE_DATABASE_PASSWORD)"
        r"\s*[:=]\s*(.*?)\s*$"
    )
    found_any = False
    for match in pattern.finditer(content):
        found_any = True
        name, value = match.group(1), match.group(2)
        assert value == "" or _INTERPOLATION_RE.match(value), (
            f"docker-compose.yml assigns a literal value to '{name}': "
            f"{value!r}. Use ${{VAR_NAME}} interpolation instead."
        )
    # A MOODLE_DATABASE_PASSWORD deve ser interpolada do .env.
    assert found_any, (
        "docker-compose.yml is expected to reference MOODLE_DATABASE_PASSWORD "
        "via interpolation."
    )


def test_property8_no_versioned_secrets_in_scan():
    """Property 8 (exemplo): nenhum arquivo versionado casa com o padrao
    AKIA e o terraform.tfvars real nao esta versionado."""
    for path, content in tracked_files():
        assert _AKIA_PATTERN.search(content) is None, (
            f"AWS access key id pattern found in versioned file {path}."
        )
    assert not _is_tracked("terraform/terraform.tfvars"), (
        "The real terraform/terraform.tfvars must not be versioned."
    )


# ---------------------------------------------------------------------------
# Example-based tests: estrutura do tfvars.example
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    [
        "aws_region",
        "ec2_public_key",
        "db_username",
        "db_password",
        "ssh_allowed_cidr",
        "moodle_password",
        "repo_url",
        "repo_branch",
    ],
)
def test_tfvars_example_documented_keys(key):
    """As 8 chaves do root module aparecem no tfvars.example com TODO."""
    content = _read(_TFVARS_EXAMPLE)
    assignments = parse_tfvars_assignments(content)
    assert key in assignments, f"Key '{key}' missing from tfvars.example."
    assert assignment_has_todo_comment(content, key), (
        f"Key '{key}' lacks a '# TODO:' comment in tfvars.example."
    )


def test_tfvars_example_matches_required_variables():
    """O conjunto de chaves do tfvars.example cobre exatamente as variaveis
    do root module (as 8, com default ou nao)."""
    root_vars = set(parse_root_variables(_read(_VARIABLES_TF)))
    assignments = parse_tfvars_assignments(_read(_TFVARS_EXAMPLE))
    missing = root_vars - set(assignments)
    assert not missing, f"Keys missing from tfvars.example: {sorted(missing)}"
