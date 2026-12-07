"""
Property-based and example-based tests for the Terraform Plan workflow
(.github/workflows/terraform-plan.yml).

Feature: moodle-docker-aws-challenge, Property 5 / 6

- Property 5 (plan workflow nunca aplica): nenhum comando ``run:`` do
  workflow contem a sequencia ``terraform apply``; toda referencia a
  secret usa ``${{ secrets.* }}`` (nunca literal); todo step tem ``name:``;
  o gatilho ``workflow_dispatch`` esta presente; os steps executam na
  ordem fmt -check -> init -> validate -> plan.
- Property 6 (round-trip de YAML): para o workflow,
  yaml.safe_load -> yaml.safe_dump -> yaml.safe_load produz uma estrutura
  equivalente a original.

Hypothesis generators: strings arbitras contendo ``terraform apply`` sao
sempre detectadas pelo verificador (contraexemplos), enquanto os runs
reais do workflow jamais o sao; flags de serializacao variadas preservam
a estrutura no round-trip.
"""

import re
from functools import lru_cache
from pathlib import Path

from hypothesis import assume, given, settings
from hypothesis import strategies as st

import yaml

# Feature: moodle-docker-aws-challenge, Property 5/6

_REPO_ROOT = Path(__file__).parent.parent
_WORKFLOW_PATH = _REPO_ROOT / ".github" / "workflows" / "terraform-plan.yml"

# Sequencia proibida em qualquer run: (norma de espacos entre terraform e apply)
_APPLY_PATTERN = re.compile(r"terraform\s+apply", re.IGNORECASE)

# Expressao de interpolacao completa do GitHub Actions: ${{ ... }}
_EXPRESSION_RE = re.compile(r"\$\{\{\s*([^}]+?)\s*\}\}")

# Referencia valida de secret: ${{ secrets.NAME }}
_SECRET_REF_RE = re.compile(
    r"^\$\{\{\s*secrets\.[A-Za-z_][A-Za-z0-9_]*\s*\}\}$"
)

# Secrets esperados do repositorio (Learn Lab + TF_VAR_*)
_EXPECTED_SECRETS = [
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "TF_VAR_DB_PASSWORD",
    "TF_VAR_DB_USERNAME",
    "TF_VAR_EC2_PUBLIC_KEY",
    "TF_VAR_SSH_ALLOWED_CIDR",
    "TF_VAR_MOODLE_PASSWORD",
    "TF_VAR_REPO_URL",
]

# Stages obrigatorios, em ordem de execucao
_ORDERED_STAGES = ["fmt -check", "init", "validate", "plan"]


# ---------------------------------------------------------------------------
# Helpers de carregamento e analise
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def workflow_text() -> str:
    """Conteudo bruto do terraform-plan.yml."""
    return _WORKFLOW_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def workflow_doc() -> dict:
    """Documento YAML parseado do workflow."""
    return yaml.safe_load(workflow_text())


def workflow_triggers(doc: dict) -> dict:
    """Bloco de gatilhos; tolera o PyYAML resolver ``on`` como booleano."""
    return doc.get("on", doc.get(True, {})) or {}


def all_steps(doc: dict) -> list:
    """Todos os steps de todos os jobs, na ordem declarada."""
    steps = []
    for job in (doc.get("jobs") or {}).values():
        steps.extend(job.get("steps") or [])
    return steps


def run_scripts(doc: dict) -> list:
    """Todos os valores ``run:`` (strings) dos steps, na ordem."""
    return [
        step["run"]
        for step in all_steps(doc)
        if isinstance(step.get("run"), str)
    ]


def contains_apply(run: str) -> bool:
    """Verificador puro: True se o run contem ``terraform apply``."""
    return _APPLY_PATTERN.search(run) is not None


def all_secret_names_in_text(text: str) -> list:
    """Nomes de secrets esperados que aparecem no texto bruto."""
    return [
        name for name in _EXPECTED_SECRETS if name in text
    ]


