"""Run the command named by config/project.yaml. Printed lines are the result."""
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

def _command(root):
    meta = yaml.safe_load((root / "config" / "project.yaml").read_text()) or {}
    if not isinstance(meta, dict):
        return ""
    entry = meta.get("entry")
    if not isinstance(entry, str):
        return ""
    return entry.strip()

def _argv(command):
    argv = shlex.split(command)
    if not argv:
        return argv
    name = Path(argv[0]).name
    if name == "python" or name.startswith("python3"):
        argv[0] = sys.executable
    return argv

def main():
    root = Path(__file__).resolve().parents[2]
    command = _command(root)
    if not command:
        print("entry: not set")
        return 0
    try:
        proc = subprocess.run(_argv(command), cwd=root, capture_output=True, text=True)
    except OSError as exc:
        print(f"error: could not run entry: {exc}", file=sys.stderr)
        return 2
    # Captured output is not this process's stdout until it is written back.
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    return proc.returncode

if __name__ == "__main__":
    raise SystemExit(main())
