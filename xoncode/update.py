"""`xoncode update`: check the published version and reinstall with the curl script.

    xoncode update --check    compare the installed and published versions
    xoncode update            ask, then run install.sh through curl (config is kept)
    xoncode update --yes      same, without asking

The published location can be changed with XONCODE_UPDATE_URL (used by the
tests, and for a fork). The reinstall is the same script as the one-liner in
the README, so an update and a fresh install behave the same way.
"""

import re
import shutil
import subprocess
import urllib.error
import urllib.request

from . import __version__

DEFAULT_BASE = "https://raw.githubusercontent.com/Lh29007/xOncode/main"
VERSION_PATTERN = re.compile(r'__version__\s*=\s*["\']([^"\']+)["\']')


def base_url(env):
    return env.get("XONCODE_UPDATE_URL", DEFAULT_BASE).rstrip("/")


def published_version(base, timeout=15):
    """Read __version__ from the published package. Returns None if unavailable."""
    url = base + "/xoncode/__init__.py"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            text = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None
    match = VERSION_PATTERN.search(text)
    return match.group(1) if match else None


def version_tuple(text):
    parts = []
    for piece in re.split(r"[.\-+]", text or ""):
        digits = re.match(r"\d+", piece)
        parts.append(int(digits.group()) if digits else 0)
    return tuple(parts)


def is_newer(remote, local):
    return version_tuple(remote) > version_tuple(local)


def run_update(argv, env, confirm, out=print):
    """Entry point used by the CLI. Returns an exit code."""
    check_only = "--check" in argv
    assume_yes = "--yes" in argv or "-y" in argv
    force = "--force" in argv
    base = base_url(env)

    remote = published_version(base)
    if remote is None:
        out("Impossible de lire la version publiée sur %s." % base)
        out("Vérifie la connexion, ou réessaie plus tard.")
        return 1

    out("Version installée : %s" % __version__)
    out("Version publiée   : %s" % remote)
    if check_only:
        out("Mise à jour disponible." if is_newer(remote, __version__) else "Déjà à jour.")
        return 0
    if not is_newer(remote, __version__) and not force:
        out("Déjà à jour.")
        return 0
    if shutil.which("curl") is None:
        out("curl est absent. Installe-le avec : pkg install curl")
        return 1
    if not assume_yes and not confirm("réinstaller la version %s (la configuration est conservée)" % remote):
        out("Mise à jour annulée.")
        return 1

    command = "curl -fsSL %s/install.sh | sh" % base
    out("Lancement : %s" % command)
    return subprocess.call(["sh", "-c", command])
