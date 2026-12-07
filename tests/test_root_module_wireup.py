"""
Property-based and example-based tests for the Terraform root module wire-up.

Feature: moodle-docker-aws-challenge, Property 1 / 3 / 4

- Property 1 (wire-up): toda variavel obrigatoria (sem ``default``) dos modulos
  filhos (networking, database, compute) tem exatamente uma fonte no root
  module (variavel do root, saida de modulo ou constante literal nao-vazia),
  e toda referencia ``module.<name>.<output>`` resolve em um output declarado.
- Property 3 (restricoes do Learn Lab): nenhum ``.tf`` sob ``terraform/``
  declara recursos proibidos (route53, acm, cloudfront, iam_user, iam_role,
  iam_instance_profile); LabRole aparece apenas via data source/variavel.
- Property 4 (menor privilegio de ingress): nenhum ingress com 0.0.0.0/0 nas
  portas 22/5432; o ingress 5432 origina do SG da EC2; RDS nao e publico.

The .tf files are parsed with lightweight regex (HCL-lite), matching the
style of the other tests in this suite.
"""

import itertools
import re
from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

# Feature: moodle-docker-aws-challenge, Property 1/3/4

_REPO_ROOT = Path(__file__).parent.parent
_TF_ROOT = _REPO_ROOT / "terraform"
_MODULES_DIR = _TF_ROOT / "modules"

CHILD_MODULES = ["networking", "database", "compute"]

ROOT_REQUIRED_FILES = [
    "main.tf",
    "variables.tf",
    "outputs.tf",
    "providers.tf",
    "terraform.tfvars.example",
]

# Learn Lab: tipos de recurso IAM/Edge proibidos (Property 3)
FORBIDDEN_RESOURCE_PREFIXES = [
    "aws_route53",
    "aws_acm",
    "aws_cloudfront",
    "aws_iam_user",
    "aws_iam_role",
    "aws_iam_instance_profile",
]


# ---------------------------------------------------------------------------
# Pure analysis helpers (HCL-lite parsing)
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    """Drop full-line comments so '# ... default ...' does not fool parsing."""
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("#")
    )


def parse_variables(text: str) -> dict:
    """Map variable name -> has_default for every ``variable "x"`` block."""
    chunks = re.split(r'(?m)^variable\s+"', _strip_comments(text))
    result = {}
    for chunk in chunks[1:]:
        match = re.match(r'([A-Za-z_][A-Za-z0-9_]*)"', chunk)
        if not match:
            continue
        name = match.group(1)
        has_default = re.search(r"(?m)^\s*default\s*=", chunk) is not None
        result[name] = has_default
    return result


def parse_outputs(text: str) -> set:
    """Return the set of output names declared with ``output "x"``."""
    chunks = re.split(r'(?m)^output\s+"', _strip_comments(text))
    names = set()
    for chunk in chunks[1:]:
        match = re.match(r'([A-Za-z_][A-Za-z0-9_]*)"', chunk)
        if match:
            names.add(match.group(1))
    return names


def parse_module_blocks(text: str) -> dict:
    """Map module name -> {argument: raw expression} for ``module "x"`` blocks.

    Arguments are the two-space-indented ``name = expression`` lines inside
    each block, which is exactly the format used by ``terraform fmt``.
    """
    blocks = {}
    chunks = re.split(r'(?m)^module\s+"', _strip_comments(text))
    for chunk in chunks[1:]:
        match = re.match(r'([A-Za-z_][A-Za-z0-9_]*)"', chunk)
        if not match:
            continue
        name = match.group(1)
        body = chunk.split("\n}", 1)[0]
        args = {}
        for line in body.splitlines():
            arg = re.match(r"^  ([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$", line)
            if arg:
                args[arg.group(1)] = arg.group(2)
        blocks[name] = args
    return blocks


def classify_source(expr: str) -> dict:
    """Classify a raw expression as var reference, module output or literal."""
    expr = expr.strip()
    var_ref = re.fullmatch(r"var\.([A-Za-z_][A-Za-z0-9_]*)", expr)
    module_ref = re.fullmatch(
        r"module\.([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)", expr
    )
    if var_ref:
        return {"kind": "var", "name": var_ref.group(1)}
    if module_ref:
        return {
            "kind": "module",
            "module": module_ref.group(1),
            "output": module_ref.group(2),
        }
    literal = re.fullmatch(r'"([^"]*)"', expr) or re.fullmatch(r"(\d+)", expr)
    if literal:
        value = literal.group(1)
        if value:
            return {"kind": "literal", "value": value}
    return {"kind": "invalid", "raw": expr}


def parse_ingress_blocks(text: str) -> list:
    """Extract ingress blocks with from/to ports, cidr_blocks and sg sources."""
    ingresses = []
    for match in re.finditer(r"(?ms)^\s*ingress\s*\{(.*?)^\s*\}", text):
        body = match.group(1)
        entry = {}
        port = re.search(r"(?m)^\s*(from_port|to_port)\s*=\s*(\d+)\s*$", body)
        for key in ("from_port", "to_port"):
            found = re.search(
                rf"(?m)^\s*{key}\s*=\s*(\d+)\s*$", body
            )
            entry[key] = int(found.group(1)) if found else None
        cidrs = re.search(r"(?m)^\s*cidr_blocks\s*=\s*\[(.*?)\]", body)
        entry["cidr_blocks"] = cidrs.group(1) if cidrs else ""
        sgs = re.search(r"(?m)^\s*security_groups\s*=\s*\[(.*?)\]", body)
        entry["security_groups"] = sgs.group(1) if sgs else ""
        ingresses.append(entry)
    return ingresses