def secret_name_outside_expression(text: str, name: str) -> bool:
    """True se ``name`` aparece fora de uma referencia ``${{ secrets.* }}``."""
    for match in _EXPRESSION_RE.finditer(text):
        if name in match.group(0):
            return False
    # Sem referencia interpolada, mas o nome aparece literalmente.
    return name in text


def stage_positions(runs: list) -> dict:
    """Indice do primeiro run que menciona cada stage obrigatorio."""
    positions = {}
    for stage in _ORDERED_STAGES:
        for index, run in enumerate(runs):
            if stage in run:
                positions[stage] = index
                break
    return positions


# ---------------------------------------------------------------------------
# Property 5: Plan workflow nunca aplica
# Feature: moodle-docker-aws-challenge, Property 5
# Validates: Requirements 4.3, 4.5, 4.6, 4.9
# ---------------------------------------------------------------------------


@given(
    prefix=st.text(min_size=0, max_size=32),
    separator=st.sampled_from([" ", "  ", "\t", "\n"]),
    suffix=st.text(min_size=0, max_size=32),
)
@settings(max_examples=100, deadline=None)
def test_property5_detector_flags_any_apply(prefix, separator, suffix):
    """
    Property 5 (gerador Hypothesis): qualquer run construido com a
    sequencia ``terraform <sep> apply`` — em qualquer contexto de texto —
    e detectado pelo verificador (contraexemplo de vazamento de apply).
    """
    forged = f"{prefix}terraform{separator}apply{suffix}"
    assume("terraform" not in prefix and "apply" not in prefix)
    assert contains_apply(forged), (
        f"Detector failed to flag a forged 'terraform apply' in {forged!r}."
    )


@given(run=st.sampled_from(run_scripts(workflow_doc())))
@settings(max_examples=100, deadline=None)
def test_property5_runs_never_contain_apply(run):
    """Property 5: nenhum run: do workflow contem ``terraform apply``."""
    assert not contains_apply(run), (
        f"The workflow run contains 'terraform apply': {run!r}."
    )


def test_property5_no_apply_anywhere_in_workflow():
    """Property 5 (exemplo): a sequencia ``terraform apply`` nao ocorre no
    arquivo, nem em runs, comments ou nomes de steps."""
    assert _APPLY_PATTERN.search(workflow_text()) is None, (
        "The sequence 'terraform apply' must never appear in "
        "terraform-plan.yml."
    )


@given(secret_name=st.sampled_from(_EXPECTED_SECRETS))
@settings(max_examples=100, deadline=None)
def test_property5_secret_references_use_interpolation(secret_name):
    """
    Property 5: cada secret esperado, quando presente no workflow, aparece
    apenas dentro de ``${{ secrets.<NAME> }}`` — nunca como literal.
    """
    text = workflow_text()
    assume(secret_name in all_secret_names_in_text(text))
    assert not secret_name_outside_expression(text, secret_name), (
        f"Secret '{secret_name}' appears outside a "
        f"${{{{ secrets.* }}}} expression."
    )


@given(expr=st.sampled_from(_EXPRESSION_RE.findall(workflow_text())))
@settings(max_examples=100, deadline=None)
def test_property5_every_expression_is_secret_ref(expr):
    """Property 5: toda expressao ``${{ ... }}`` do workflow e uma
    referencia ``secrets.<NAME>`` — nada de contexto/literal inline."""
    assert re.match(r"^secrets\.[A-Za-z_][A-Za-z0-9_]*$", expr), (
        f"Expression {expr!r} is not a 'secrets.<NAME>' reference."
    )


@given(step=st.sampled_from(all_steps(workflow_doc())))
@settings(max_examples=100, deadline=None)
def test_property5_every_step_is_named(step):
    """Property 5: todo step do job de plan tem ``name:`` definido."""
    name = step.get("name")
    assert isinstance(name, str) and name.strip(), (
        f"Step without a 'name:': {step!r}."
    )


