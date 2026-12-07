"""
Expected Behavior — Instalação automática do Moodle (entrypoint, Dockerfile,
docker-compose.yml e .env.example).

# Feature: moodle-correcoes-entrega, Property 2

Valida os critérios 2.6, 2.8, 2.9 e 2.11 do bugfix.md no código CORRIGIDO:

  - 2.6: docker/moodle-entrypoint.sh espera o PostgreSQL, gera o config.php
         (pgsql, prefixo mdl_, dataroot /var/moodledata) a cada start, instala
         o banco SÓ quando mdl_config não existe (como www-data) e termina com
         `exec docker-php-entrypoint "$@"`. Senhas são obrigatórias, sem valor
         padrão literal (AC 3.8).
  - 2.8: o código do Moodle fica na imagem — /var/www/html nunca em volume
         nomeado; persistem apenas /var/moodledata e o db_data.
  - 2.9: env_file `.env` com `required: false`; MOODLE_WWWROOT no
         .env.example e interpolado no `environment` do compose.
  - 2.11: Dockerfile com display_errors=Off, log_errors=On, entrypoint copiado
          com permissão de execução, pragma `# hadolint ignore=DL3008`
          justificado e nenhum RUN consecutivo (DL3059).

A propriedade principal é funcional: para qualquer valor gerado, o escape
usado no config.php (php_quote, executado no bash real) volta exatamente ao
valor original quando lido como string PHP entre aspas simples.
"""

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
ENTRYPOINT = REPO_ROOT / "docker" / "moodle-entrypoint.sh"
DOCKERFILE = REPO_ROOT / "docker" / "Dockerfile"
COMPOSE = REPO_ROOT / "docker" / "docker-compose.yml"
ENV_EXAMPLE = REPO_ROOT / "docker" / ".env.example"
USER_DATA = REPO_ROOT / "terraform" / "modules" / "compute" / "user_data.sh"

CODE_DIR = "/var/www/html"
DATAROOT = "/var/moodledata"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


ENTRYPOINT_TEXT = _read(ENTRYPOINT)
DOCKERFILE_TEXT = _read(DOCKERFILE)
COMPOSE_DATA = yaml.safe_load(_read(COMPOSE))
ENV_EXAMPLE_TEXT = _read(ENV_EXAMPLE)


# ---------------------------------------------------------------------------
# Funções puras de análise
# ---------------------------------------------------------------------------


def php_single_quoted_unescape(literal: str) -> str:
    """Lê o conteúdo de uma string PHP entre aspas simples: só `\\\\` e `\\'`
    são sequências de escape; qualquer outra barra é literal."""
    out, i = [], 0
    while i < len(literal):
        if literal[i] == "\\" and i + 1 < len(literal) and literal[i + 1] in "\\'":
            out.append(literal[i + 1])
            i += 2
        else:
            out.append(literal[i])
            i += 1
    return "".join(out)


def is_valid_php_single_quoted_body(literal: str) -> bool:
    """True se `literal` pode ficar entre aspas simples sem fechar a string
    antes da hora (toda aspa simples está escapada)."""
    i = 0
    while i < len(literal):
        if literal[i] == "\\" and i + 1 < len(literal):
            i += 2
            continue
        if literal[i] == "'":
            return False
        if literal[i] == "\\":  # barra final sozinha escaparia a aspa de fechamento
            return False
        i += 1
    return True


def volume_target(spec) -> str:
    """Destino de um item de `volumes:` (formato curto ou longo)."""
    if isinstance(spec, dict):
        return str(spec.get("target", ""))
    parts = str(spec).split(":")
    return parts[1] if len(parts) > 1 else parts[0]


def volume_source(spec) -> str:
    if isinstance(spec, dict):
        return str(spec.get("source", ""))
    return str(spec).split(":")[0]


def dockerfile_instructions(text: str) -> list:
    """Instruções lógicas do Dockerfile (keyword, linha), ignorando
    comentários, linhas em branco e continuações com barra invertida."""
    instructions, continuing = [], False
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not continuing:
            instructions.append((line.split()[0].upper(), number))
        continuing = line.endswith("\\")
    return instructions


def production_compose_from_user_data(script: str) -> dict:
    """Compose de produção escrito pelo user_data (heredoc COMPOSEEOF),
    já com o escape `$$` do templatefile() resolvido."""
    match = re.search(r"<<'COMPOSEEOF'\n(.*?)\nCOMPOSEEOF", script, re.DOTALL)
    assert match, "heredoc COMPOSEEOF não encontrado no user_data.sh"
    return yaml.safe_load(match.group(1).replace("$${", "${"))


