"""
Expected Behavior — Health-check sem falso positivo.

# Feature: moodle-correcoes-entrega, Property 3

Valida o critério 2.7 do bugfix.md (e preserva o 3.4):

  - exit 1 quando a raiz redireciona para o instalador (`install.php`);
  - exit 1 quando /login/index.php responde 200 sem o formulário de login
    (`name="username"`), como no "Fatal error ... config.php" do instalador;
  - exit 0 SOMENTE com o Moodle instalado;
  - `set -euo pipefail`, `URL="${1:-http://localhost:8080}"`, 3 tentativas e
    30 s de intervalo preservados no script versionado.

O teste funcional executa o script real contra um servidor HTTP local. Para
não esperar 3 x 30 s a cada caso negativo, roda uma CÓPIA temporária do
script com MAX_RETRIES=1 e RETRY_DELAY=0 — a lógica de verificação é a mesma.
"""

import http.server
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
HEALTH_CHECK = REPO_ROOT / "scripts" / "health-check.sh"
SCRIPT_TEXT = HEALTH_CHECK.read_text(encoding="utf-8")

LOGIN_FORM = (
    '<form action="/login/index.php" method="post" id="login">'
    '<input type="text" name="username" id="username">'
    '<input type="password" name="password" id="password"></form>'
)
INSTALLER_LOGIN_ERROR = (
    "<b>Fatal error</b>: Uncaught Error: Failed opening required "
    "'../config.php' in /var/www/html/login/index.php"
)


# ---------------------------------------------------------------------------
# Servidor HTTP local com cenário configurável
# ---------------------------------------------------------------------------


class _Scenario:
    installed = True
    installer_path = "/install.php"
    noise = ""


class _MoodleLikeHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):  # silencia o log do servidor
        pass

    def _send(self, status, body="", headers=None):
        payload = body.encode("utf-8")
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if _Scenario.installed:
            if path in ("/", "/index.php"):
                return self._send(200, f"<title>Moodle Challenge</title>{_Scenario.noise}")
            if path == "/login/index.php":
                return self._send(200, f"<title>Log in | Moodle</title>{LOGIN_FORM}{_Scenario.noise}")
            return self._send(404, "not found")
        # Moodle NÃO instalado: raiz cai no instalador web.
        if path in ("/", "/index.php"):
            return self._send(303, "", {"Location": _Scenario.installer_path})
        if path == "/install.php":
            return self._send(200, f"<title>Installation | Moodle 4.1</title>{_Scenario.noise}")
        if path == "/login/index.php":
            return self._send(200, f"{INSTALLER_LOGIN_ERROR}{_Scenario.noise}")
        return self._send(404, "not found")


@pytest.fixture(scope="module")
def moodle_like_server():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MoodleLikeHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def fast_health_check():
    """Cópia do script com 1 tentativa e sem espera (mesma lógica)."""
    fast = SCRIPT_TEXT.replace("MAX_RETRIES=3", "MAX_RETRIES=1").replace("RETRY_DELAY=30", "RETRY_DELAY=0")
    assert fast != SCRIPT_TEXT
    with tempfile.NamedTemporaryFile(
        "w", suffix=".sh", delete=False, encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(fast)
        path = Path(handle.name)
    yield path.as_posix()
    path.unlink(missing_ok=True)


def _run(bash, script, url) -> subprocess.CompletedProcess:
    return subprocess.run(
        [bash, script, url],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )


# ---------------------------------------------------------------------------
# Property 3
# ---------------------------------------------------------------------------


@settings(max_examples=100, deadline=None)
@given(
    installed=st.booleans(),
    installer_path=st.sampled_from(["/install.php", "/install.php?lang=en", "/install.php/"]),
    noise=st.sampled_from(["", "Moodle", "username", 'id="login"', "<p>name=username</p>"]),
)
def test_property3_exit_zero_only_when_moodle_is_installed(
    installed, installer_path, noise, bash_executable, moodle_like_server, fast_health_check
):
    """Property 3 (AC 2.7): para qualquer cenário gerado, o health-check
    retorna exit 0 se e somente se o Moodle está instalado — o instalador
    (HTTP 200 e a palavra "Moodle" no corpo) nunca passa."""
    _Scenario.installed = installed
    _Scenario.installer_path = installer_path
    _Scenario.noise = noise
    result = _run(bash_executable, fast_health_check, moodle_like_server)
    assert (result.returncode == 0) == installed, (
        f"installed={installed} path={installer_path!r} noise={noise!r} "
        f"exit={result.returncode}\n{result.stdout[-800:]}"
    )


def test_installer_failure_is_reported_as_installer(bash_executable, moodle_like_server, fast_health_check):
    _Scenario.installed, _Scenario.installer_path, _Scenario.noise = False, "/install.php", ""
    result = _run(bash_executable, fast_health_check, moodle_like_server)
    assert result.returncode == 1
    assert "install.php" in result.stdout


# ---------------------------------------------------------------------------
# AC 3.4 — invariantes do script versionado
# ---------------------------------------------------------------------------


def test_script_keeps_baseline_settings():
    assert "set -euo pipefail" in SCRIPT_TEXT
    assert 'URL="${1:-http://localhost:8080}"' in SCRIPT_TEXT
    assert re.search(r"^MAX_RETRIES=3$", SCRIPT_TEXT, re.MULTILINE)
    assert re.search(r"^RETRY_DELAY=30$", SCRIPT_TEXT, re.MULTILINE)


def test_script_checks_effective_url_and_login_form():
    assert "%{url_effective}" in SCRIPT_TEXT
    assert "install.php" in SCRIPT_TEXT
    assert "name=\"username" in SCRIPT_TEXT
    assert b"\r" not in HEALTH_CHECK.read_bytes()
