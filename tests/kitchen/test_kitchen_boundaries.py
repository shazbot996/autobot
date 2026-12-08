"""What the kitchen package may not import (KS-27).

The package does no drawing, no network and no model: it imports nothing of
the interface, the daemon, the agents, Google Cloud or the inference server's
client, and no module that opens a socket or a sound device.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import autobot.kitchen

FORBIDDEN = (
    "autobot.tui",
    "autobot.daemon",
    "autobot.agents",
    "autobot.gcp",
    "autobot.server",
    "socket",
    "http",
    "urllib",
    "requests",
    "sounddevice",
    "curses",
)

PACKAGE = Path(autobot.kitchen.__file__).resolve().parent


def forbidden_imports(source: str) -> list[str]:
    """The forbidden modules a source imports, wherever in it the import stands."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [
                node.module,
                *(f"{node.module}.{alias.name}" for alias in node.names),
            ]
        for name in names:
            for module in FORBIDDEN:
                if name == module or name.startswith(f"{module}."):
                    found.append(name)
    return found


def test_the_package_has_its_modules() -> None:
    names = {path.name for path in PACKAGE.glob("*.py")}
    assert {
        "__init__.py",
        "__main__.py",
        "models.py",
        "store.py",
        "views.py",
        "operations.py",
    } <= (names)


@pytest.mark.parametrize(
    "path", sorted(PACKAGE.rglob("*.py")), ids=lambda path: path.name
)
def test_no_module_of_the_kitchen_imports_a_forbidden_one(path: Path) -> None:
    assert forbidden_imports(path.read_text(encoding="utf-8")) == []


def test_the_check_sees_an_import_wherever_it_stands() -> None:
    views = (PACKAGE / "views.py").read_text(encoding="utf-8")
    assert forbidden_imports("import socket\n" + views) == ["socket"]
    assert forbidden_imports("def f() -> None:\n    import urllib.request\n") == [
        "urllib.request"
    ]
    assert forbidden_imports("from autobot import daemon\n") == ["autobot.daemon"]
    assert forbidden_imports("from autobot.daemon.control import main\n") == [
        "autobot.daemon.control",
        "autobot.daemon.control.main",
    ]
    assert forbidden_imports("import http.client as client\n") == ["http.client"]
    assert (
        forbidden_imports("import json\nfrom autobot.config import repo_root\n") == []
    )
