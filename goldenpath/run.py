"""Run a generated project's entrypoint. Does not import MLflow."""
import difflib
import os
import subprocess
import sys
import yaml
from .doctor import _expected_env, _locate
from .schema import TEMPLATES, validate_metadata
from .targets import TargetError, assess, discover_targets, format_plan
from .templates import TemplateError, template_names

RECORD = "records/stdout.txt"

def _allowed_templates():
    try:
        found = template_names()
    except TemplateError:
        found = ()
    return tuple(dict.fromkeys((*TEMPLATES, *found)))

def run_project(path, capture=False, record=False, target=None):
    """Execute src/<package>/main.py with GOLDENPATH_* set from project.yaml.

    capture=True collects the entrypoint's output and writes it to this process,
    so a caller can redirect it. The command-line default leaves the streams alone.
    record=True, or stdout_record: true, saves stdout to records/stdout.txt and
    prints a diff against the previous file. It does not import MLflow.
    target names a registry entry. --target wins over compute_target. The fit
    plan is printed, then the entrypoint runs on this machine. Nothing is copied.
    An unknown name exits 2 before the entrypoint. A fit error does not.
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
    if meta.get("stdout_record") is True:
        record = True
    named = _named_target(meta, target)
    if named:
        fit = _show_plan(meta, named)
        if fit:
            return fit
    env = os.environ.copy()
    env.update(_expected_env(meta))
    src = str(root / "src")
    previous = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src if not previous else src + os.pathsep + previous
    # The default path must not pass stdout, stderr, or text. Callers' fakes
    # accept only the command, the working directory, and the environment.
    kwargs = {"cwd": root, "env": env}
    pipe = capture or record
    if pipe:
        kwargs["stdout"] = subprocess.PIPE
        kwargs["stderr"] = subprocess.PIPE
        kwargs["text"] = True
    proc = subprocess.run([sys.executable, "-m", f"{package}.main"], **kwargs)
    stdout = ""
    if pipe:
        stdout = proc.stdout or ""
        if stdout:
            sys.stdout.write(stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
    if record:
        problem = _write_record(root, stdout)
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return proc.returncode or 2
    return proc.returncode


def _named_target(meta, target):
    """The flag wins. A blank name means this run has no plan."""
    if isinstance(target, str) and target.strip():
        return target.strip()
    raw = meta.get("compute_target")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return ""


def _show_plan(meta, target_name):
    """Print the fit plan. Return 2 when the registry cannot answer.

    A fit error is printed and does not stop the local run. Nothing is copied.
    """
    try:
        registry = discover_targets()
    except TargetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    found = registry.get(target_name)
    if found is None:
        known = ", ".join(registry)
        print(
            f"error: target {target_name!r} is not in the registry. known: {known}",
            file=sys.stderr,
        )
        return 2
    errors, plan = assess(meta, found)
    for item in errors:
        print(f"error: {item}", file=sys.stderr)
    if plan is not None:
        print(format_plan(plan))
    elif not errors:
        print(
            f"{target_name} satisfies {meta.get('name', 'project')}. "
            "No needs are declared."
        )
    return 0


def _write_record(root, text):
    """Save stdout. Return an error string, or None. The file is only stdout."""
    path = root / RECORD
    try:
        previous = path.read_text() if path.is_file() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        if previous is None:
            path.write_text(text)
            print(f"record: wrote {RECORD}")
            return None
        if previous == text:
            print("record: unchanged")
            return None
        path.write_text(text)
        print(f"record: changed {RECORD}")
        diff = "".join(difflib.unified_diff(
            previous.splitlines(keepends=True),
            text.splitlines(keepends=True),
            fromfile=RECORD,
            tofile="this run",
        ))
        if diff and not diff.endswith("\n"):
            diff += "\n"
        sys.stdout.write(diff)
    except OSError as exc:
        return f"could not write the record: {exc}"
    return None
