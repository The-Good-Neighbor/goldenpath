"""Defaults for a first run. No prompts."""
import getpass
import re
import subprocess
from .schema import OWNER

def _git_config(args):
    try:
        out = subprocess.run(
            ["git", "config", *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if out.returncode != 0:
        return ""
    return out.stdout.strip()

def default_owner():
    """Global git email, then a handle-shaped git name, then the account name.

    A display name with spaces is not an owner. The current repo's local git
    config is ignored so a new project does not inherit it.
    """
    for args in (
        ("--global", "--get", "user.email"),
        ("--global", "--get", "user.name"),
        ("--system", "--get", "user.email"),
        ("--system", "--get", "user.name"),
    ):
        value = _git_config(args)
        if value and OWNER.match(value):
            return value
    return _account_name()

def _account_name():
    raw = getpass.getuser().strip()
    if OWNER.match(raw):
        return raw
    cleaned = re.sub(r"[^A-Za-z0-9._@+-]", "", raw)
    if OWNER.match(cleaned):
        return cleaned
    return "local"
