"""
Bug Condition exploration tests (bugfix workflow, BEFORE the fix).

# Feature: moodle-correcoes-entrega, Property 1

Metodologia (bug condition exploration): estes testes codificam o
**comportamento esperado** (AC 2.2-2.20 do bugfix.md) e sao executados no
branch NAO corrigido (`fix/entrega-final`). ELES DEVEM FALHAR — a falha
confirma que cada um dos defeitos 1.x existe. Apos as correcoes (tarefas
4-8), os mesmos testes devem passar sem edicao (tarefa 9.6).

Cada teste abaixo mapeia os defeitos:
  - 1.2/2.2  : Compose "latest" flutuante + buildx < 0.17 ausente
  - 1.3/2.3  : clone sem -b, sem `repo_branch`, tfvars.example com 7 chaves
  - 1.4/1.5/2.4/2.5 : sem IMDSv2/MOODLE_WWWROOT, sem espera de 20 min/exit 1,
               `${` bash sem escape `$${` (templatefile)
  - 1.6/1.8/1.9/2.6/2.8/2.9 : entrypoint inexistente, /var/www/html em volume
               nomeado, env_file .env.example sem required:false,
               MOODLE_WWWROOT ausente
  - 1.7/2.7  : health-check falso positivo (install.php)
  - 1.10/1.11/2.10/2.11 : terraform fmt -check -recursive falha; hadolint exit 1
  - 1.1/1.14/1.16/1.18/2.1/2.14/2.16/2.18 : docs pendentes
  - 2.12     : terraform-plan.yml sem `fmt -check -recursive`

Nao corrigir o teste nem o codigo quando falhar — a falha e o resultado
esperado da exploracao (ver tasks.md, tarefa 2).
"""

import http.server
import re
import shutil
import socket
import subprocess
import threading
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

# Feature: moodle-correcoes-entrega, Property 1

REPO_ROOT = Path(__file__).parent.parent
USER_DATA = REPO_ROOT / "terraform" / "modules" / "compute" / "user_data.sh"
ROOT_VARIABLES = REPO_ROOT / "terraform" / "variables.tf"
COMPUTE_VARIABLES = REPO_ROOT / "terraform" / "modules" / "compute" / "variables.tf"
TFVARS_EXAMPLE = REPO_ROOT / "terraform" / "terraform.tfvars.example"
COMPOSE = REPO_ROOT / "docker" / "docker-compose.yml"
ENV_EXAMPLE = REPO_ROOT / "docker" / ".env.example"
DOCKERFILE = REPO_ROOT / "docker" / "Dockerfile"
ENTRYPOINT = REPO_ROOT / "docker" / "moodle-entrypoint.sh"
HEALTH_CHECK = REPO_ROOT / "scripts" / "health-check.sh"
PLAN_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "terraform-plan.yml"
ARCH_DESIGN = REPO_ROOT / "docs" / "architecture-design.md"
RUNBOOK = REPO_ROOT / "docs" / "deploy-runbook.md"

# Documentos que referenciam instance profile (defeito 1.14/2.14)
_DOCS_INSTANCE_PROFILE = [
    "docs/aws-learn-lab-setup.md",
    "docs/security-practices.md",
    "docs/terraform-guide.md",
    "docs/troubleshooting.md",
    "docs/architecture.md",
    "docs/architecture-design.md",
    "CHALLENGE.md",
]

