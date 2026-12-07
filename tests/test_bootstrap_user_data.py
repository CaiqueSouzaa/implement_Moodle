"""
Expected Behavior — Bootstrap da EC2 (user_data.sh) e variável repo_branch.

# Feature: moodle-correcoes-entrega, Property 1

Valida os critérios 2.2-2.5 do bugfix.md no código CORRIGIDO:

  - 2.2: Compose v2 e buildx em versões fixas (nada de "releases/latest");
         buildx >= 0.17 em /usr/local/lib/docker/cli-plugins/docker-buildx,
         com verificação da URL da release antes do download.
  - 2.3: `git clone --depth 1 -b "${repo_branch}"`; `repo_branch` (default
         "main") no root module, no módulo compute e no tfvars.example.
  - 2.4: DNS público via IMDSv2 (token PUT + public-hostname) gravado em
         MOODLE_WWWROOT; nenhuma interpolação `${...}` do Terraform sem escape
         — variáveis do bash usam `$VAR` ou `$${VAR}` (templatefile()).
  - 2.5: espera de até 20 min (120 x 10 s) pelo login real e `exit 1` no
         timeout, para o cloud-init terminar como error.

Além da análise estática, o script é renderizado pelo próprio Terraform
(`terraform console` + `templatefile()`) e checado com `bash -n`, quando as
ferramentas estão disponíveis (skip documentado caso contrário).
"""

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
USER_DATA = REPO_ROOT / "terraform" / "modules" / "compute" / "user_data.sh"
COMPUTE_MAIN = REPO_ROOT / "terraform" / "modules" / "compute" / "main.tf"
COMPUTE_VARS = REPO_ROOT / "terraform" / "modules" / "compute" / "variables.tf"
ROOT_MAIN = REPO_ROOT / "terraform" / "main.tf"
ROOT_VARS = REPO_ROOT / "terraform" / "variables.tf"
TFVARS_EXAMPLE = REPO_ROOT / "terraform" / "terraform.tfvars.example"

BUILDX_PLUGIN_PATH = "/usr/local/lib/docker/cli-plugins/docker-buildx"
MIN_BUILDX = (0, 17, 0)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


USER_DATA_TEXT = _read(USER_DATA)


# ---------------------------------------------------------------------------
# Funções puras de análise
# ---------------------------------------------------------------------------

# `${nome}` que NÃO está escapado como `$${nome}`.
_INTERPOLATION_RE = re.compile(r"(?<!\$)\$\{([^}]*)\}")
_FLOATING_RE = re.compile(r"releases/latest\b")
_VERSION_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def template_vars(main_tf: str) -> set:
    """Chaves do mapa passado ao templatefile() do user_data.sh."""
    match = re.search(
        r'templatefile\(\s*"\$\{path\.module\}/user_data\.sh"\s*,\s*\{(.*?)\}\s*\)',
        main_tf,
        re.DOTALL,
    )
    assert match, "templatefile() do user_data.sh não encontrado no compute"
    return set(re.findall(r"^\s*([a-z_][a-z0-9_]*)\s*=", match.group(1), re.MULTILINE))


def unescaped_interpolations(script: str, allowed: set) -> list:
    """Interpolações `${...}` que o Terraform tentaria resolver e que não são
    variáveis do template (ou seja: variáveis do bash sem o escape `$$`)."""
    return [
        m.group(1)
        for m in _INTERPOLATION_RE.finditer(script)
        if m.group(1).strip() not in allowed
    ]


def uses_floating_release(text: str) -> bool:
    """True se o texto baixa algum artefato pela tag flutuante `latest`."""
    return bool(_FLOATING_RE.search(text))


def parse_version(tag: str) -> tuple:
    match = _VERSION_RE.match(tag)
    assert match, f"versão fora do formato vX.Y.Z: {tag!r}"
    return tuple(int(part) for part in match.groups())


def bash_assignment(script: str, name: str) -> str:
    match = re.search(rf'^{name}="([^"]+)"$', script, re.MULTILINE)
    assert match, f"{name} não está fixada no topo do user_data.sh"
    return match.group(1)


TEMPLATE_VARS = template_vars(_read(COMPUTE_MAIN))


# ---------------------------------------------------------------------------
# Propriedades (Hypothesis)
# ---------------------------------------------------------------------------

_BASH_NAME = st.from_regex(r"[A-Za-z_][A-Za-z0-9_]{0,20}", fullmatch=True)


