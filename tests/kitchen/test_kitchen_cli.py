"""`python -m autobot.kitchen`: import, export and status, on a temporary directory (KS-24).

The hostname, the daemon check and the git check are given by the test, so
nothing here asks the machine its name, starts a process or runs git.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from autobot.config import repo_root
from autobot.kitchen import operations as ops
from autobot.kitchen.__main__ import Checks, main
from autobot.kitchen.store import KITCHEN_DIR_ENV, FileKitchenStore, default_kitchen_dir
from kitchen.kitchen_fakes import MONDAY, ROOM, SEED_PATH, FakeClock

NOW = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)


def checks(
    *,
    hostname: str = "nuc",
    daemon: bool = False,
    ignored: bool = False,
    asked: list[Path] | None = None,
) -> Checks:
    def git_ignored(path: Path) -> bool:
        if asked is not None:
            asked.append(path)
        return ignored

    return Checks(
        hostname=lambda: hostname,
        nuc_hostname=lambda: "nuc",
        daemon_running=lambda: daemon,
        git_ignored=git_ignored,
        clock=lambda: NOW,
    )


def test_import_then_status_prints_version_one_for_five_collections(
    kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["import", str(SEED_PATH)], checks()) == 0
    assert "3 people" in capsys.readouterr().out

    assert main(["status"], checks()) == 0
    out = capsys.readouterr().out
    lines = [
        line for line in out.splitlines() if ".json " in line and "version" in line
    ]
    assert len(lines) == 5
    assert all("version 1," in line for line in lines)
    assert "household.json     version 1, 1 document" in out
    assert "recipes.json       version 1, 12 documents" in out
    assert "weeks: none" in out
    assert "journal: 5 lines" in out
    assert '"source": "import"' in out
    assert '"at": "2026-12-08T12:00:00+00:00"' in out


def test_status_on_an_empty_directory_prints_version_zero_and_writes_nothing(
    kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["status"], checks(hostname="laptop")) == 0
    out = capsys.readouterr().out
    assert out.count("version 0, 0 documents") == 5
    assert "journal: empty" in out
    assert not kitchen_directory.exists()


def test_status_lists_the_weeks_with_their_status(
    kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["import", str(SEED_PATH)], checks())
    store = FileKitchenStore(kitchen_directory)
    clock = FakeClock()
    ops.get_or_create_week(store, ROOM, clock, MONDAY)
    ops.accept_week(store, ROOM, clock, MONDAY)
    capsys.readouterr()

    assert main(["status"], checks()) == 0
    out = capsys.readouterr().out
    assert "week 2026-12-07  version 2, accepted" in out
    assert '"name": "accept_week"' in out


def test_dir_takes_the_place_of_the_environment(
    tmp_path: Path, kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other"
    assert main(["import", str(SEED_PATH), "--dir", str(other)], checks()) == 0
    assert (other / "recipes.json").is_file()
    assert not kitchen_directory.exists()


def test_import_refuses_while_the_daemon_runs_and_writes_nothing(
    kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["import", str(SEED_PATH)], checks(daemon=True)) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("the daemon is running")
    assert captured.err.count("\n") == 1
    assert not kitchen_directory.exists()


def test_import_refuses_a_faulty_seed_before_writing_anything(
    tmp_path: Path, kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    seed["recipes"][-1]["ingredients"][0]["ingredient"] = "saffron"
    faulty = tmp_path / "faulty.json"
    faulty.write_text(json.dumps(seed), encoding="utf-8")

    assert main(["import", str(faulty)], checks()) == 1
    assert (
        capsys.readouterr().err
        == "recipe 'Baked potato bar': unknown ingredient 'saffron'\n"
    )
    assert not kitchen_directory.exists()

    assert main(["import", str(tmp_path / "missing.json")], checks()) == 1
    assert "cannot read the seed" in capsys.readouterr().err
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    assert main(["import", str(broken)], checks()) == 1
    assert "is not JSON" in capsys.readouterr().err


@pytest.mark.parametrize("subcommand", ["import", "export"])
def test_import_and_export_on_the_default_directory_refuse_off_the_nuc(
    subcommand: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(KITCHEN_DIR_ENV)
    argument = str(SEED_PATH) if subcommand == "import" else str(tmp_path / "out")

    assert main([subcommand, argument], checks(hostname="laptop")) == 1

    assert capsys.readouterr().err == (
        f"kitchen {subcommand} runs on the NUC only; this host is laptop\n"
    )
    assert not (tmp_path / "out").exists()


def test_the_default_directory_named_by_dir_is_still_the_default(
    capsys: pytest.CaptureFixture[str],
) -> None:
    argv = ["import", str(SEED_PATH), "--dir", str(default_kitchen_dir())]
    assert main(argv, checks(hostname="laptop")) == 1
    assert "runs on the NUC only" in capsys.readouterr().err


def test_export_copies_every_file_byte_for_byte(
    tmp_path: Path, kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["import", str(SEED_PATH)], checks())
    store = FileKitchenStore(kitchen_directory)
    ops.get_or_create_week(store, ROOM, FakeClock(), MONDAY)
    out = tmp_path / "out"
    asked: list[Path] = []

    assert main(["export", str(out)], checks(hostname="laptop", asked=asked)) == 0

    names = sorted(
        str(path.relative_to(kitchen_directory))
        for path in kitchen_directory.rglob("*")
        if path.is_file()
    )
    assert names == [
        "household.json",
        "ingredients.json",
        "journal.jsonl",
        "pantry.json",
        "people.json",
        "recipes.json",
        "weeks/2026-12-07.json",
    ]
    for name in names:
        assert (out / name).read_bytes() == (kitchen_directory / name).read_bytes()
    assert "exported 7 files" in capsys.readouterr().out
    # Outside the repository, git is not asked.
    assert asked == []


def test_export_into_the_repository_needs_git_to_ignore_the_directory(
    kitchen_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["import", str(SEED_PATH)], checks())
    capsys.readouterr()
    target = repo_root() / "docs" / "kitchen-backup-test"
    asked: list[Path] = []

    assert main(["export", str(target)], checks(ignored=False, asked=asked)) == 1

    err = capsys.readouterr().err
    assert "is inside the repository and is not git-ignored" in err
    assert err.count("\n") == 1
    assert asked == [target]
    assert not target.exists()
