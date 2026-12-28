"""Run a generated project's entrypoint. Does not import MLflow."""
import difflib
import hashlib
import os
import subprocess
import sys
from datetime import datetime, timezone
import yaml
from .doctor import _expected_env, _locate
from .schema import TEMPLATES, validate_metadata
from .targets import TargetError, assess, discover_targets, format_plan
from .templates import TemplateError, template_names

RECORD = "records/stdout.txt"
STDERR_RECORD = "records/stderr.txt"
STATUS = "records/status.txt"
_STATUS_FIELDS = (
    "verdict", "exit_code", "time", "stdout_sha256",
    "owner", "project", "cost_center", "environment",
    "baseline_kept", "last_exit_code",
)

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
    prints a diff against the previous file. A non-zero exit does not write
    or replace that file, and it prints no record-change line. The same runs
    save stderr to records/stderr.txt, which is not part of the diff.
    A run that updates the baseline then writes records/status.txt.
    A non-zero run leaves those baseline fields and records that the
    baseline was kept. It does not import MLflow.
    target names a registry entry. --target wins over compute_target. The fit
    plan is printed, then the entrypoint runs on this machine. Nothing is copied.
    An unknown name exits 2 before the entrypoint. A fit error does not.
    device_class cpu also prints that this run is cpu and the GPU is not used.
    That line is not part of the stdout record. entry_file must name
    config/entry.local. A missing or empty file exits 2 before the entrypoint.
    check does not require that file. Record status lines go to stderr.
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
    local = _require_local_entry(root, meta)
    if local:
        return local
    if meta.get("stdout_record") is True:
        record = True
    named = _named_target(meta, target)
    if named:
        fit = _show_plan(meta, named)
        if fit:
            return fit
    _describe_local_cpu(meta)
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
        problem = _write_stderr(root, proc.stderr or "")
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return proc.returncode or 2
        # A failed entry must not replace the stdout baseline, even when it
        # printed a partial line. No record-change status is printed.
        if proc.returncode != 0:
            problem = _write_status(root, meta, kept=True, exit_code=proc.returncode)
            if problem:
                print(f"error: {problem}", file=sys.stderr)
                return proc.returncode or 2
            return proc.returncode
        problem, verdict = _write_record(root, stdout, proc.returncode)
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return proc.returncode or 2
        code = 1 if verdict == "empty" else proc.returncode
        problem = _write_status(root, meta, kept=False, exit_code=code, verdict=verdict)
        if problem:
            print(f"error: {problem}", file=sys.stderr)
            return code or 2
        # check does not read the record, so a zero exit with no stdout is reported here.
        if verdict == "empty":
            return 1
    return proc.returncode


def _describe_local_cpu(meta):
    """Say this process is a cpu job. A named GPU target is not what ran.

    Printed before the entrypoint, so it is not part of records/stdout.txt.
    It does not refuse the run and it does not copy.
    """
    if meta.get("device_class") != "cpu":
        return
    print("device_class: cpu")
    print("gpu_used: false")
    print("This cpu job runs on this machine.")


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


def _write_stderr(root, text):
    """Save stderr next to the stdout record. Return an error string, or None.

    The diff never reads this file. A failed run still writes it.
    """
    path = root / STDERR_RECORD
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    except OSError as exc:
        return f"could not write the stderr record: {exc}"
    return None


def _write_record(root, text, returncode):
    """Save stdout. Return (error or None, verdict or None). The file is only stdout.

    A zero exit with no stdout prints record: empty. check never sees this.
    """
    path = root / RECORD
    blank = returncode == 0 and not text.strip()
    try:
        previous = path.read_text() if path.is_file() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        if previous is None:
            path.write_text(text)
            _record_status(blank, "wrote")
            return None, "empty" if blank else "wrote"
        if previous == text:
            _record_status(blank, "unchanged")
            return None, "empty" if blank else "unchanged"
        path.write_text(text)
        _record_status(blank, "changed")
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
        return f"could not write the record: {exc}", None
    return None, "empty" if blank else "changed"


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_status(root):
    path = root / STATUS
    found = {}
    if not path.is_file():
        return found
    for line in path.read_text().splitlines():
        if ": " not in line:
            continue
        key, value = line.split(": ", 1)
        found[key] = value
    return found