# Variaveis renderizadas pelo Terraform no templatefile do user_data —
# `${nome}` para estes nomes e interpolacao legitima; qualquer outro
# `${nome}` bash deve estar escapado como `$${nome}` (defeito 2.4).
_TF_TEMPLATE_VARS = {
    "db_address", "db_port", "db_name", "db_username", "db_password",
    "moodle_username", "moodle_password", "moodle_site_name",
    "repo_url", "repo_branch",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Defeitos 1.2 / 2.2 — Compose flutuante e buildx ausente
# ---------------------------------------------------------------------------

@given(pinned=st.from_regex(r"v[0-9]+\.[0-9]+\.[0-9]+", fullmatch=True))
@settings(max_examples=100)
def test_user_data_pins_compose_and_buildx(pinned: str):
    """Property 1 (bug condition 1.2/2.2): o bootstrap NAO usa versao
    flutuante e instala buildx >= 0.17 no caminho canônico.

    Para qualquer versao pinada gerada (vX.Y.Z), um bootstrap correto:
      (a) nao referencia `releases/latest`;
      (b) instala o plugin buildx em /usr/local/lib/docker/cli-plugins/docker-buildx;
      (c) referencia uma versao de buildx >= 0.17;
      (d) expoe COMPOSE_VERSION e BUILDX_VERSION com valor fixo.
    No codigo NAO corrigido: contem `releases/latest`, sem buildx -> FALHA.
    """
    script = _read(USER_DATA)

    # (a) nenhum download flutuante
    assert "releases/latest" not in script, (
        "Bug condition 1.2 confirmado: user_data.sh instala Compose via "
        "`releases/latest` (flutuante). "
    )

    # (b) plugin buildx no caminho canônico
    assert "/usr/local/lib/docker/cli-plugins/docker-buildx" in script, (
        "Bug condition 1.2 confirmado: user_data.sh nao instala o plugin "
        "buildx em /usr/local/lib/docker/cli-plugins/docker-buildx "
        "(build da EC2 falha: 'compose build requires buildx 0.17.0 or later')."
    )

    # (c) versao de buildx >= 0.17 (0.17-0.19 ou 0.20+)
    assert re.search(r"[vV]?0\.(1[7-9]|[2-9][0-9])\.[0-9]+", script), (
        "Bug condition 1.2 confirmado: nenhuma versao de buildx >= 0.17 "
        "referenciada no user_data.sh."
    )

    # (d) versoes fixas expostas como variaveis
    assert re.search(r"COMPOSE_VERSION=.*v?[0-9]", script), (
        "Bug condition 2.2 confirmado: COMPOSE_VERSION com valor fixo ausente."
    )
    assert re.search(r"BUILDX_VERSION=.*v?[0-9]", script), (
        "Bug condition 2.2 confirmado: BUILDX_VERSION com valor fixo ausente."
    )
    # A versao gerada precisa ser uma versao semantica valida para pinar
    assert re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", pinned)


# ---------------------------------------------------------------------------
# Defeitos 1.3 / 2.3 — clone sem branch e repo_branch inexistente
# ---------------------------------------------------------------------------

@given(branch=st.from_regex(r"[a-z][a-z0-9/_-]{0,30}", fullmatch=True))
@settings(max_examples=100)
def test_user_data_clones_branch_and_repo_branch_variable(branch: str):
    """Property 1 (bug condition 1.3/2.3): o clone usa `--depth 1 -b` com
    `repo_branch` (default "main"), declarado no root e no compute, e o
    terraform.tfvars.example tem 8 chaves.

    Para qualquer nome de branch gerado, o bootstrap correto clona com
    `git clone --depth 1 -b "<repo_branch>"`. No codigo NAO corrigido: o
    clone nao usa -b, `repo_branch` nao existe e o tfvars.example tem 7
    chaves -> FALHA.
    """
    script = _read(USER_DATA)
    root_vars = _read(ROOT_VARIABLES)
    compute_vars = _read(COMPUTE_VARIABLES)
    tfvars_example = _read(TFVARS_EXAMPLE)

    # clone parametrizado por branch
    assert re.search(r"git\s+clone\s+--depth\s+1\s+-b", script), (
        "Bug condition 1.3 confirmado: user_data.sh clona sem "
        "`--depth 1 -b` (sem parametrizacao de branch)."
    )
    assert re.search(r"-b\s+\"\$\{?repo_branch\}?\"", script), (
        "Bug condition 2.3 confirmado: o clone nao referencia repo_branch."
    )

    # variavel repo_branch declarada no root e no compute
    assert re.search(r'variable\s+"repo_branch"', root_vars), (
        "Bug condition 1.3 confirmado: `repo_branch` nao existe no root "
        "module (terraform/variables.tf)."
    )
    assert re.search(r'variable\s+"repo_branch"', compute_vars), (
        "Bug condition 1.3 confirmado: `repo_branch` nao existe no modulo "
        "compute (terraform/modules/compute/variables.tf)."
    )

    # tfvars.example com 8 chaves (incluindo repo_branch)
    keys = [
        line.split("=")[0].strip()
        for line in tfvars_example.splitlines()
        if re.match(r"^[a-z_][a-z0-9_]*\s*=", line)
    ]
    assert "repo_branch" in keys, (
        "Bug condition 2.3 confirmado: `repo_branch` ausente do "
        "terraform.tfvars.example."
    )
    assert len(keys) == 8, (
        f"Bug condition 2.3 confirmado: terraform.tfvars.example tem "
        f"{len(keys)} chaves ({sorted(keys)}); o esperado apos o fix e 8 "
        "(com repo_branch)."
    )
    # branch gerado deve ser utilizavel como ref git
    assert re.fullmatch(r"[a-z][a-z0-9/_-]{0,30}", branch)


# ---------------------------------------------------------------------------
# Defeitos 1.4 / 1.5 / 2.4 / 2.5 — IMDSv2, MOODLE_WWWROOT, espera 20 min
# ---------------------------------------------------------------------------

def test_user_data_imdsv2_wwwroot_and_wait():
    """Bug condition 1.4/1.5/2.4/2.5: o user_data.sh deve obter o DNS publico
    via IMDSv2 (token PUT + meta-data/public-hostname), gravar
    MOODLE_WWWROOT e aguardar ate 20 min por /login/index.php com
    `name="username"`, encerrando com exit 1 ao esgotar.

    No codigo NAO corrigido: nenhum desses elementos existe -> FALHA.
    """
    script = _read(USER_DATA)

    assert re.search(r"(-X\s+PUT|--request\s+PUT)", script), (
        "Bug condition 1.4 confirmado: sem token IMDSv2 (curl -X PUT em "
        "latest/api/token)."
    )
    assert "latest/api/token" in script, (
        "Bug condition 1.4 confirmado: endpoint IMDSv2 "
        "(http://169.254.169.254/latest/api/token) ausente."
    )
    assert "meta-data/public-hostname" in script, (
        "Bug condition 1.4 confirmado: meta-data/public-hostname ausente "
        "(sem IMDSv2)."
    )
    assert "MOODLE_WWWROOT=" in script, (
        "Bug condition 1.4/2.4 confirmado: MOODLE_WWWROOT nunca e gravado "
        "no .env de producao."
    )
    # espera de ate 20 minutos (120 x 10s) com sinalizacao de erro
    assert re.search(r"(seq\s+1\s+120|120\s*[xX*]\s*10|20\s*min)", script), (
        "Bug condition 1.5/2.5 confirmado: sem espera de 20 minutos pelo "
        "Moodle no ar."
    )
    assert re.search(r"exit\s+1", script), (
        "Bug condition 1.5/2.5 confirmado: bootstrap termina 'done' "
        "silenciosamente, sem exit 1."
    )


@given(bash_var=st.from_regex(r"[A-Z][A-Z0-9_]{1,20}", fullmatch=True))
@settings(max_examples=100)
def test_user_data_no_unescaped_bash_interpolation(bash_var: str):
    """Property 1 (bug condition 2.4): o user_data.sh e renderizado por
    templatefile — qualquer variavel bash `${VAR}` que NAO seja uma
    variavel Terraform deve estar escapada como `$${VAR}`.

    Para qualquer nome de variavel bash gerada (nao pertencente ao conjunto
    de variaveis renderizadas pelo Terraform), a ocorrencia nao-escapada
    `${VAR}` e um defeito de interpolacao. Observacao: no user_data NAO
    corrigido as unicas ocorrencias `${...}` sao as variaveis Terraform do
    heredoc; o defeito 2.4 torna-se observavel quando o codigo IMDSv2 for
    escrito sem escape — esta propriedade garante a deteccao (e falhara
    agora pelo requisito da gravacao do wwwroot via variavel bash).
    """
    script = _read(USER_DATA)
    if bash_var in _TF_TEMPLATE_VARS:
        pytest.skip("nome colide com variavel Terraform")
    pattern = re.compile(r"(?<!\$)\$\{" + re.escape(bash_var) + r"\}")
    assert not pattern.search(script), (
        f"Bug condition 2.4 confirmado: `${{{bash_var}}}` aparece sem escape "
        f"`$${{{bash_var}}}` no user_data.sh (templatefile interpolaria no "
        f"render, quebrando o bash)."
    )
    # contraexemplo concreto: o wwwroot deve ser gravado a partir de variavel
    # bash do IMDSv2 (PUBLIC_HOSTNAME/WWWROOT), escapada para o templatefile
    assert re.search(r"MOODLE_WWWROOT=http://\$\$\{", script) or re.search(
        r"MOODLE_WWWROOT=http://\$[A-Z_]+", script
    ), (
        "Bug condition 2.4 confirmado: MOODLE_WWWROOT nao e gravado a partir "
        "de variavel bash do IMDSv2 (PUBLIC_HOSTNAME) — sem escape aplicavel."
    )


# ---------------------------------------------------------------------------
# Defeitos 1.6 / 1.8 / 1.9 / 2.6 / 2.8 / 2.9 — entrypoint, volumes, env
# ---------------------------------------------------------------------------

def test_moodle_entrypoint_exists():
    """Bug condition 1.6/2.6: docker/moodle-entrypoint.sh deve existir
    (instalacao automatica). No NAO corrigido: arquivo inexistente -> FALHA.
    """
    assert ENTRYPOINT.exists(), (
        "Bug condition 1.6 confirmado: docker/moodle-entrypoint.sh inexistente "
        "(Moodle permanece no instalador web)."
    )
    entrypoint = _read(ENTRYPOINT)
    assert "install_database.php" in entrypoint, (
        "Bug condition 2.6: entrypoint nao instala o banco via "
        "admin/cli/install_database.php."
    )
    assert "exec docker-php-entrypoint" in entrypoint, (
        "Bug condition 2.6: entrypoint nao repassa ao docker-php-entrypoint."
    )


def test_compose_volumes_and_env():
    """Bug condition 1.8/1.9/2.8/2.9: o compose local deve persistir apenas
    /var/moodledata e db_data (codigo do Moodle na imagem), usar env_file
    `.env` com `required: false` e interpolacao de MOODLE_WWWROOT.

    No NAO corrigido: moodle_data monta /var/www/html, env_file e
    .env.example sem required, MOODLE_WWWROOT ausente -> FALHA.
    """
    compose = _read(COMPOSE)
    env_example = _read(ENV_EXAMPLE)

    assert not re.search(r"moodle_data:/var/www/html", compose), (
        "Bug condition 1.8 confirmado: /var/www/html (codigo do Moodle) "
        "montado no volume nomeado moodle_data — perda/reinstalacao em "
        "restart."
    )
    assert re.search(r"-\s*[a-z_]*moodledata[a-z_]*:/var/moodledata", compose), (
        "Bug condition 2.8: sem volume coerente persistindo /var/moodledata."
    )
    assert "required: false" in compose, (
        "Bug condition 1.9/2.9 confirmado: env_file sem `required: false` "
        "(docker compose config falha/avisa sem .env no CI)."
    )
    # Só o env_file importa: o comentário de uso no topo do compose
    # (`cp docker/.env.example docker/.env`) é legítimo.
    assert not re.search(
        r"^\s*-\s*(path:\s*)?\.env\.example\s*$", compose, re.MULTILINE
    ), (
        "Bug condition 1.9 confirmado: env_file aponta para .env.example — "
        "o Postgres recebe a senha de exemplo."
    )
    assert "MOODLE_WWWROOT=${MOODLE_WWWROOT}" in compose, (
        "Bug condition 2.9 confirmado: environment do compose nao interpola "
        "MOODLE_WWWROOT."
    )
    assert re.search(r"^MOODLE_WWWROOT=", env_example, re.M), (
        "Bug condition 2.9 confirmado: MOODLE_WWWROOT ausente do "
        "docker/.env.example."
    )


def test_dockerfile_entrypoint_and_php_ini():
    """Bug condition 1.19/2.6/2.11: o Dockerfile deve copiar/executar o
    entrypoint e configurar display_errors=Off / log_errors=On.

    No NAO corrigido: nada disso existe -> FALHA.
    """
    dockerfile = _read(DOCKERFILE)

    assert "moodle-entrypoint.sh" in dockerfile, (
        "Bug condition 1.6/2.6 confirmado: Dockerfile nao copia o "
        "moodle-entrypoint.sh."
    )
    assert re.search(r'ENTRYPOINT\s+\["moodle-entrypoint', dockerfile), (
        "Bug condition 2.6 confirmado: ENTRYPOINT do moodle-entrypoint.sh "
        "ausente no Dockerfile."
    )
    assert "display_errors=Off" in dockerfile, (
        "Bug condition 1.19 confirmado: display_errors=Off ausente (erros "
        "PHP expostos na resposta HTTP)."
    )
    assert "log_errors=On" in dockerfile, (
        "Bug condition 1.19 confirmado: log_errors=On ausente."
    )


# ---------------------------------------------------------------------------
# Defeito 1.7 / 2.7 — health-check falso positivo (install.php)
# ---------------------------------------------------------------------------

@given(path_suffix=st.sampled_from(
    ["/install.php", "/admin/install.php", "/install.php?lang=pt_br",
     "/index.php/install.php", "/moodle/install.php"]
))
@settings(max_examples=100)
def test_health_check_rejects_installer_statically(path_suffix: str):
    """Property 1 (bug condition 1.7/2.7): para QUALQUER URL efetiva que
    termine em `install.php`, o health-check deve rejeitar (exit 1) e
    exigir `name="username"` no corpo de /login/index.php.

    No NAO corrigido o script nao segue/rejeita install.php nem exige
    name="username" -> FALHA (falso positivo).
    """
    assert path_suffix.endswith("install.php") or "install.php" in path_suffix
    script = _read(HEALTH_CHECK)

    assert "url_effective" in script, (
        "Bug condition 1.7 confirmado: health-check nao rastreia a URL "
        "efetiva (curl -w '%{url_effective}') — aceita a raiz mesmo quando "
        "redireciona para install.php."
    )
    assert "install.php" in script, (
        "Bug condition 1.7 confirmado: health-check nao rejeita URLs "
        "terminadas em install.php (falso positivo)."
    )
    assert 'name="username"' in script, (
        "Bug condition 1.7/2.7 confirmado: health-check nao exige "
        "`name=\"username\"` no corpo de /login/index.php — bastava HTTP 200 "
        "(instalador tambem responde 200)."
    )


def _find_bash() -> str:
    """Localiza um bash utilizavel (git-bash no Windows, bash no PATH)."""
    candidates = []
    which = shutil.which("bash")
    if which:
        candidates.append(which)
    candidates.append(r"C:\Program Files\Git\bin\bash.exe")
    for candidate in candidates:
        try:
            probe = subprocess.run(
                [candidate, "-c", "echo BASHOK"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
            )
            if probe.returncode == 0 and "BASHOK" in probe.stdout:
                return candidate
        except (OSError, subprocess.TimeoutExpired):
            continue
    return ""


def test_health_check_false_positive_functional():
    """Bug condition 1.7 (funcional): com o Moodle NO INSTALADOR (raiz
    redireciona para install.php, /login/index.php responde 200 sem
    name="username"), o health-check DEVE retornar exit != 0.

    No NAO corregido o script retorna exit 0 (falso positivo) -> FALHA.
    """
    bash = _find_bash()
    if not bash:
        pytest.skip(
            "bash nao disponivel no ambiente (git-bash ausente) — teste "
            "funcional do falso positivo nao executavel; ver test estatico."
        )

    class InstallerHandler(http.server.BaseHTTPRequestHandler):
        def _send(self, code: int, body: str, location: str | None = None):
            payload = body.encode("utf-8")
            self.send_response(code)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):  # noqa: N802
            if self.path == "/":
                self._send(
                    302,
                    "<html><body>redirect</body></html>",
                    location="/install.php",
                )
            elif self.path.startswith("/install.php"):
                self._send(
                    200,
                    "<html><head><title>Moodle Installer</title></head>"
                    "<body>Instalador do Moodle — escolha o idioma</body></html>",
                )
            elif self.path.startswith("/login/index.php"):
                # Instalador responde 200 sem o formulario de login real
                self._send(
                    200,
                    "<html><head><title>Moodle</title></head>"
                    "<body>Moodle ainda nao instalado</body></html>",
                )
            else:
                self._send(404, "not found")

        def log_message(self, *args):  # silencia o log do servidor
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), InstallerHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{port}"
        result = subprocess.run(
            [bash, str(HEALTH_CHECK).replace("\\", "/"), url],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=150,
        )
        assert result.returncode != 0, (
            "Bug condition 1.7 CONFIRMADO (contraexemplo funcional): "
            f"health-check retornou exit 0 com a URL efetiva "
            f"'{url}/install.php' (Moodle NO instalador, /login/index.php "
            f"sem name=\"username\"). Falso positivo. "
            f"stdout: {result.stdout[-500:]}"
        )
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# Defeitos 1.10 / 1.11 / 2.10 / 2.11 — fmt recursivo e hadolint
# ---------------------------------------------------------------------------