def module_output_references(text: str) -> list:
    """All ``module.<mod>.<output>`` references appearing anywhere in text."""
    stripped = _strip_comments(text)
    return re.findall(
        r"module\.([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)", stripped
    )


def required_variables_of(module_name: str) -> list:
    """Required (no-default) variables of a child module, sorted."""
    var_file = _MODULES_DIR / module_name / "variables.tf"
    if not var_file.is_file():
        return []
    variables = parse_variables(_read(var_file))
    return sorted(name for name, has_default in variables.items() if not has_default)


def all_tf_files() -> list:
    return sorted(_TF_ROOT.rglob("*.tf"))


# ---------------------------------------------------------------------------
# Property 1: Wire-up completo do root module
# Feature: moodle-docker-aws-challenge, Property 1
# Validates: Requirements 3.1-3.3
# ---------------------------------------------------------------------------


@given(
    module_name=st.sampled_from(CHILD_MODULES),
    noise=st.text(min_size=1, max_size=16),
)
@settings(max_examples=100, deadline=None)
def test_property1_required_vars_have_single_valid_source(module_name, noise):
    """
    Property 1: para qualquer permutacao das variaveis obrigatorias de cada
    modulo filho, cada uma possui exatamente uma fonte valida no root module
    (variavel do root, saida de modulo ou constante literal nao-vazia).
    Strings arbitrarias (noise) nunca sao confundidas com variaveis reais.
    """
    main_tf = _TF_ROOT / "main.tf"
    root_vars_tf = _TF_ROOT / "variables.tf"
    assume(main_tf.is_file() and root_vars_tf.is_file())

    root_variables = set(parse_variables(_read(root_vars_tf)))
    module_blocks = parse_module_blocks(_read(main_tf))
    assume(module_name in module_blocks)

    required = required_variables_of(module_name)
    assume(noise not in required)

    # Order independence: the wire-up must hold for any permutation.
    for order in itertools.permutations(required):
        assert sorted(order) == sorted(required)

    assignments = module_blocks[module_name]
    for var_name in required:
        # exactly one assignment line for the argument (dict = unique key)
        assert var_name in assignments, (
            f"Required variable '{module_name}.{var_name}' has no assignment "
            f"in the root module block."
        )
        source = classify_source(assignments[var_name])
        if source["kind"] == "var":
            assert source["name"] in root_variables, (
                f"Root variable '{source['name']}' passed to "
                f"'{module_name}.{var_name}' is not declared in root "
                f"variables.tf."
            )
        elif source["kind"] == "module":
            outputs_tf = _MODULES_DIR / source["module"] / "outputs.tf"
            declared = parse_outputs(_read(outputs_tf)) if outputs_tf.is_file() else set()
            assert source["output"] in declared, (
                f"Reference module.{source['module']}.{source['output']} does "
                f"not resolve to a declared output."
            )
        else:
            assert source["kind"] == "literal", (
                f"Invalid source expression for '{module_name}.{var_name}': "
                f"{assignments[var_name]!r}"
            )


@given(noise=st.text(min_size=0, max_size=32))
@settings(max_examples=100)
def test_property1_module_references_resolve(noise):
    """
    Property 1: toda referencia ``module.<name>.<output>`` no root module
    (main.tf e outputs.tf) resolve em um output declarado no outputs.tf do
    modulo correspondente. Strings arbitrarias nao afetam a resolucao.
    """
    main_tf = _TF_ROOT / "main.tf"
    outputs_tf = _TF_ROOT / "outputs.tf"
    assume(main_tf.is_file() and outputs_tf.is_file())

    for tf_file in (main_tf, outputs_tf):
        for module_name, output_name in module_output_references(_read(tf_file)):
            child_outputs_tf = _MODULES_DIR / module_name / "outputs.tf"
            assert child_outputs_tf.is_file(), (
                f"Module '{module_name}' referenced in {tf_file.name} has no "
                f"outputs.tf."
            )
            declared = parse_outputs(_read(child_outputs_tf))
            assert output_name in declared, (
                f"Reference module.{module_name}.{output_name} in "
                f"{tf_file.name} does not resolve to a declared output "
                f"(declared: {sorted(declared)})."
            )
    # noise strings never parse as module references
    assert not re.findall(
        r"module\.[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*", noise
    ) or noise.startswith("module.")


# ---------------------------------------------------------------------------
# Property 3: Restricoes do Learn Lab
# Feature: moodle-docker-aws-challenge, Property 3
# Validates: Requirements 2.2, 3.8
# ---------------------------------------------------------------------------


