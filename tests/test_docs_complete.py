"""
Expected Behavior — Documentação completa e correta.

# Feature: moodle-correcoes-entrega, Property 5

Valida os critérios 2.1, 2.14, 2.16, 2.18, 2.19 e 2.20 do bugfix.md:

  - 2.1/2.19: docs/architecture-design.md existe, não tem `<!-- TODO:`,
         descreve o bootstrap novo e registra na seção Segurança a limitação
         das senhas no user data e no terraform.tfstate;
  - 2.14: o instance profile é sempre chamado de LabInstanceProfile (a role é
         LabRole) — nenhum exemplo `name = "LabRole"` em data source;
  - 2.16: o custo inclui o IPv4 público e referencia a AWS Pricing Calculator;
  - 2.18: o runbook cobre `cloud-init status`, /var/log/cloud-init-output.log,
         "Get system log" e `repo_branch`;
  - 2.20: todo item marcado como resolvido no CORRECOES.md aponta para um
         commit que existe no repositório.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parent.parent
DESIGN = REPO_ROOT / "docs" / "architecture-design.md"
RUNBOOK = REPO_ROOT / "docs" / "deploy-runbook.md"
CORRECOES = REPO_ROOT / "CORRECOES.md"

# Documentos que falam do instance profile (o template do professor,
# docs/architecture-design-template.md, fica de fora: não é editado).
INSTANCE_PROFILE_DOCS = [
    "CHALLENGE.md",
    "README.md",
    "docs/architecture-design.md",
    "docs/architecture.md",
    "docs/aws-learn-lab-setup.md",
    "docs/deploy-runbook.md",
    "docs/security-practices.md",
    "docs/terraform-guide.md",
    "docs/troubleshooting.md",
]

_WRONG_DATA_SOURCE_RE = re.compile(r'name\s*=\s*"LabRole"')
_HASH_RE = re.compile(r"`([0-9a-f]{7,40})`")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, heading: str) -> str:
    """Conteúdo de uma seção `## heading` até a próxima seção de mesmo nível."""
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    assert match, f"seção '## {heading}' ausente"
    return match.group(1)


def wrong_instance_profile_lines(text: str) -> list:
    """Linhas que chamam o instance profile de LabRole sem citar o nome certo."""
    wrong = []
    for number, line in enumerate(text.splitlines(), start=1):
        if _WRONG_DATA_SOURCE_RE.search(line):
            wrong.append((number, line.strip()))
        elif (
            "instance profile" in line.lower()
            and "LabRole" in line
            and "LabInstanceProfile" not in line
        ):
            wrong.append((number, line.strip()))
    return wrong


def resolved_items(text: str) -> list:
    """Itens `### - [x] N. título` do CORRECOES.md com o corpo de cada um."""
    parts = re.split(r"^(### - \[[ x]\] .*)$", text, flags=re.MULTILINE)
    items = []
    for heading, body in zip(parts[1::2], parts[2::2]):
        if heading.startswith("### - [x]"):
            body = body.split("\n---")[0]
            items.append((heading, body))
    return items


# ---------------------------------------------------------------------------
# Property 5 — instance profile
# ---------------------------------------------------------------------------


@settings(max_examples=100)
@given(doc=st.sampled_from(INSTANCE_PROFILE_DOCS))
def test_property5_instance_profile_is_labinstanceprofile(doc):
    """Property 5 (AC 2.14): em qualquer documento, o instance profile é o
    LabInstanceProfile — nunca `name = "LabRole"` no data source."""
    text = _read(REPO_ROOT / doc)
    assert wrong_instance_profile_lines(text) == [], (
        f"{doc}: instance profile chamado de LabRole: {wrong_instance_profile_lines(text)}"
    )


@settings(max_examples=100)
@given(prefix=st.text(max_size=30), suffix=st.text(max_size=30))
def test_property5_wrong_data_source_example_is_always_detected(prefix, suffix):
    """Property 5 (AC 2.14): o exemplo errado é detectado em qualquer contexto."""
    line = (prefix + 'data "aws_iam_instance_profile" "lab" { name = "LabRole" }' + suffix).replace("\n", " ")
    assert wrong_instance_profile_lines(line)


def test_terraform_code_uses_labinstanceprofile():
    variables = _read(REPO_ROOT / "terraform" / "modules" / "compute" / "variables.tf")
    assert re.search(r'default\s*=\s*"LabInstanceProfile"', variables)


# ---------------------------------------------------------------------------
# AC 2.1 / 2.16 / 2.19 — architecture-design.md
# ---------------------------------------------------------------------------


def test_architecture_design_exists_without_todo_blocks():
    assert DESIGN.exists(), "docs/architecture-design.md ausente (critério eliminatório)"
    assert "<!-- TODO:" not in _read(DESIGN)


@pytest.mark.parametrize(
    "term",
    ["buildx", "repo_branch", "IMDSv2", "MOODLE_WWWROOT", "moodle-entrypoint.sh", "install_database.php"],
)
def test_architecture_design_describes_new_bootstrap(term):
    assert term in _read(DESIGN), f"architecture-design.md não descreve `{term}`"


def test_security_section_records_secrets_limitation():
    security = section(_read(DESIGN), "Segurança").lower()
    assert "user data" in security or "user_data" in security
    assert "terraform.tfstate" in security


def test_cost_includes_public_ipv4_and_pricing_calculator():
    cost = section(_read(DESIGN), "Custo Estimado")
    assert "IPv4" in cost and "3,65" in cost
    assert "calculator.aws" in cost


# ---------------------------------------------------------------------------
# AC 2.18 — runbook
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "term",
    ["cloud-init status", "/var/log/cloud-init-output.log", "Get system log", "repo_branch"],
)
def test_runbook_covers_bootstrap_debugging(term):
    assert term in _read(RUNBOOK), f"deploy-runbook.md não menciona `{term}`"


# ---------------------------------------------------------------------------
# AC 2.20 — CORRECOES.md vinculado a commits
# ---------------------------------------------------------------------------

RESOLVED = resolved_items(_read(CORRECOES))


def test_correcoes_has_resolved_items():
    assert len(RESOLVED) >= 12, f"esperado ao menos 12 itens resolvidos, encontrado {len(RESOLVED)}"


@settings(max_examples=100, deadline=None)
@given(item=st.sampled_from(RESOLVED or [("(nenhum)", "")]))
def test_property5_every_resolved_item_points_to_an_existing_commit(item):
    """Property 5 (AC 2.20): qualquer item resolvido cita ao menos um commit,
    e todo commit citado existe no repositório."""
    heading, body = item
    hashes = _HASH_RE.findall(body)
    assert hashes, f"{heading}: item resolvido sem o hash do commit"
    if shutil.which("git") is None:
        pytest.skip("git indisponível para conferir os hashes")
    for commit in hashes:
        result = subprocess.run(
            ["git", "cat-file", "-e", f"{commit}^{{commit}}"],
            cwd=str(REPO_ROOT), capture_output=True, timeout=30,
        )
        assert result.returncode == 0, f"{heading}: commit {commit} não existe"
