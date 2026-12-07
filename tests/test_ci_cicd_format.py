"""
Expected Behavior — CI/CD, formato e higiene do repositório.

# Feature: moodle-correcoes-entrega, Property 4

Valida os critérios 2.10, 2.12, 2.13, 2.15 e 2.17 do bugfix.md (e preserva
3.5 e 3.11):

  - 2.10: `terraform -chdir=terraform fmt -check -recursive` passa;
  - 2.11/2.12: hadolint passa no MESMO modo do CI (Dockerfile por stdin) e o
         terraform-plan.yml usa `fmt -check -recursive`, nunca `apply`;
  - 3.11: os gatilhos de todos os workflows continuam iguais aos do template
         (branch `main`), e todo step tem `name:` (3.5);
  - 2.13: `.gitattributes` força `*.sh text eol=lf` e nenhum .sh tem CRLF;
  - 2.15: nenhum `plan_full.txt` existe/é versionado e o `.gitignore` cobre
         `plan_full.txt` e `*.plan.txt` em qualquer pasta;
  - 2.17: state e plano do Terraform nunca são versionados (são ignorados).

Ferramentas ausentes (terraform, hadolint, Docker) geram skip documentado.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
WORKFLOW_FILES = sorted(p.name for p in WORKFLOWS.glob("*.yml"))
PLAN_WORKFLOW = WORKFLOWS / "terraform-plan.yml"
# Workflows que o template já entrega prontos (gatilhos não podem mudar). O
# terraform-plan.yml é um esboço com `on: {}` no template: o gatilho dele é
# implementado pelo aluno (workflow_dispatch) e verificado em teste próprio.
TEMPLATE_READY_WORKFLOWS = ["docker-lint.yml", "health-check.yml", "terraform-validate.yml"]
DOCKERFILE = REPO_ROOT / "docker" / "Dockerfile"


def _run(args, **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace",
        cwd=str(REPO_ROOT), **kwargs,
    )


def _triggers(workflow: dict):
    # PyYAML interpreta a chave `on:` como o booleano True.
    return workflow.get("on", workflow.get(True))


def _load_workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _template_workflow(name: str):
    """Workflow como está no template (branch `main`), ou None."""
    result = _run(["git", "show", f"main:.github/workflows/{name}"], timeout=30)
    if result.returncode != 0:
        return None
    return yaml.safe_load(result.stdout)


def _git_available() -> bool:
    return shutil.which("git") is not None and _run(["git", "rev-parse"], timeout=30).returncode == 0


# ---------------------------------------------------------------------------
# Property 4 — workflows
# ---------------------------------------------------------------------------


@settings(max_examples=100)
@given(name=st.sampled_from(TEMPLATE_READY_WORKFLOWS))
def test_property4_workflow_triggers_match_template(name):
    """Property 4 (AC 3.11): para qualquer workflow que o template entrega
    pronto, os gatilhos são exatamente os do template."""
    template = _template_workflow(name)
    if template is None:
        pytest.skip("branch `main` (template) indisponível neste clone")
    assert _triggers(_load_workflow(name)) == _triggers(template), (
        f"{name}: gatilhos alterados em relação ao template"
    )


@settings(max_examples=100)
@given(name=st.sampled_from(WORKFLOW_FILES))
def test_property4_every_step_is_named(name):
    """Property 4 (AC 3.5): todo step de todo job tem `name:` não vazio."""
    for job_name, job in (_load_workflow(name).get("jobs") or {}).items():
        for index, step in enumerate(job.get("steps") or []):
            assert str(step.get("name", "")).strip(), f"{name}/{job_name} step {index} sem name"


@settings(max_examples=100)
@given(name=st.sampled_from(WORKFLOW_FILES))
def test_property4_job_level_if_never_uses_hashfiles(name):
    """Property 4 (AC 2.12): `hashFiles()` não existe no `if:` de um job (só
    nos steps). Com ele, o GitHub rejeita o arquivo e a execução termina em
    failure sem nenhum job — foi o que aconteceu com o terraform-validate.yml
    no primeiro push para a `main` (07/12/2026)."""
    for job_name, job in (_load_workflow(name).get("jobs") or {}).items():
        assert "hashFiles" not in str(job.get("if", "")), (
            f"{name}/{job_name}: hashFiles() no if do job invalida o workflow"
        )


def test_dockerfile_avoids_implementation_defined_cp_r():
    """hadolint 2.16.1 (07/12/2026) reprova `cp -r` com o SC2336: o
    comportamento do -r varia entre implementações; o portátil é -R."""
    offending = re.findall(r"\bcp\s+-r\b[^\n]*", DOCKERFILE.read_text(encoding="utf-8"))
    assert not offending, f"cp -r no Dockerfile (SC2336): {offending}"


def test_plan_workflow_checks_format_recursively_and_never_applies():
    workflow = _load_workflow("terraform-plan.yml")
    assert set(_triggers(workflow)) == {"workflow_dispatch"}
    runs = [
        str(step.get("run", ""))
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
    ]
    assert any("fmt -check -recursive" in run for run in runs), "plan sem `fmt -check -recursive`"
    assert any(re.search(r"terraform\b.*\bplan\b", run) for run in runs)
    assert not any(re.search(r"terraform\b.*\b(apply|destroy)\b", run) for run in runs), (
        "o workflow de plan nunca pode aplicar nem destruir"
    )


def test_validate_and_plan_use_the_same_format_check():
    validate = (WORKFLOWS / "terraform-validate.yml").read_text(encoding="utf-8")
    assert "fmt -check -recursive" in validate
    assert "fmt -check -recursive" in PLAN_WORKFLOW.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# AC 2.10 / 2.11 — ferramentas reais
# ---------------------------------------------------------------------------


def test_terraform_fmt_check_recursive_passes():
    if shutil.which("terraform") is None:
        pytest.skip("terraform não instalado")
    result = _run(["terraform", "-chdir=terraform", "fmt", "-check", "-recursive"], timeout=120)
    assert result.returncode == 0, f"arquivos fora do formato:\n{result.stdout}{result.stderr}"


def _hadolint_command():
    if shutil.which("hadolint"):
        return ["hadolint", "-"]
    if shutil.which("docker"):
        probe = _run(["docker", "image", "inspect", "hadolint/hadolint"], timeout=60)
        if probe.returncode == 0:
            return ["docker", "run", "--rm", "-i", "hadolint/hadolint"]
    return None


def test_hadolint_passes_in_ci_mode():
    """Mesmo modo do docker-lint.yml: Dockerfile pela entrada padrão."""
    command = _hadolint_command()
    if command is None:
        pytest.skip("hadolint indisponível (nem binário nem imagem hadolint/hadolint local)")
    result = _run(command, input=DOCKERFILE.read_text(encoding="utf-8"), timeout=180)
    assert result.returncode == 0, f"hadolint reprovou o Dockerfile:\n{result.stdout}{result.stderr}"


# ---------------------------------------------------------------------------
# AC 2.13 — fim de linha dos scripts
# ---------------------------------------------------------------------------


def test_gitattributes_forces_lf_for_shell_scripts():
    attributes = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert re.search(r"^\*\.sh\s+text\s+eol=lf\s*$", attributes, re.MULTILINE)


SHELL_SCRIPTS = sorted(
    p.relative_to(REPO_ROOT).as_posix()
    for p in REPO_ROOT.rglob("*.sh")
    if not any(part.startswith(".") for part in p.relative_to(REPO_ROOT).parts)
)


@settings(max_examples=100)
@given(script=st.sampled_from(SHELL_SCRIPTS))
def test_property4_shell_scripts_have_lf_only(script):
    """Property 4 (AC 2.13): qualquer .sh do repositório usa só LF."""
    assert b"\r" not in (REPO_ROOT / script).read_bytes(), f"{script} tem CRLF"
    if _git_available():
        attribute = _run(["git", "check-attr", "eol", "--", script], timeout=30).stdout
        assert attribute.strip().endswith("eol: lf"), attribute


# ---------------------------------------------------------------------------
# AC 2.15 / 2.17 — artefatos do Terraform fora do git
# ---------------------------------------------------------------------------

_STEM = st.from_regex(r"[a-z][a-z0-9_-]{0,15}", fullmatch=True)
_FOLDER = st.sampled_from(["", "terraform/", "docs/", "terraform/modules/compute/"])


@settings(max_examples=100, deadline=None)
@given(folder=_FOLDER, stem=_STEM)
def test_property4_plan_text_files_are_always_ignored(folder, stem):
    """Property 4 (AC 2.15): `plan_full.txt` e qualquer `*.plan.txt`, em
    qualquer pasta, são ignorados pelo git."""
    if not _git_available():
        pytest.skip("git indisponível")
    for path in (f"{folder}plan_full.txt", f"{folder}{stem}.plan.txt"):
        result = _run(["git", "check-ignore", "-q", "--no-index", "--", path], timeout=30)
        assert result.returncode == 0, f"{path} não é ignorado pelo .gitignore"


def test_no_plan_full_txt_in_the_repository():
    assert not (REPO_ROOT / "plan_full.txt").exists()
    assert not (REPO_ROOT / "terraform" / "plan_full.txt").exists()
    if _git_available():
        tracked = _run(["git", "ls-files", "--", "*plan_full.txt", "*.plan.txt"], timeout=30).stdout
        assert tracked.strip() == "", f"plano versionado: {tracked}"


@pytest.mark.parametrize(
    "path",
    ["terraform/terraform.tfstate", "terraform/terraform.tfstate.backup", "terraform/tfplan", "terraform/terraform.tfvars"],
)
def test_terraform_state_plan_and_tfvars_are_never_versioned(path):
    if not _git_available():
        pytest.skip("git indisponível")
    assert _run(["git", "check-ignore", "-q", "--no-index", "--", path], timeout=30).returncode == 0
    assert _run(["git", "ls-files", "--error-unmatch", "--", path], timeout=30).returncode != 0, (
        f"{path} está versionado"
    )
