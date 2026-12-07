"""
Shared pytest fixtures for the Moodle Docker AWS Challenge test suite.

This ``conftest`` module centralises common paths and helpers so that test
modules under the ``tests/`` directory can obtain them through dependency
injection instead of recomputing them inline.

The ``repo_root`` fixture resolves the repository root (the parent of the
``tests/`` directory where this file lives). It is intended for future
tests that need a stable reference to the workspace root.

NOTE: Existing tests keep using ``pathlib.Path(__file__).parent.parent``
directly and continue to work unchanged — this fixture is purely additive.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest


def find_bash() -> str:
    """Localiza um bash utilizável, ou "" se não houver.

    No Windows o Git Bash vem primeiro: o ``bash.exe`` do System32 é o
    launcher do WSL, que enxerga outro sistema de arquivos (``/mnt/c``).
    """
    candidates = []
    if os.name == "nt":
        candidates += [
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ]
    which = shutil.which("bash")
    if which and "system32" not in which.lower():
        candidates.append(which)
    for candidate in candidates:
        try:
            probe = subprocess.run(
                [candidate, "-c", "echo BASHOK"],
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if probe.returncode == 0 and "BASHOK" in probe.stdout:
            return candidate
    return ""


@pytest.fixture(scope="session")
def bash_executable() -> str:
    """Caminho do bash para testes funcionais de scripts (skip se ausente).

    Escopo de sessão: pode ser usado junto com ``@given`` do Hypothesis.
    """
    bash = find_bash()
    if not bash:
        pytest.skip("bash não encontrado no ambiente")
    return bash


@pytest.fixture
def repo_root() -> Path:
    """Return the repository root directory as a :class:`pathlib.Path`.

    The repository root is the parent of the ``tests/`` directory that
    contains this ``conftest.py``. Tests can request this fixture to
    locate project artefacts (e.g. ``docker/``, ``terraform/``, ``docs/``)
    without hard-coding absolute paths.
    """
    return Path(__file__).parent.parent