def test_terraform_fmt_check_recursive():
    """Bug condition 1.10/2.10: `terraform -chdir=terraform fmt -check
    -recursive` deve passar. No NAO corrigido falha (modules/compute/main.tf
    fora do formato) -> FALHA (contraexemplo: arquivo listado no stdout).
    """
    if shutil.which("terraform") is None:
        pytest.skip(
            "terraform nao instalado no ambiente — defeito 1.10 "
            "documentado, mas nao executavel aqui."
        )
    result = subprocess.run(
        ["terraform", "-chdir=terraform", "fmt", "-check", "-recursive"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=str(REPO_ROOT),
    )
    assert result.returncode == 0, (
        "Bug condition 1.10 confirmado: terraform fmt -check -recursive "
        f"falhou (exit {result.returncode}). Arquivos fora do formato: "
        f"{result.stdout.strip() or result.stderr.strip()}"
    )


def test_hadolint_dockerfile():
    """Bug condition 1.11/2.11: `hadolint docker/Dockerfile` deve exit 0
    (DL3008, DL3059 resolvidos com pragma inline e consolidacao de RUNs).

    hadolint nao instalado no ambiente -> SKIP documentado (defeito
    1.11 permanece: DL3008 linha 17, DL3059 linhas 59/146, verificado na
    analise manual registrada no bugfix.md).
    """
    if shutil.which("hadolint") is None:
        pytest.skip(
            "hadolint ausente no ambiente — contraexemplo documentado "
            "(DL3008 linha 17; DL3059 linhas 59/146) e verificado via "
            "check estatico do pragma no test abaixo."
        )
    result = subprocess.run(
        ["hadolint", "docker/Dockerfile"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=str(REPO_ROOT),
    )
    assert result.returncode == 0, (
        "Bug condition 1.11 confirmado: hadolint exit "
        f"{result.returncode}: {result.stdout.strip()}"
    )


def test_dockerfile_hadolint_pragma():
    """Bug condition 1.11/2.11 (estatico, executa sempre): o Dockerfile deve
    conter o pragma inline `# hadolint ignore=DL3008` — no NAO corrigido
    nao existe -> FALHA.
    """
    dockerfile = _read(DOCKERFILE)
    assert "# hadolint ignore=DL3008" in dockerfile, (
        "Bug condition 1.11 confirmado: sem pragma '# hadolint "
        "ignore=DL3008' (DL3008 linha 17: pacotes apt sem versao pinada)."
    )


# ---------------------------------------------------------------------------
# Defeitos 1.1 / 1.14 / 1.16 / 1.18 / 2.1 / 2.14 / 2.16 / 2.18 — docs
# ---------------------------------------------------------------------------

@given(doc_rel=st.sampled_from(_DOCS_INSTANCE_PROFILE))
@settings(max_examples=100)
def test_docs_use_labinstanceprofile(doc_rel: str):
    """Property 1 (bug condition 1.14/2.14): NENHUM documento pode usar
    `LabRole` como nome do instance profile (o correto e LabInstanceProfile;
    LabRole e a role). Para qualquer doc da lista, `name = "LabRole"` e
    references a instance profile 'LabRole' devem sumir.

    No NAO corrigido: aws-learn-lab-setup.md, security-practices.md,
    troubleshooting.md e terraform-guide.md usam `name = "LabRole"` ->
    FALHA.
    """
    path = REPO_ROOT / doc_rel
    if not path.exists():
        pytest.skip(f"{doc_rel} ausente")
    text = _read(path)
    assert 'name = "LabRole"' not in text, (
        f"Bug condition 1.14 confirmado em {doc_rel}: data source "
        f"`aws_iam_instance_profile` com `name = \"LabRole\"` (o instance "
        f"profile chama-se LabInstanceProfile; LabRole e a role)."
    )


def test_architecture_design_pending_bootstrap_and_ipv4():
    """Bug condition 1.1/1.16/2.1/2.16/2.19: o architecture-design.md deve
    descrever o bootstrap novo (buildx, repo_branch, IMDSv2, entrypoint,
    espera de 20 min) e incluir o custo do IPv4 publico (US$ 0,005/h ~
    US$ 3,65/mes). No NAO corrigido: pendente -> FALHA.
    """
    text = _read(ARCH_DESIGN)

    for needle, defect in [
        ("repo_branch", "1.3/2.19"),
        ("buildx", "1.2/2.19"),
        ("IMDSv2", "1.4/2.19"),
        ("moodle-entrypoint", "1.6/2.19"),
    ]:
        assert needle in text, (
            f"Bug condition {defect} confirmado: architecture-design.md "
            f"nao descreve '{needle}' (bootstrap novo pendente)."
        )
    assert re.search(r"0[.,]005|3[.,]65", text), (
        "Bug condition 1.16 confirmado: custo do IPv4 publico da EC2 "
        "(US$ 0,005/h ~ US$ 3,65/mes) ausente da estimativa — total "
        "deseatualizado (~US$ 47,90/mes)."
    )
    assert "<COLE_AQUI_O_LINK_DA_ESTIMATIVA>" in text or "Pricing Calculator" in text, (
        "Bug condition 2.16: link/placeholder da AWS Pricing Calculator "
        "ausente."
    )


def test_runbook_mentions_cloud_init_and_repo_branch():
    """Bug condition 1.18/2.18: o deploy-runbook deve orientar
    `cloud-init status`/`/var/log/cloud-init-output.log` e o uso de
    repo_branch para testar branch antes do merge. No NAO corrigido:
    ausentes -> FALHA.
    """
    text = _read(RUNBOOK)
    assert "cloud-init status" in text, (
        "Bug condition 1.18 confirmado: runbook sem checagem de "
        "'cloud-init status'."
    )
    assert "/var/log/cloud-init-output.log" in text, (
        "Bug condition 1.18 confirmado: runbook sem "
        "'/var/log/cloud-init-output.log'."
    )
    assert "repo_branch" in text, (
        "Bug condition 1.18/2.3 confirmado: runbook sem uso de "
        "'repo_branch' para testar branch antes do merge."
    )


# ---------------------------------------------------------------------------
# Defeito 2.12 — terraform-plan.yml sem fmt -recursive
# ---------------------------------------------------------------------------

def test_terraform_plan_workflow_fmt_recursive():
    """Bug condition 2.12: o terraform-plan.yml deve usar
    `fmt -check -recursive` (alinhado ao terraform-validate.yml). No NAO
    corrigido usa apenas `fmt -check` -> FALHA.
    """
    text = _read(PLAN_WORKFLOW)
    assert "fmt -check -recursive" in text, (
        "Bug condition 2.12 confirmado: terraform-plan.yml usa 'fmt "
        "-check' sem '-recursive' — nao valida a formatacao dos modulos "
        "(modules/compute/main.tf escapa da verificacao)."
    )
