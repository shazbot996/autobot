"""`make deck-cert`: the house's own certificate for the deck (DK-38).

    python -m autobot.deck.cert

Chrome gives a page its microphone only in a secure context, so the deck is
served over TLS (DK-37), and no public authority signs a name like
`branch.local`. This makes, once, a certificate authority of the house's own
and a server certificate signed by it, under the git-ignored `secrets/deck/`:

    ca.key, ca.crt           the authority: its key, and the certificate a device trusts
    server.key, server.crt   what the daemon serves with
    server.csr, server.ext   the request and the names it was signed for

The server certificate names every `[deck] hostnames` entry and the NUC's LAN
address. The standard library makes no X.509 and the project adds no
dependency for a once-only step, so the files are made by the `openssl`
command (plan choice 3). `commands` builds its command lines and `san_text`
the names, as pure functions the tests check; nothing here runs `openssl`
but `main`.

`main` runs on the NUC only. It refuses to overwrite an authority that
exists, because every device that trusts the old one would stop trusting
the deck. It makes the directory at mode 0700 and leaves the keys at mode
0600. It prints the authority certificate's path and how a device comes to
trust it, and never a key: everything under `secrets/deck/` but `ca.crt` is
a credential, and this module never opens one.
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from autobot.config import Config, ConfigError, load_config, resolve_repo_path
from autobot.daemon.tls import CERT_DIR, lan_addresses

OPENSSL = "openssl"
CA_KEY = "ca.key"
CA_CERT = "ca.crt"
SERVER_KEY = "server.key"
SERVER_REQUEST = "server.csr"
SERVER_CERT = "server.crt"
SERVER_EXTENSIONS = "server.ext"
KEYS = (CA_KEY, SERVER_KEY)

# How long the authority lasts, in days: ten years. A new one means trusting
# it again on every device.
CA_DAYS = 3650
# How long the server certificate lasts, in days: the longest a browser takes.
SERVER_DAYS = 825
CA_SUBJECT = "/CN=autobot deck authority"

# A name a certificate can carry: letters, digits, hyphens and dots.
_NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?")

# Runs one command; a failure raises `OSError` or `subprocess.CalledProcessError`.
type Run = Callable[[Sequence[str]], object]


def _run(argv: Sequence[str]) -> object:
    return subprocess.run(list(argv), check=True, capture_output=True, text=True)


def san_text(names: Sequence[str], addresses: Sequence[str]) -> str:
    """The extension file the server certificate is signed with: its names.

    A name or an address that is not one raises `ValueError`: nothing else
    may reach the file `openssl` reads.
    """
    for name in names:
        if not _NAME.fullmatch(name):
            raise ValueError(f"{name!r} is not a host name")
    entries = [f"DNS:{name}" for name in names]
    entries += [f"IP:{ipaddress.ip_address(address)}" for address in addresses]
    if not entries:
        raise ValueError("a certificate must name something")
    return f"subjectAltName = {', '.join(entries)}\nextendedKeyUsage = serverAuth\n"


def _key(path: Path) -> list[str]:
    """The command line that makes an EC P-256 key at `path`."""
    return [
        OPENSSL,
        "genpkey",
        "-algorithm",
        "EC",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-out",
        str(path),
    ]


def commands(
    directory: Path, names: Sequence[str], addresses: Sequence[str]
) -> list[list[str]]:
    """The `openssl` command lines, in the order they run.

    The authority's key and its certificate, the server's key and its
    request, then the server's certificate, signed by the authority for the
    names of `<directory>/server.ext`, which `main` writes from `san_text`.
    """
    subject = (names or addresses or ["autobot deck"])[0]
    return [
        _key(directory / CA_KEY),
        [
            OPENSSL,
            "req",
            "-x509",
            "-new",
            "-key",
            str(directory / CA_KEY),
            "-sha256",
            "-days",
            str(CA_DAYS),
            "-subj",
            CA_SUBJECT,
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
            "-out",
            str(directory / CA_CERT),
        ],
        _key(directory / SERVER_KEY),
        [
            OPENSSL,
            "req",
            "-new",
            "-key",
            str(directory / SERVER_KEY),
            "-subj",
            f"/CN={subject}",
            "-out",
            str(directory / SERVER_REQUEST),
        ],
        [
            OPENSSL,
            "x509",
            "-req",
            "-in",
            str(directory / SERVER_REQUEST),
            "-CA",
            str(directory / CA_CERT),
            "-CAkey",
            str(directory / CA_KEY),
            "-CAcreateserial",
            "-sha256",
            "-days",
            str(SERVER_DAYS),
            "-extfile",
            str(directory / SERVER_EXTENSIONS),
            "-out",
            str(directory / SERVER_CERT),
        ],
    ]


def _fault(error: Exception) -> str:
    """What went wrong with a command, in one line."""
    detail = ""
    if isinstance(error, subprocess.CalledProcessError):
        lines = str(error.stderr or "").strip().splitlines()
        detail = lines[-1].strip() if lines else f"exit status {error.returncode}"
    elif isinstance(error, OSError):
        detail = error.strerror or type(error).__name__
    return detail or type(error).__name__


def main(
    hostname: Callable[[], str] = socket.gethostname,
    run: Run = _run,
    addresses: Callable[[], list[str]] = lan_addresses,
    *,
    directory: Path = CERT_DIR,
    config: Config | None = None,
    out: Callable[[str], None] = print,
) -> int:
    """Make the authority and the server certificate; 0 when they were made."""
    if config is None:
        try:
            config = load_config()
        except ConfigError as error:
            out(str(error))
            return 1
    # The same hostname check as the listener's (`require_nuc`), on the
    # hostname this was given: the certificate names this machine's address.
    here, nuc = hostname(), config.host.nuc_hostname
    if not nuc or here.lower() != nuc.lower():
        out(f"deck-cert runs on the NUC only; this host is {here}")
        return 1
    target = resolve_repo_path(directory)
    if (target / CA_CERT).exists():
        out(
            f"{directory / CA_CERT} already exists: remove {directory}/ by hand "
            "to make a new one"
        )
        return 1
    names = config.deck.hostnames
    try:
        found = addresses()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        out(f"cannot read this machine's addresses: {_fault(error)}")
        return 1
    if not found:
        out("this machine has no LAN address for the certificate to name")
        return 1
    try:
        extensions = san_text(names, found)
    except ValueError as error:
        out(f"cannot name the certificate: {error}")
        return 1
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.chmod(0o700)
        (target / SERVER_EXTENSIONS).write_text(extensions, encoding="utf-8")
        for command in commands(target, names, found):
            run(command)
        for key in KEYS:
            os.chmod(target / key, 0o600)
    except (OSError, subprocess.SubprocessError) as error:
        out(
            f"openssl could not make the certificate: {_fault(error)}; "
            f"remove {directory}/ by hand before trying again"
        )
        return 1
    out(f"made the deck's certificate for {', '.join((*names, *found))}")
    out(f"the authority's certificate is {target / CA_CERT}")
    out(
        "trust it on each device yourself: on a desktop add it to the system's "
        "certificate store, which Chrome reads; on Android install it as a CA "
        "certificate in the security settings"
    )
    out("nothing else in that directory leaves the NUC: the keys are secrets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
