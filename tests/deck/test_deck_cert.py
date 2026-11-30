"""`make deck-cert` (DK-38): the command lines, with a fake `openssl`; nothing under `secrets/`."""

from __future__ import annotations

import subprocess
import tomllib
from collections.abc import Sequence
from pathlib import Path

import pytest

from autobot.config import Config, parse_config
from autobot.deck.cert import commands, main, san_text

LAN = "192.168.86.20"
NAMES = ("branch.local", "branch.lan")
NUC = "branch"
FILES = ("ca.crt", "ca.key", "server.crt", "server.csr", "server.ext", "server.key")

CONFIG = f"""
[host]
nuc_hostname = "{NUC}"

[audio]
input_device = "pipewire"
output_device = "pipewire"

[[wake_phrases]]
phrase = "autobot"
kind = "text_match"
target = "ack"
"""


def config() -> Config:
    return parse_config(tomllib.loads(CONFIG))


class FakeOpenssl:
    """Records each command line and makes, empty, the file it would write."""

    def __init__(self, fail_at: int = 0) -> None:
        self.lines: list[list[str]] = []
        self.fail_at = fail_at
        # The mode of the directory when the first command ran.
        self.directory_mode = 0

    def __call__(self, argv: Sequence[str]) -> object:
        line = list(argv)
        self.lines.append(line)
        if len(self.lines) == self.fail_at:
            raise subprocess.CalledProcessError(
                1, line, stderr="noise\nopenssl: it broke\n"
            )
        out = Path(line[line.index("-out") + 1])
        if not self.directory_mode:
            self.directory_mode = out.parent.stat().st_mode & 0o777
        # As a careless tool would leave it: readable by everyone.
        out.write_text("", encoding="utf-8")
        out.chmod(0o644)
        return None


class Run:
    """One run of `main` on fakes, in a directory of the test's own."""

    def __init__(
        self,
        directory: Path,
        *,
        hostname: str = NUC,
        addresses: Sequence[str] = (LAN,),
        openssl: FakeOpenssl | None = None,
    ) -> None:
        self.openssl = openssl or FakeOpenssl()
        self.printed: list[str] = []
        self.code = main(
            lambda: hostname,
            self.openssl,
            lambda: list(addresses),
            directory=directory,
            config=config(),
            out=self.printed.append,
        )


def option(line: Sequence[str], name: str) -> str:
    return line[line.index(name) + 1]


def options(line: Sequence[str], name: str) -> list[str]:
    return [line[at + 1] for at, word in enumerate(line) if word == name]


# --- the names ------------------------------------------------------------------


def test_the_extension_file_names_both_hostnames_and_the_address() -> None:
    assert san_text(NAMES, [LAN]) == (
        "subjectAltName = DNS:branch.local, DNS:branch.lan, IP:192.168.86.20\n"
        "extendedKeyUsage = serverAuth\n"
    )


def test_only_a_name_or_an_address_reaches_the_extension_file() -> None:
    for name in (
        "branch.local\nbasicConstraints = CA:TRUE",
        "a,DNS:b",
        "",
        "-x",
        "a b",
    ):
        with pytest.raises(ValueError):
            san_text([name], [LAN])
    for address in ("not an address", "192.168.86.20, DNS:evil", ""):
        with pytest.raises(ValueError):
            san_text(NAMES, [address])
    with pytest.raises(ValueError):
        san_text([], [])


# --- the command lines ----------------------------------------------------------


def test_the_command_lines_make_an_authority_and_a_certificate_it_signs(
    tmp_path: Path,
) -> None:
    lines = commands(tmp_path, NAMES, [LAN])
    assert [line[:2] for line in lines] == [
        ["openssl", "genpkey"],
        ["openssl", "req"],
        ["openssl", "genpkey"],
        ["openssl", "req"],
        ["openssl", "x509"],
    ]
    ca_key, authority, server_key, request, signed = lines
    # Both keys are EC P-256.
    for key, name in ((ca_key, "ca.key"), (server_key, "server.key")):
        assert option(key, "-algorithm") == "EC"
        assert option(key, "-pkeyopt") == "ec_paramgen_curve:P-256"
        assert option(key, "-out") == str(tmp_path / name)
    # The authority: self-signed, ten years, and marked as one.
    assert "-x509" in authority
    assert option(authority, "-key") == str(tmp_path / "ca.key")
    assert option(authority, "-days") == "3650"
    assert "basicConstraints=critical,CA:TRUE" in options(authority, "-addext")
    assert option(authority, "-out") == str(tmp_path / "ca.crt")
    # The server's request, for its own key.
    assert "-new" in request and "-x509" not in request
    assert option(request, "-key") == str(tmp_path / "server.key")
    assert option(request, "-subj") == "/CN=branch.local"
    assert option(request, "-out") == str(tmp_path / "server.csr")
    # Signed by the authority, for the names of the extension file, 825 days.
    assert "-req" in signed and "-CAcreateserial" in signed
    assert option(signed, "-in") == str(tmp_path / "server.csr")
    assert option(signed, "-CA") == str(tmp_path / "ca.crt")
    assert option(signed, "-CAkey") == str(tmp_path / "ca.key")
    assert option(signed, "-days") == "825"
    assert option(signed, "-extfile") == str(tmp_path / "server.ext")
    assert option(signed, "-out") == str(tmp_path / "server.crt")


