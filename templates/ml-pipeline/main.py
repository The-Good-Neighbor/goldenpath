"""Run the command named by config/project.yaml. Printed lines are the result."""
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

def _meta(root):
    meta = yaml.safe_load((root / "config" / "project.yaml").read_text()) or {}
    if not isinstance(meta, dict):
        return {}
    return meta

def _command(root, meta):
    pointer = meta.get("entry_file")
    if isinstance(pointer, str) and pointer.strip():
        rel = pointer.strip()
        path = root / rel
        if not path.is_file():
            print(f"error: entry file not found: {rel}", file=sys.stderr)
            return None
        try:
            text = path.read_text()
        except OSError as exc:
            print(f"error: could not read entry file: {exc}", file=sys.stderr)
            return None
        if not text.strip():
            print(f"error: entry file is empty: {rel}", file=sys.stderr)
            return None
        return text.strip()
    entry = meta.get("entry")
    if not isinstance(entry, str):
        return ""
    return entry.strip()

def _workdir(root, meta):
    """Relative entry_cwd is inside the project. Absolute is used as given."""
    raw = meta.get("entry_cwd")
    if not isinstance(raw, str) or not raw.strip():
        return root
    path = Path(raw.strip())
    if not path.is_absolute():
        path = root / path
    return path

def _argv(command):
    """Rewrite only a bare python or python3. A path runs as given."""
    argv = shlex.split(command)
    if not argv:
        return argv
    word = argv[0]
    if word == "python" or word == "python3":
        argv[0] = sys.executable
    return argv

def main():
    root = Path(__file__).resolve().parents[2]
    meta = _meta(root)
    command = _command(root, meta)
    if command is None:
        return 2
    if not command:
        print("entry: not set")
        return 0
    try:
        proc = subprocess.run(
            _argv(command), cwd=_workdir(root, meta), capture_output=True, text=True,
        )
    except OSError as exc:
        print(f"error: could not run entry: {exc}", file=sys.stderr)
        return 2
    # Captured output is not this process's stdout until it is written back.
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    return proc.returncode

if __name__ == "__main__":
    raise SystemExit(main())