@settings(max_examples=100)
@given(name=_BASH_NAME.filter(lambda n: n not in TEMPLATE_VARS), line=st.integers(min_value=0))
def test_property1_unescaped_bash_interpolation_is_always_detected(name, line):
    """Property 1 (AC 2.4): para qualquer variável de bash inserida em
    qualquer linha do script, `${VAR}` sem escape é detectado e `$${VAR}`
    não é — e o script real não tem nenhuma interpolação sem escape."""
    lines = USER_DATA_TEXT.splitlines()
    pos = line % (len(lines) + 1)

    broken = "\n".join(lines[:pos] + [f'echo "${{{name}}}"'] + lines[pos:])
    escaped = "\n".join(lines[:pos] + [f'echo "$${{{name}}}"'] + lines[pos:])

    assert name in unescaped_interpolations(broken, TEMPLATE_VARS)
    assert unescaped_interpolations(escaped, TEMPLATE_VARS) == []
    assert unescaped_interpolations(USER_DATA_TEXT, TEMPLATE_VARS) == [], (
        "user_data.sh tem `${...}` que o templatefile() tentaria resolver: "
        f"{unescaped_interpolations(USER_DATA_TEXT, TEMPLATE_VARS)}"
    )


@settings(max_examples=100)
@given(prefix=st.text(max_size=40), suffix=st.text(max_size=40))
def test_property1_floating_release_is_never_accepted(prefix, suffix):
    """Property 1 (AC 2.2): qualquer texto que baixe pela tag `latest` é
    rejeitado, e o script real não usa versão flutuante."""
    url = "https://github.com/docker/compose/releases/latest/download/x"
    assert uses_floating_release(prefix + url + suffix)
    assert not uses_floating_release(USER_DATA_TEXT)


# ---------------------------------------------------------------------------
# AC 2.2 — versões fixas e buildx >= 0.17
# ---------------------------------------------------------------------------


def test_compose_version_is_pinned_v2():
    version = parse_version(bash_assignment(USER_DATA_TEXT, "COMPOSE_VERSION"))
    assert version[0] == 2, f"Compose deve ser v2, encontrado {version}"
    assert "releases/download/$${COMPOSE_VERSION}/docker-compose-linux-x86_64" in USER_DATA_TEXT


def test_buildx_version_is_pinned_and_at_least_0_17():
    version = parse_version(bash_assignment(USER_DATA_TEXT, "BUILDX_VERSION"))
    assert version >= MIN_BUILDX, (
        f"buildx {version} < {MIN_BUILDX}: `docker compose build` exige 0.17+"
    )
    assert 'BUILDX_ASSET="buildx-$${BUILDX_VERSION}.linux-amd64"' in USER_DATA_TEXT


def test_buildx_url_is_checked_before_download_into_plugin_path():
    check = USER_DATA_TEXT.find('curl -fsI "$${BUILDX_URL}"')
    download = USER_DATA_TEXT.find(f'curl -fsSL "$${{BUILDX_URL}}" -o {BUILDX_PLUGIN_PATH}')
    assert check != -1, "falta a verificação `curl -fsI` da URL da release do buildx"
    assert download != -1, f"buildx não é instalado em {BUILDX_PLUGIN_PATH}"
    assert check < download, "a URL deve ser verificada ANTES do download"
    assert f"chmod +x {BUILDX_PLUGIN_PATH}" in USER_DATA_TEXT


# ---------------------------------------------------------------------------
# AC 2.3 — repo_branch
# ---------------------------------------------------------------------------


def test_clone_uses_repo_branch():
    assert 'git clone --depth 1 -b "${repo_branch}" "${repo_url}" /opt/moodle' in USER_DATA_TEXT
    assert "repo_branch" in TEMPLATE_VARS


@pytest.mark.parametrize("variables_file", [ROOT_VARS, COMPUTE_VARS], ids=["root", "compute"])
def test_repo_branch_variable_defaults_to_main(variables_file):
    text = _read(variables_file)
    block = re.search(r'variable\s+"repo_branch"\s*\{(.*?)\n\}', text, re.DOTALL)
    assert block, f'variable "repo_branch" ausente em {variables_file.name}'
    assert re.search(r'default\s*=\s*"main"', block.group(1))
    assert re.search(r"type\s*=\s*string", block.group(1))


def test_root_module_wires_repo_branch_into_compute():
    compute = re.search(r'module\s+"compute"\s*\{(.*?)\n\}', _read(ROOT_MAIN), re.DOTALL)
    assert compute and re.search(r"repo_branch\s*=\s*var\.repo_branch", compute.group(1))


