"""Shared guarantees of the kitchen tests (KS-26).

Every test here runs with `AUTOBOT_KITCHEN_DIR` pointing into its own
temporary directory, and fails if it brings the repository's own
`data/kitchen/` into being: that directory is the owner's store, which no
test reads or writes.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from autobot.kitchen.store import KITCHEN_DIR_ENV, default_kitchen_dir


@pytest.fixture(autouse=True)
def kitchen_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """Point the kitchen at a temporary directory, and watch the owner's."""
    owners = default_kitchen_dir()
    existed = owners.exists()
    directory = tmp_path / "kitchen"
    monkeypatch.setenv(KITCHEN_DIR_ENV, str(directory))
    yield directory
    if not existed and owners.exists():
        pytest.fail(f"a kitchen test created {owners}, the owner's store")