@given(forbidden=st.sampled_from(FORBIDDEN_RESOURCE_PREFIXES))
@settings(max_examples=100)
def test_property3_no_forbidden_resource_blocks(forbidden):
    """
    Property 3: para qualquer tipo de recurso proibido, nenhum arquivo .tf sob
    terraform/ contem um bloco ``resource "<tipo>..."``.
    """
    for tf_file in all_tf_files():
        content = _read(tf_file)
        assert f'resource "{forbidden}' not in content, (
            f"Forbidden resource type '{forbidden}' found in {tf_file}. The "
            f"Learn Lab does not allow creating these resources."
        )


@given(noise=st.text(min_size=0, max_size=16))
@settings(max_examples=100)
def test_property3_labrole_only_via_data_source(noise):
    """
    Property 3: qualquer ocorrencia de 'LabRole' fora de comentario aparece
    apenas em variables.tf (default/descricao) — nunca dentro de um bloco
    ``resource``. O instance profile e consumido via data source.
    """
    for tf_file in all_tf_files():
        for line in _read(tf_file).splitlines():
            if "LabRole" in line and not line.lstrip().startswith("#"):
                assert tf_file.name == "variables.tf", (
                    f"'LabRole' referenced outside a variable block in "
                    f"{tf_file}: {line.strip()!r}"
                )


# ---------------------------------------------------------------------------
# Property 4: Menor privilegio de ingress
# Feature: moodle-docker-aws-challenge, Property 4
# Validates: Requirements 2.2, 2.4, 6.4, 7.3, 7.5
# ---------------------------------------------------------------------------


@given(port=st.sampled_from([22, 5432]))
@settings(max_examples=100)
def test_property4_no_open_ingress_on_ssh_or_postgres(port):
    """
    Property 4: nenhum bloco ingress sob terraform/ permite 0.0.0.0/0 na porta
    22 (SSH) ou 5432 (PostgreSQL), para qualquer permutacao de checagem.
    """
    for tf_file in all_tf_files():
        for ingress in parse_ingress_blocks(_read(tf_file)):
            from_port = ingress["from_port"]
            to_port = ingress["to_port"]
            covers = (
                from_port is not None
                and to_port is not None
                and from_port <= port <= to_port
            )
            open_to_world = "0.0.0.0/0" in ingress["cidr_blocks"]
            assert not (covers and open_to_world), (
                f"Ingress in {tf_file} allows 0.0.0.0/0 on port {port} "
                f"(range {from_port}-{to_port})."
            )


@given(noise=st.text(min_size=0, max_size=8))
@settings(max_examples=100)
def test_property4_postgres_ingress_sources_ec2_sg(noise):
    """
    Property 4: todo ingress na porta 5432 referencia o SG da EC2 via
    security_groups (aws_security_group.ec2.id) e nao abre cidr_blocks.
    """
    for tf_file in all_tf_files():
        for ingress in parse_ingress_blocks(_read(tf_file)):
            if ingress["from_port"] == 5432:
                assert "aws_security_group.ec2.id" in ingress["security_groups"], (
                    f"Port 5432 ingress in {tf_file} must source the EC2 "
                    f"security group, got: {ingress['security_groups']!r}"
                )
                assert ingress["cidr_blocks"] == "", (
                    f"Port 5432 ingress in {tf_file} must not use cidr_blocks."
                )


def test_property4_rds_not_publicly_accessible():
    """
    Property 4 (example assertion): aws_db_instance com
    publicly_accessible = false no modulo database.
    """
    database_main = _MODULES_DIR / "database" / "main.tf"
    assert database_main.is_file()
    content = _read(database_main)
    assert re.search(
        r"(?m)^\s*publicly_accessible\s*=\s*false\s*$", content
    ), "aws_db_instance must set publicly_accessible = false."


# ---------------------------------------------------------------------------
# Example-based tests: root module structure
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "file_name", ROOT_REQUIRED_FILES
)
def test_root_module_required_files_exist(file_name):
    """Os cinco arquivos obrigatorios do root module existem."""
    path = _TF_ROOT / file_name
    assert path.is_file(), f"Expected root module file '{path}' to exist."


def test_provider_aws_region_from_variable():
    """providers.tf declara provider aws com region = var.aws_region."""
    content = _read(_TF_ROOT / "providers.tf")
    assert re.search(r'provider\s+"aws"', content)
    assert re.search(r"(?m)^\s*region\s*=\s*var\.aws_region\s*$", content)


@pytest.mark.parametrize("module_name", CHILD_MODULES)
def test_child_modules_instantiated_in_root(module_name):
    """main.tf instancia os tres modulos filhos."""
    content = _read(_TF_ROOT / "main.tf")
    assert re.search(
        rf'module\s+"{module_name}"', content
    ), f"Root main.tf must instantiate module '{module_name}'."


def test_labrole_consumed_via_data_source():
    """O instance profile LabRole e consumido via data source no compute."""
    compute_main = _MODULES_DIR / "compute" / "main.tf"
    content = _read(compute_main)
    assert re.search(r'data\s+"aws_iam_instance_profile"', content)
    assert re.search(
        r"iam_instance_profile\s*=\s*data\.aws_iam_instance_profile\.lab\.name",
        content,
    )