def test_tfvars_example_has_eight_keys_including_repo_branch():
    keys = re.findall(r"^([a-z_][a-z0-9_]*)\s*=", _read(TFVARS_EXAMPLE), re.MULTILINE)
    assert len(keys) == 8, f"esperado 8 chaves no tfvars.example, encontrado {keys}"
    assert "repo_branch" in keys


# ---------------------------------------------------------------------------
# AC 2.4 — IMDSv2 e MOODLE_WWWROOT
# ---------------------------------------------------------------------------


def test_public_hostname_comes_from_imdsv2():
    token = re.search(
        r'curl\b[^\n]*-X PUT "http://169\.254\.169\.254/latest/api/token"', USER_DATA_TEXT
    )
    assert token, "token IMDSv2 (PUT em latest/api/token) ausente"
    assert "X-aws-ec2-metadata-token-ttl-seconds" in USER_DATA_TEXT
    assert 'X-aws-ec2-metadata-token: $${TOKEN}' in USER_DATA_TEXT
    assert "latest/meta-data/public-hostname" in USER_DATA_TEXT


def test_wwwroot_is_written_to_production_env():
    assert (
        'echo "MOODLE_WWWROOT=http://$${PUBLIC_HOSTNAME}" >> /opt/moodle/docker/.env'
        in USER_DATA_TEXT
    )


# ---------------------------------------------------------------------------
# AC 2.5 — espera de 20 min e exit 1
# ---------------------------------------------------------------------------


def test_waits_up_to_20_minutes_for_real_login_and_fails_loudly():
    loop = re.search(r"for i in \$\(seq 1 (\d+)\); do(.*?)\ndone", USER_DATA_TEXT, re.DOTALL)
    assert loop, "laço de espera pelo Moodle ausente"
    iterations = int(loop.group(1))
    sleep = re.search(r"sleep (\d+)", loop.group(2))
    assert sleep, "laço de espera sem sleep"
    assert iterations * int(sleep.group(1)) >= 20 * 60, "espera menor que 20 minutos"
    assert "name=\"username\"" in loop.group(2), "deve esperar pelo formulário de login real"

    after_loop = USER_DATA_TEXT[loop.end():]
    assert re.search(r"^\s*exit 1\s*$", after_loop, re.MULTILINE), (
        "sem `exit 1` após o timeout, o cloud-init termina como done mesmo com falha"
    )
    assert USER_DATA_TEXT.lstrip().startswith("#!/bin/bash")
    assert "set -euxo pipefail" in USER_DATA_TEXT


def test_wait_loop_requests_login_with_the_wwwroot_host():
    """A espera roda dentro da EC2 contra localhost, mas o Moodle responde 303
    para o wwwroot (DNS público) quando o Host do pedido é outro. Sem o header
    Host igual ao do MOODLE_WWWROOT, o formulário nunca aparece, o laço esgota
    os 20 min e o cloud-init termina em erro com o Moodle no ar (achado no
    checkpoint AWS de 07/12/2026)."""
    loop = re.search(r"for i in \$\(seq 1 (\d+)\); do(.*?)\ndone", USER_DATA_TEXT, re.DOTALL)
    assert loop, "laço de espera pelo Moodle ausente"
    curl = re.search(r"\bcurl -[^\n]*", loop.group(2))
    assert curl, "laço de espera sem curl"
    assert '-H "Host: $${PUBLIC_HOSTNAME}"' in curl.group(0), (
        "o curl da espera precisa enviar Host igual ao do MOODLE_WWWROOT; "
        "com Host: localhost o Moodle redireciona (303) e o login nunca aparece"
    )


# Corpo maior que o buffer do pipe (64 KiB): o `grep -q` acha o campo no
# começo, sai e fecha o pipe com o "curl" ainda escrevendo.
_FAKE_CURL = r"""
curl() {
  local out=""
  while [ $# -gt 0 ]; do
    if [ "$1" = "-o" ]; then out="$2"; shift; fi
    shift
  done
  _login_page() {
    printf '<input type="text" name="username" id="username">\n'
    head -c 300000 /dev/zero | tr '\0' 'x'
    printf '\n'
  }
  if [ -n "$out" ]; then _login_page > "$out"; else _login_page; fi
}
"""