def test_no_command_line_asks_for_a_passphrase_or_prints_a_key(tmp_path: Path) -> None:
    for line in commands(tmp_path, NAMES, [LAN]):
        assert all(isinstance(word, str) for word in line)
        for word in ("-text", "-noout", "-passout", "-passin", "/dev/stdout", "-"):
            assert word not in line
        # Everything written is written inside the directory.
        assert Path(option(line, "-out")).parent == tmp_path


# --- the run --------------------------------------------------------------------


def test_the_run_names_both_hostnames_and_the_address(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory)
    assert run.code == 0
    assert run.openssl.lines == commands(directory, NAMES, [LAN])
    assert (directory / "server.ext").read_text(encoding="utf-8") == san_text(
        NAMES, [LAN]
    )
    assert sorted(path.name for path in directory.iterdir()) == list(FILES)


def test_the_directory_is_0700_and_the_keys_0600(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory)
    assert run.code == 0
    assert directory.stat().st_mode & 0o777 == 0o700
    # The directory was closed before the first key was written into it.
    assert run.openssl.directory_mode == 0o700
    for key in ("ca.key", "server.key"):
        assert (directory / key).stat().st_mode & 0o777 == 0o600


def test_the_run_prints_the_authoritys_path_and_never_a_key(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory)
    printed = "\n".join(run.printed)
    assert str(directory / "ca.crt") in printed
    assert "trust" in printed
    assert "branch.local" in printed and "branch.lan" in printed and LAN in printed
    assert "ca.key" not in printed
    assert "server.key" not in printed
    assert "PRIVATE" not in printed


def test_an_authority_that_exists_is_refused_with_one_line(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    directory.mkdir()
    (directory / "ca.crt").write_text("the old authority\n", encoding="utf-8")
    run = Run(directory)
    assert run.code == 1
    assert len(run.printed) == 1
    assert "\n" not in run.printed[0]
    assert "ca.crt already exists" in run.printed[0]
    assert "by hand" in run.printed[0]
    assert run.openssl.lines == []
    # Nothing was made and nothing was changed.
    assert [path.name for path in directory.iterdir()] == ["ca.crt"]
    assert (directory / "ca.crt").read_text(encoding="utf-8") == "the old authority\n"


def test_off_the_nuc_nothing_is_made(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory, hostname="laptop")
    assert run.code == 1
    assert run.printed == ["deck-cert runs on the NUC only; this host is laptop"]
    assert run.openssl.lines == []
    assert not directory.exists()


def test_no_lan_address_is_refused_before_anything_is_made(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory, addresses=())
    assert run.code == 1
    assert len(run.printed) == 1
    assert run.openssl.lines == []
    assert not directory.exists()


def test_addresses_that_cannot_be_read_are_one_line(tmp_path: Path) -> None:
    printed: list[str] = []

    def no_ip() -> list[str]:
        raise FileNotFoundError(2, "No such file or directory", "ip")

    code = main(
        lambda: NUC,
        FakeOpenssl(),
        no_ip,
        directory=tmp_path / "deck",
        config=config(),
        out=printed.append,
    )
    assert code == 1
    assert len(printed) == 1 and "\n" not in printed[0]
    assert not (tmp_path / "deck").exists()


def test_an_openssl_that_fails_is_one_line_and_stops_there(tmp_path: Path) -> None:
    directory = tmp_path / "deck"
    run = Run(directory, openssl=FakeOpenssl(fail_at=3))
    assert run.code == 1
    assert len(run.openssl.lines) == 3
    assert len(run.printed) == 1 and "\n" not in run.printed[0]
    assert "it broke" in run.printed[0]
    assert "by hand" in run.printed[0]
    assert not (directory / "server.crt").exists()