# ---------------------------------------------------------------------------
# Property 2 (funcional): escape do config.php no bash real
# ---------------------------------------------------------------------------

_PHP_QUOTE_FN = re.search(r"^php_quote\(\) \{\n.*?^\}\n", ENTRYPOINT_TEXT, re.DOTALL | re.MULTILINE)

_VALUES = st.text(
    alphabet=st.characters(blacklist_categories=("Cs", "Cc")),
    max_size=40,
)


@settings(max_examples=100, deadline=None)
@given(value=_VALUES)
def test_property2_config_php_quoting_round_trips(value, bash_executable):
    """Property 2 (AC 2.6): para qualquer valor de MOODLE_DATABASE_* ou
    MOODLE_WWWROOT (inclusive com aspas e barras), o valor escapado pelo
    entrypoint é uma string PHP válida que volta ao valor original."""
    assert _PHP_QUOTE_FN, "função php_quote() ausente no moodle-entrypoint.sh"
    script = _PHP_QUOTE_FN.group(0) + 'IFS= read -r -d "" v || true\nphp_quote "$v"\n'
    result = subprocess.run(
        [bash_executable, "-c", script],
        input=value.encode("utf-8"), capture_output=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    quoted = result.stdout.decode("utf-8")
    assert is_valid_php_single_quoted_body(quoted), f"aspa sem escape em {quoted!r}"
    assert php_single_quoted_unescape(quoted) == value


@settings(max_examples=100)
@given(var=st.sampled_from(
    sorted({m for m in re.findall(r"\$\{([A-Z_][A-Z0-9_]*)\}", yaml.safe_dump(COMPOSE_DATA["services"]["moodle"].get("environment", [])))})
))
def test_property2_every_interpolated_env_var_is_documented(var):
    """Property 2 (AC 2.9): toda variável interpolada no `environment` do
    serviço moodle existe no .env.example — copiar o exemplo basta para subir."""
    assert re.search(rf"^{var}=", ENV_EXAMPLE_TEXT, re.MULTILINE), (
        f"{var} é interpolada no docker-compose.yml mas não está no .env.example"
    )


# ---------------------------------------------------------------------------
# AC 2.6 — entrypoint
# ---------------------------------------------------------------------------


def test_entrypoint_shell_settings():
    assert ENTRYPOINT_TEXT.startswith("#!/bin/bash")
    assert "set -euo pipefail" in ENTRYPOINT_TEXT
    assert "# TODO:" in ENTRYPOINT_TEXT
    assert b"\r" not in ENTRYPOINT.read_bytes(), "entrypoint com CRLF não roda no Linux"


@pytest.mark.parametrize("var", ["MOODLE_DATABASE_PASSWORD", "MOODLE_PASSWORD"])
def test_entrypoint_requires_passwords_without_literal_default(var):
    assert re.search(rf':\s*"\$\{{{var}:\?', ENTRYPOINT_TEXT), (
        f"{var} deve ser obrigatória (`: \"${{{var}:?...}}\"`)"
    )
    assert not re.search(rf"\$\{{{var}:-", ENTRYPOINT_TEXT), (
        f"{var} não pode ter valor padrão literal no entrypoint (AC 3.8)"
    )


def test_entrypoint_generates_config_php():
    assert '> "${MOODLE_WWWDIR}/config.php"' in ENTRYPOINT_TEXT
    assert 'MOODLE_WWWDIR="/var/www/html"' in ENTRYPOINT_TEXT
    assert "$CFG->dbtype    = 'pgsql';" in ENTRYPOINT_TEXT.replace("\\$", "$")
    # O Moodle lê o prefixo em $CFG->prefix ($CFG->dbprefix não existe e faz a
    # instalação abortar com "database table prefix cannot be empty").
    assert "$CFG->prefix    = 'mdl_';" in ENTRYPOINT_TEXT.replace("\\$", "$")
    assert "dbprefix" not in ENTRYPOINT_TEXT
    assert f'MOODLE_DATAROOT="{DATAROOT}"' in ENTRYPOINT_TEXT
    assert "php_quote \"$MOODLE_WWWROOT\"" in ENTRYPOINT_TEXT


def test_entrypoint_installs_only_when_mdl_config_is_missing():
    check = ENTRYPOINT_TEXT.find("to_regclass")
    install = ENTRYPOINT_TEXT.find("php admin/cli/install_database.php")
    assert check != -1 and "mdl_config" in ENTRYPOINT_TEXT[check:check + 80]
    assert install != -1 and check < install
    assert "--agree-license" in ENTRYPOINT_TEXT[install:install + 200]
    assert "runuser -u www-data" in ENTRYPOINT_TEXT
    # Falha de conexão (exit 2) não pode cair no ramo de instalação.
    assert re.search(r'"\$DB_STATE" -ne 0 \] && \[ "\$DB_STATE" -ne 1', ENTRYPOINT_TEXT)


def test_entrypoint_hands_over_to_official_entrypoint():
    last = [line for line in ENTRYPOINT_TEXT.splitlines() if line.strip()][-1]
    assert last.strip() == 'exec docker-php-entrypoint "$@"'


# ---------------------------------------------------------------------------
# AC 2.8 / 2.9 — compose local e compose de produção
# ---------------------------------------------------------------------------


def _all_compose_files():
    return {
        "docker-compose.yml": COMPOSE_DATA,
        "compose de produção (user_data)": production_compose_from_user_data(_read(USER_DATA)),
    }


@pytest.mark.parametrize("name", list(_all_compose_files()))
def test_code_dir_is_never_a_volume_and_dataroot_persists(name):
    data = _all_compose_files()[name]
    moodle = data["services"]["moodle"]
    targets = [volume_target(v) for v in moodle.get("volumes", [])]
    assert CODE_DIR not in targets, f"{name}: o código do Moodle não pode ficar em volume"
    dataroot = [v for v in moodle.get("volumes", []) if volume_target(v) == DATAROOT]
    assert dataroot and "moodledata" in volume_source(dataroot[0]), (
        f"{name}: /var/moodledata deve persistir em volume de nome coerente"
    )


@pytest.mark.parametrize("name", list(_all_compose_files()))
def test_env_file_is_optional_dot_env(name):
    for service, definition in _all_compose_files()[name]["services"].items():
        env_files = definition.get("env_file")
        if env_files is None:
            continue
        assert isinstance(env_files, list)
        for entry in env_files:
            assert isinstance(entry, dict), f"{name}/{service}: use `- path:` com `required: false`"
            assert entry.get("path") == ".env"
            assert entry.get("required") is False


def test_local_volumes_are_db_data_and_moodledata():
    assert set(COMPOSE_DATA.get("volumes", {})) == {"db_data", "moodledata"}


def test_wwwroot_is_documented_and_interpolated():
    assert re.search(r"^MOODLE_WWWROOT=http://localhost:8080$", ENV_EXAMPLE_TEXT, re.MULTILINE)
    assert "MOODLE_WWWROOT=${MOODLE_WWWROOT}" in COMPOSE_DATA["services"]["moodle"]["environment"]


# ---------------------------------------------------------------------------
# AC 2.11 — Dockerfile
# ---------------------------------------------------------------------------


def test_dockerfile_production_php_ini():
    assert "display_errors=Off" in DOCKERFILE_TEXT
    assert "log_errors=On" in DOCKERFILE_TEXT
    assert DOCKERFILE_TEXT.count("FROM php:8.1-apache") == 1


def test_dockerfile_copies_executable_entrypoint():
    assert re.search(r"^COPY --chmod=755 moodle-entrypoint\.sh /usr/local/bin/", DOCKERFILE_TEXT, re.MULTILINE)
    assert re.search(r'^ENTRYPOINT \["moodle-entrypoint\.sh"\]$', DOCKERFILE_TEXT, re.MULTILINE)
    # ENTRYPOINT zera o CMD herdado do php:8.1-apache: sem CMD explícito o
    # contêiner sai com código 0 e o compose reinicia em laço.
    assert re.search(r'^CMD \["apache2-foreground"\]$', DOCKERFILE_TEXT, re.MULTILINE)
    assert re.search(r'if \[ "\$#" -eq 0 \]; then\s+set -- apache2-foreground', ENTRYPOINT_TEXT)


def test_dockerfile_dl3008_pragma_is_justified_and_attached_to_run():
    lines = DOCKERFILE_TEXT.splitlines()
    index = next(i for i, line in enumerate(lines) if line.strip() == "# hadolint ignore=DL3008")
    assert lines[index + 1].startswith("RUN "), "o pragma deve ficar na linha imediatamente antes do RUN"
    comment_block = "\n".join(lines[max(0, index - 20):index])
    assert "stdin" in comment_block and "DL3008" in comment_block, "pragma sem justificativa"


def test_dockerfile_has_no_consecutive_run_instructions():
    instructions = dockerfile_instructions(DOCKERFILE_TEXT)
    for (current, line), (following, next_line) in zip(instructions, instructions[1:]):
        assert not (current == following == "RUN"), (
            f"RUN consecutivos nas linhas {line} e {next_line} (DL3059)"
        )