def _stdout_digest(root):
    path = root / RECORD
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record_problems(path):
    """Compare the sidecar to the stdout file. Read only. Never runs.

    A missing stdout record or a missing sidecar is not a failure.
    Both files must exist before the hash or the four identity fields
    are compared with config/project.yaml.
    """
    root, config = _locate(path)
    if not (root / RECORD).is_file() or not (root / STATUS).is_file():
        return []
    if not config.is_file():
        return []
    try:
        meta = yaml.safe_load(config.read_text()) or {}
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(meta, dict):
        return []
    found = _read_status(root)
    problems = []
    actual = _stdout_digest(root)
    claimed = found.get("stdout_sha256", "")
    if claimed != actual:
        problems.append(f"{STATUS} stdout_sha256 / {actual} / {claimed}")
    for key in ("owner", "project", "cost_center", "environment"):
        expected = str(meta.get(key, ""))
        got = found.get(key, "")
        if got != expected:
            problems.append(f"{STATUS} {key} / {expected} / {got}")
    return problems


def _container_state(name):
    """Docker's status word for one container. A missing container is absent."""
    completed = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Status}}", name],
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        return "absent"
    return (completed.stdout or "").strip() or "absent"


def report_status(path, probe=None):
    """Print the project name, the sidecar, and whether the hash matches.

    Does not start the entrypoint, write a file, or search from the home
    directory. A missing sidecar is said and returns 0. A hash mismatch
    returns 1. A missing project returns 2. An always-on project also
    prints whether its container is running. That line does not change
    the exit code.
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
    if not isinstance(meta, dict) or not str(meta.get("name", "")).strip():
        print("error: invalid metadata:", file=sys.stderr)
        print("  - name is required", file=sys.stderr)
        return 1
    print(str(meta["name"]))
    resources = meta.get("resources")
    project = meta.get("project")
    environment = meta.get("environment")
    if (
        isinstance(resources, dict)
        and resources.get("trigger") == "always_on"
        and isinstance(project, str)
        and isinstance(environment, str)
    ):
        container = f"goldenpath-{project}-{environment}"
        state = (probe or _container_state)(container)
        print(f"container: {container} {state}")
    sidecar = root / STATUS
    if not sidecar.is_file():
        print(f"{STATUS}: missing")
        return 0
    text = sidecar.read_text()
    print(STATUS)
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    actual = _stdout_digest(root)
    claimed = _read_status(root).get("stdout_sha256", "")
    if actual is not None and claimed == actual:
        print("hash: matches")
        return 0
    print("hash: mismatch")
    print(f"stdout_sha256: {claimed}")
    print("found: missing" if actual is None else f"found: {actual}")
    return 1


def _write_status(root, meta, kept, exit_code, verdict=None):
    """Write records/status.txt after the stdout decision. Not the stdout file.

    A non-zero run, and an unchanged run, keep the baseline fields.
    An unchanged run may refresh the time. A failure records that the
    baseline was kept.
    """
    previous = _read_status(root)
    if kept or verdict == "unchanged":
        data = {key: previous.get(key, "") for key in _STATUS_FIELDS}
        data["time"] = _now()
        data["baseline_kept"] = "yes" if kept else "no"
        data["last_exit_code"] = str(exit_code)
    else:
        stdout = root / RECORD
        digest = hashlib.sha256(stdout.read_bytes()).hexdigest() if stdout.is_file() else ""
        data = {
            "verdict": verdict or "",
            "exit_code": str(exit_code),
            "time": _now(),
            "stdout_sha256": digest,
            "owner": str(meta.get("owner", "")),
            "project": str(meta.get("project", "")),
            "cost_center": str(meta.get("cost_center", "")),
            "environment": str(meta.get("environment", "")),
            "baseline_kept": "no",
            "last_exit_code": str(exit_code),
        }
    text = "".join(f"{key}: {data.get(key, '')}\n" for key in _STATUS_FIELDS)
    path = root / STATUS
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    except OSError as exc:
        return f"could not write the status record: {exc}"
    return None


def _require_local_entry(root, meta):
    """Return 2 when the gitignored command file is missing or empty.

    check does not call this. The command stays in the file, not in project.yaml.
    """
    pointer = meta.get("entry_file")
    if not isinstance(pointer, str) or not pointer.strip():
        return None
    rel = pointer.strip()
    path = root / rel
    if not path.is_file():
        print(f"error: entry file not found: {rel}", file=sys.stderr)
        return 2
    try:
        text = path.read_text()
    except OSError as exc:
        print(f"error: could not read entry file: {exc}", file=sys.stderr)
        return 2
    if not text.strip():
        print(f"error: entry file is empty: {rel}", file=sys.stderr)
        return 2
    return None


def _record_status(blank, kind):
    """Status is stderr. A script with no trailing newline must not glue to it."""
    if blank:
        print(f"record: empty {RECORD}", file=sys.stderr)
        return
    if kind == "unchanged":
        print("record: unchanged", file=sys.stderr)
        return
    print(f"record: {kind} {RECORD}", file=sys.stderr)