@given(
    earlier=st.sampled_from(_ORDERED_STAGES),
    later=st.sampled_from(_ORDERED_STAGES),
)
@settings(max_examples=100, deadline=None)
def test_property5_stages_run_in_declared_order(earlier, later):
    """
    Property 5: para qualquer par de stages (i, j) com i < j na ordem
    declarada, o run do stage i precede o run do stage j.
    """
    assume(_ORDERED_STAGES.index(earlier) < _ORDERED_STAGES.index(later))
    runs = run_scripts(workflow_doc())
    positions = stage_positions(runs)
    for stage in _ORDERED_STAGES:
        assert stage in positions, (
            f"Mandatory stage '{stage}' is missing from the workflow runs."
        )
    assert positions[earlier] < positions[later], (
        f"Stage '{earlier}' must run before '{later}' "
        f"(got {positions[earlier]} vs {positions[later]})."
    )


def test_property5_workflow_dispatch_trigger_present():
    """Property 5 (exemplo): o gatilho ``workflow_dispatch`` esta presente
    (execucao manual, nunca automatica em push)."""
    triggers = workflow_triggers(workflow_doc())
    assert "workflow_dispatch" in triggers, (
        "The plan workflow must be triggered via workflow_dispatch only."
    )
    assert "push" not in triggers, (
        "The plan workflow must not run automatically on push."
    )


def test_property5_expected_steps_present():
    """Property 5 (exemplo): os steps obrigatorios (checkout, credenciais,
    setup, fmt -check, init, validate, plan) existem e na ordem correta."""
    runs = run_scripts(workflow_doc())
    positions = stage_positions(runs)
    ordered = [positions[stage] for stage in _ORDERED_STAGES]
    assert ordered == sorted(ordered), (
        f"Terraform stages are out of order: {positions}."
    )
    assert any("plan" in run for run in runs), "No 'terraform plan' run."
    steps = all_steps(workflow_doc())
    assert any("actions/checkout" in str(s.get("uses", "")) for s in steps), (
        "Missing actions/checkout step."
    )
    assert any(
        "configure-aws-credentials" in str(s.get("uses", "")) for s in steps
    ), "Missing aws-actions/configure-aws-credentials step."
    assert any(
        "setup-terraform" in str(s.get("uses", "")) for s in steps
    ), "Missing hashicorp/setup-terraform step."


# ---------------------------------------------------------------------------
# Property 6: Round-trip de YAML
# Feature: moodle-docker-aws-challenge, Property 6
# Validates: Requirements 4.3
# ---------------------------------------------------------------------------


@given(
    sort_keys=st.booleans(),
    default_flow_style=st.booleans(),
    width=st.sampled_from([40, 80, 4096]),
)
@settings(max_examples=100, deadline=None)
def test_property6_yaml_round_trip(sort_keys, default_flow_style, width):
    """
    Property 6: para qualquer combinacao de flags de serializacao,
    yaml.safe_load -> yaml.safe_dump -> yaml.safe_load reproduz o
    documento original do workflow de forma equivalente.
    """
    original = workflow_doc()
    dumped = yaml.safe_dump(
        original,
        sort_keys=sort_keys,
        default_flow_style=default_flow_style,
        width=width,
        allow_unicode=True,
    )
    reparsed = yaml.safe_load(dumped)
    assert reparsed == original, (
        "YAML round-trip produced a non-equivalent structure for "
        f"sort_keys={sort_keys}, default_flow_style={default_flow_style}."
    )


def test_property6_workflow_is_valid_yaml_with_expected_keys():
    """Property 6 (exemplo): o workflow parseia como YAML valido e expoe as
    chaves estruturais esperadas (name, on, jobs.plan.steps nao vazio)."""
    doc = workflow_doc()
    assert isinstance(doc, dict), "Workflow did not parse into a mapping."
    assert doc.get("name") == "Terraform Plan"
    assert "jobs" in doc and "plan" in doc["jobs"]
    steps = doc["jobs"]["plan"].get("steps") or []
    assert len(steps) >= 5, "Plan job has fewer steps than expected."