def test_wait_loop_condition_survives_pipefail_with_a_real_login_page(bash_executable):
    """Com `set -o pipefail`, `curl ... | grep -q` falha mesmo quando o login
    está no ar: o grep sai no primeiro acerto, o curl recebe SIGPIPE ("curl:
    Failed writing body", código 23) e o pipe inteiro vira falha. O laço
    esgota os 20 min e o cloud-init termina em erro com o Moodle no ar (achado
    no novo apply de 07/12/2026, depois do ajuste do Host)."""
    loop = re.search(r"for i in \$\(seq 1 (\d+)\); do(.*?)\ndone", USER_DATA_TEXT, re.DOTALL)
    assert loop, "laço de espera pelo Moodle ausente"
    condition = re.search(r"\bif (.+?); then", loop.group(2), re.DOTALL)
    assert condition, "laço de espera sem `if ...; then`"
    # templatefile() troca $${VAR} por ${VAR}; aqui o bash lê o texto direto.
    condition_sh = condition.group(1).replace("$${", "${")

    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "wait_condition.sh"
        script.write_text(
            "set -euo pipefail\n"
            "PUBLIC_HOSTNAME=ec2-0-0-0-0.compute-1.amazonaws.com\n"
            'HEALTH_URL="http://localhost/login/index.php"\n'
            + _FAKE_CURL
            + f"if {condition_sh}; then echo READY; else echo NOT_READY; fi\n",
            encoding="utf-8",
            newline="\n",
        )
        result = subprocess.run(
            [bash_executable, script.as_posix()],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=60,
        )

    assert result.stdout.strip() == "READY", (
        "com pipefail, a condição do laço não reconhece a página de login real "
        f"(stdout={result.stdout.strip()!r}, stderr={result.stderr.strip()[:300]!r}); "
        "salve o corpo do curl em arquivo antes do grep"
    )


# ---------------------------------------------------------------------------
# Renderização real pelo Terraform + bash -n
# ---------------------------------------------------------------------------

_SAMPLE_VALUES = {
    "repo_url": "https://github.com/exemplo/implement_Moodle.git",
    "repo_branch": "fix/entrega-final",
    "db_address": "moodle-postgres.exemplo.us-east-1.rds.amazonaws.com",
    "db_port": 5432,
    "db_name": "moodle",
    "db_username": "moodleuser",
    "db_password": "senha-de-teste",
    "moodle_username": "admin",
    "moodle_password": "outra-senha-de-teste",
    "moodle_site_name": "Moodle Challenge",
}


def _hcl_value(value) -> str:
    return str(value) if isinstance(value, int) else '"' + value + '"'


@pytest.fixture(scope="module")
def rendered_user_data() -> str:
    if shutil.which("terraform") is None:
        pytest.skip("terraform não instalado — renderização real não executável aqui")
    assert set(_SAMPLE_VALUES) == TEMPLATE_VARS, "atualize _SAMPLE_VALUES com o mapa do templatefile()"
    mapping = ", ".join(f"{k} = {_hcl_value(v)}" for k, v in _SAMPLE_VALUES.items())
    expression = f'templatefile("{USER_DATA.as_posix()}", {{ {mapping} }})\n'
    with tempfile.TemporaryDirectory() as empty_dir:
        result = subprocess.run(
            ["terraform", "console"],
            input=expression, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=120, cwd=empty_dir,
        )
    assert result.returncode == 0, f"templatefile() falhou:\n{result.stderr}"
    lines = result.stdout.strip("\n").splitlines()
    if lines and lines[0].startswith("<<"):
        lines = lines[1:-1]
    return "\n".join(lines) + "\n"


def test_rendered_user_data_has_values_and_bash_variables(rendered_user_data):
    assert 'git clone --depth 1 -b "fix/entrega-final"' in rendered_user_data
    assert "MOODLE_DATABASE_HOST=moodle-postgres.exemplo" in rendered_user_data
    assert 'curl -fsI "${BUILDX_URL}"' in rendered_user_data
    assert "$${" not in rendered_user_data, "sobrou escape `$$` depois da renderização"
    # O compose de produção recebe ${MOODLE_WWWROOT} literal (interpolado pelo compose).
    assert "MOODLE_WWWROOT=${MOODLE_WWWROOT}" in rendered_user_data


def test_rendered_user_data_is_valid_bash(rendered_user_data, bash_executable):
    with tempfile.NamedTemporaryFile(
        "w", suffix=".sh", delete=False, encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(rendered_user_data)
        script_path = Path(handle.name)
    try:
        result = subprocess.run(
            [bash_executable, "-n", script_path.as_posix()],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
    finally:
        script_path.unlink(missing_ok=True)
    assert result.returncode == 0, f"bash -n reprovou o user_data renderizado:\n{result.stderr}"
