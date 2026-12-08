"""`python -m autobot.kitchen`: import a seed, export the files, print the status (KS-24).

    import <seed.json>    validate a hand-written seed and write every
                          collection from it, replacing what was there
    export <directory>    copy the collection files, the weeks and the journal
    status                print each collection's version and document count,
                          the weeks and the newest journal line

All three take `--dir`; without it the store is `AUTOBOT_KITCHEN_DIR`, or
`data/kitchen/` in the checkout. On that default directory `import` and
`export` run on the NUC only. `import` refuses while the daemon runs, because
the daemon is the store's one long-running writer (KS-6); it finds that out by
running `python -m autobot.daemon.control status --json`, since this package
imports nothing of the daemon's (KS-27). A failure is one line on stderr and
exit status 1.
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from autobot.config import ConfigError, load_config, repo_root
from autobot.kitchen.models import Asker, Clock, KitchenError
from autobot.kitchen.operations import import_seed, parse_seed
from autobot.kitchen.store import (
    COLLECTION_FILES,
    HOUSEHOLD_FILE,
    JOURNAL_FILE,
    WEEKS_DIR,
    FileKitchenStore,
    default_kitchen_dir,
    kitchen_dir,
)


def _nuc_hostname() -> str:
    return load_config().host.nuc_hostname


def _daemon_running() -> bool:
    """Whether the daemon runs, as its own control says; raises when it cannot be asked."""
    cannot = KitchenError("cannot tell whether the daemon runs, so nothing is imported")
    try:
        result = subprocess.run(
            [sys.executable, "-m", "autobot.daemon.control", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        answer = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise cannot from None
    if (
        result.returncode != 0
        or not isinstance(answer, dict)
        or "running" not in answer
    ):
        raise cannot
    return bool(answer["running"])


def _git_ignored(path: Path) -> bool:
    """Whether git ignores that path of the repository."""
    try:
        result = subprocess.run(
            ["git", "check-ignore", "-q", str(path)],
            cwd=repo_root(),
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


@dataclass(frozen=True)
class Checks:
    """What the command line asks of the outside. The tests give their own."""

    hostname: Callable[[], str] = platform.node
    nuc_hostname: Callable[[], str] = _nuc_hostname
    daemon_running: Callable[[], bool] = _daemon_running
    git_ignored: Callable[[Path], bool] = _git_ignored
    clock: Clock = lambda: datetime.now(UTC).astimezone()


def _require_nuc(directory: Path, subcommand: str, checks: Checks) -> None:
    """On the default directory, refuse off the NUC, in the words of the other NUC-only paths."""
    if directory.resolve() != default_kitchen_dir().resolve():
        return
    hostname = checks.hostname()
    nuc = checks.nuc_hostname()
    if not nuc or hostname.lower() != nuc.lower():
        raise KitchenError(
            f"kitchen {subcommand} runs on the NUC only; this host is {hostname}"
        )


def cmd_import(args: argparse.Namespace, checks: Checks) -> int:
    directory = kitchen_dir(args.dir)
    _require_nuc(directory, "import", checks)
    if checks.daemon_running():
        raise KitchenError(
            "the daemon is running, and it is the kitchen's writer: "
            "stop it with 'make deck-down' before an import"
        )
    path = Path(args.seed)
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise KitchenError(f"cannot read the seed {path}: {error.strerror}") from None
    except ValueError as error:
        raise KitchenError(f"the seed {path} is not JSON: {error}") from None
    seed = parse_seed(loaded)
    import_seed(FileKitchenStore(directory), Asker(source="import"), checks.clock, seed)
    print(
        f"imported {path} into {directory}: {len(seed.people)} people, "
        f"{len(seed.ingredients)} ingredients, {len(seed.recipes)} recipes, "
        f"{len(seed.pantry)} pantry items"
    )
    return 0


def cmd_export(args: argparse.Namespace, checks: Checks) -> int:
    directory = kitchen_dir(args.dir)
    _require_nuc(directory, "export", checks)
    target = Path(args.directory).expanduser().resolve()
    if target.is_relative_to(repo_root()) and not checks.git_ignored(target):
        raise KitchenError(
            f"{target} is inside the repository and is not git-ignored: "
            "the kitchen's files are never committed"
        )
    names = [
        name
        for name in (*COLLECTION_FILES, JOURNAL_FILE)
        if (directory / name).is_file()
    ]
    weeks = directory / WEEKS_DIR
    if weeks.is_dir():
        names.extend(
            f"{WEEKS_DIR}/{path.name}"
            for path in sorted(weeks.glob("*.json"))
            if not path.name.startswith(".")
        )
    for name in names:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(directory / name, target / name)
    print(f"exported {len(names)} files from {directory} to {target}")
    return 0


def cmd_status(args: argparse.Namespace, checks: Checks) -> int:
    directory = kitchen_dir(args.dir)
    store = FileKitchenStore(directory)
    household_version, household = store.read_household()
    counts = {
        HOUSEHOLD_FILE: (household_version, 0 if household is None else 1),
        **{
            name: (version, len(items))
            for name, (version, items) in (
                ("people.json", store.read_people()),
                ("ingredients.json", store.read_ingredients()),
                ("recipes.json", store.read_recipes()),
                ("pantry.json", store.read_pantry()),
            )
        },
    }
    print(f"kitchen store: {directory}")
    for name in COLLECTION_FILES:
        version, count = counts[name]
        print(
            f"  {name:<18} version {version}, {count} {'document' if count == 1 else 'documents'}"
        )
    starts = store.list_weeks()
    if not starts:
        print("weeks: none")
    for start in starts:
        version, week = store.read_week(start)
        assert week is not None
        print(f"  week {start.isoformat()}  version {version}, {week.status}")
    journal = store.read_journal()
    if not journal:
        print("journal: empty")
    else:
        print(f"journal: {len(journal)} lines, the newest:")
        print(f"  {json.dumps(journal[-1].to_json(), ensure_ascii=False)[:400]}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m autobot.kitchen",
        description="The kitchen store: import a seed, export the files, print the status.",
    )
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--dir",
        default=None,
        help="the store's directory (default: AUTOBOT_KITCHEN_DIR, else data/kitchen/)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser(
        "import", parents=[shared], help="write every collection from a seed"
    )
    importer.add_argument("seed", help="the seed, a JSON file")
    importer.set_defaults(run=cmd_import)
    exporter = commands.add_parser(
        "export", parents=[shared], help="copy the collection files and the journal"
    )
    exporter.add_argument("directory", help="the directory to copy them into")
    exporter.set_defaults(run=cmd_export)
    status = commands.add_parser(
        "status",
        parents=[shared],
        help="print versions, counts, weeks and the newest line",
    )
    status.set_defaults(run=cmd_status)
    return parser


def main(argv: list[str] | None = None, checks: Checks | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args, checks or Checks()))
    except (KitchenError, ConfigError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
