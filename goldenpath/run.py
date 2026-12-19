"""Run a generated project's entrypoint. Does not import MLflow."""
import os
import subprocess
import sys
import yaml
from .doctor import _expected_env, _locate
from .schema import TEMPLATES, validate_metadata
from .templates import TemplateError, template_names

def _allowed_templates():
    try:
        found = template_names()
    except TemplateError:
        found = ()
    return tuple(dict.fromkeys((*TEMPLATES, *found)))

def run_project(path, capture=False):
    """Execute src/<package>/main.py with GOLDENPATH_* set from project.yaml.

    capture=True collects the entrypoint's output and writes it to this process,
    so a caller can redirect it. The command-line default leaves the streams alone.
    """
    root, config = _locate(path)
    if not config.is_file():
        print(f"error: {config} not found", file=sys.stderr)
        return 2
    try:
        meta = yaml.safe_load(config.read_text()) or {}
    except yaml.YAMLError as exc:
        print(f"error: {config} is not valid YAML: {exc}", file=sys.stderr)
        return 2
    if not isinstance(meta, dict):
        print("error: invalid metadata:", file=sys.stderr)
        print("  - metadata must be a mapping", file=sys.stderr)
        return 1
    errors = validate_metadata(meta, templates=_allowed_templates())
    if errors:
        print("error: invalid metadata:", file=sys.stderr)
        for item in errors:
            print(f"  - {item}", file=sys.stderr)
        return 1
    package = str(meta["name"]).replace("-", "_")
    script = root / "src" / package / "main.py"
    if not script.is_file():
        print(f"error: entrypoint not found: {script}", file=sys.stderr)
        return 2
    env = os.environ.copy()
    env.update(_expected_env(meta))
    src = str(root / "src")
    previous = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src if not previous else src + os.pathsep + previous
    kwargs = {"cwd": root, "env": env}
    if capture:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
        kwargs["text"] = True
    proc = subprocess.run([sys.executable, "-m", f"{package}.main"], **kwargs)
    if capture:
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
    return proc.returncode
