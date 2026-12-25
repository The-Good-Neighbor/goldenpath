"""Check generated files still match config/project.yaml. Never edits that file."""
import re
import shlex
from pathlib import Path
import yaml
from .schema import LOCAL_ENTRY, TEMPLATES, validate_metadata
from .tags import format_tags
from .templates import TemplateError, template_names

ENV_KEYS = (
    "GOLDENPATH_NAME",
    "GOLDENPATH_PROJECT",
    "GOLDENPATH_OWNER",
    "GOLDENPATH_COST_CENTER",
    "GOLDENPATH_ENVIRONMENT",
    "GOLDENPATH_TEMPLATE",
    "GOLDENPATH_MANAGED_BY",
)

def _allowed_templates():
    try:
        found = template_names()
    except TemplateError:
        found = ()
    return tuple(dict.fromkeys((*TEMPLATES, *found)))

def _locate(path):
    p = Path(path)
    if p.is_file() and p.name == "project.yaml":
        root = p.parent.parent if p.parent.name == "config" else p.parent
        return root, p
    return p, p / "config" / "project.yaml"

def _env_keys(meta):
    keys = list(ENV_KEYS)
    if isinstance(meta.get("compute_target"), str) and meta["compute_target"].strip():
        keys.append("GOLDENPATH_COMPUTE_TARGET")
    return keys

def _expected_env(meta):
    env = {
        "GOLDENPATH_NAME": str(meta["name"]),
        "GOLDENPATH_PROJECT": str(meta["project"]),
        "GOLDENPATH_OWNER": str(meta["owner"]),
        "GOLDENPATH_COST_CENTER": str(meta["cost_center"]),
        "GOLDENPATH_ENVIRONMENT": str(meta["environment"]),
        "GOLDENPATH_TEMPLATE": str(meta["template"]),
        "GOLDENPATH_MANAGED_BY": "goldenpath",
    }
    if isinstance(meta.get("compute_target"), str) and meta["compute_target"].strip():
        env["GOLDENPATH_COMPUTE_TARGET"] = meta["compute_target"].strip()
    return env

def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value

def _readme_header(meta):
    description = meta.get("description") or ""
    bullets = "\n".join([
        f"- Owner: {meta['owner']}",
        f"- Project: {meta['project']}",
        f"- Cost center: {meta['cost_center']}",
        f"- Environment: {meta['environment']}",
        f"- Template: {meta['template']}",
    ])
    return f"# {meta['name']}\n\n{description}\n\n{bullets}\n"

def _parse_readme(text):
    lines = text.splitlines()
    found = {"name": None, "description": None}
    if lines and lines[0].startswith("# "):
        found["name"] = lines[0][2:].strip()
    first_bullet = next((i for i, line in enumerate(lines) if line.startswith("- ")), None)
    if first_bullet is None:
        found["description"] = "\n".join(lines[1:]).strip()
    else:
        found["description"] = "\n".join(lines[1:first_bullet]).strip()
    for line in lines:
        match = re.match(r"^- (Owner|Project|Cost center|Environment|Template): (.*)$", line)
        if match:
            found[match.group(1)] = match.group(2).strip()
    return found

def _check_readme(text, meta):
    found = _parse_readme(text)
    expected = {
        "name": str(meta["name"]),
        "description": meta.get("description") or "",
        "Owner": str(meta["owner"]),
        "Project": str(meta["project"]),
        "Cost center": str(meta["cost_center"]),
        "Environment": str(meta["environment"]),
        "Template": str(meta["template"]),
    }
    drifts = []
    for key, want in expected.items():
        got = found.get(key)
        if got != want:
            label = key if key in ("name", "description") else key
            drifts.append((f"{label}: {want}", f"{label}: {got}" if got is not None else "(missing)"))
    return drifts

def _fix_readme(text, meta):
    header = _readme_header(meta)
    match = re.search(r"^- Template:.*\n", text, re.M)
    if match:
        return header + text[match.end():]
    return header + text

def _label_map(text):
    found = {}
    for line in text.splitlines():
        match = re.match(r'^LABEL\s+(goldenpath\.\S+)="(.*)"\s*$', line.strip())
        if match:
            found[match.group(1)] = match.group(2)
    return found

def _expected_labels(meta):
    labels = {}
    for line in format_tags(meta, "docker").splitlines():
        match = re.match(r'^LABEL\s+(goldenpath\.\S+)="(.*)"$', line)
        if match:
            labels[match.group(1)] = match.group(2)
    return labels

def _check_labels(text, meta):
    found = _label_map(text)
    expected = _expected_labels(meta)
    drifts = []
    for key, value in expected.items():
        if key not in found:
            drifts.append((f'LABEL {key}="{value}"', "(missing)"))
        elif found[key] != value:
            drifts.append((f'LABEL {key}="{value}"', f'LABEL {key}="{found[key]}"'))
    for key, value in found.items():
        if key not in expected:
            drifts.append(("(absent)", f'LABEL {key}="{value}"'))
    return drifts

def _fix_dockerfile(text, meta):
    expected = format_tags(meta, "docker").splitlines()
    lines = text.splitlines(keepends=True)
    idxs = [i for i, line in enumerate(lines) if line.lstrip().startswith("LABEL goldenpath.")]
    block = [line + "\n" for line in expected]
    if not idxs:
        for i, line in enumerate(lines):
            if line.startswith("FROM "):
                return "".join(lines[:i + 1] + block + lines[i + 1:])
        return "".join(block) + text
    start, end = idxs[0], idxs[-1]
    middle = [line for line in lines[start:end + 1] if not line.lstrip().startswith("LABEL goldenpath.")]
    return "".join(lines[:start] + block + middle + lines[end + 1:])

def _env_map(text):
    found = {}
    for line in text.splitlines():
        match = re.match(r"^\s*(GOLDENPATH_[A-Z0-9_]+):\s*(.*?)\s*$", line)
        if match:
            found[match.group(1)] = _unquote(match.group(2))
    return found

def _check_env(text, meta):
    found = _env_map(text)
    expected = _expected_env(meta)
    drifts = []
    for key in _env_keys(meta):
        value = expected[key]
        if key not in found:
            drifts.append((f"{key}: {value}", "(missing)"))
        elif found[key] != value:
            drifts.append((f"{key}: {value}", f"{key}: {found[key]}"))
    for key, value in found.items():
        if key not in expected:
            drifts.append(("(absent)", f"{key}: {value}"))
    return drifts

def _fix_ci(text, meta):
    expected = _expected_env(meta)
    lines = text.splitlines(keepends=True)
    idxs = [i for i, line in enumerate(lines) if re.match(r"\s*GOLDENPATH_[A-Z0-9_]+:", line)]
    indent = "  "
    if idxs:
        indent = re.match(r"(\s*)", lines[idxs[0]]).group(1)
    block = [f"{indent}{key}: {expected[key]}\n" for key in _env_keys(meta)]
    if not idxs:
        for i, line in enumerate(lines):
            if line.strip() == "env:":
                return "".join(lines[:i + 1] + block + lines[i + 1:])
        return text
    start, end = idxs[0], idxs[-1]
    middle = [line for line in lines[start:end + 1] if not re.match(r"\s*GOLDENPATH_[A-Z0-9_]+:", line)]
    return "".join(lines[:start] + block + middle + lines[end + 1:])

CHECKS = (
    ("README.md", _check_readme, _fix_readme),
    ("Dockerfile", _check_labels, _fix_dockerfile),
    (".github/workflows/ci.yml", _check_env, _fix_ci),
)

def doctor(path, fix=False):
    """Return code, drift lines, error lines, fixed paths, project name."""
    root, yaml_path = _locate(path)
    if not yaml_path.is_file():
        return 2, [], [f"error: {yaml_path} not found"], [], None
    try:
        meta = yaml.safe_load(yaml_path.read_text()) or {}
    except yaml.YAMLError as exc:
        return 2, [], [f"error: {yaml_path} is not valid YAML: {exc}"], [], None
    if not isinstance(meta, dict):
        return 2, [], ["error: invalid metadata:", "  - metadata must be a mapping"], [], None
    problems = validate_metadata(meta, templates=_allowed_templates())
    if problems:
        lines = ["error: invalid metadata:"] + [f"  - {item}" for item in problems]
        return 2, [], lines, [], meta.get("name")
    before = yaml_path.read_bytes()
    drifts = []
    fixed = []
    for rel, check, repair in CHECKS:
        file_path = root / rel
        if not file_path.is_file():
            drifts.append(f"{rel} / (file) / (missing)")
            continue
        found = check(file_path.read_text(), meta)
        if not found:
            continue
        if fix:
            file_path.write_text(repair(file_path.read_text(), meta))
            fixed.append(rel)
            found = check(file_path.read_text(), meta)
        for expected, actual in found:
            drifts.append(f"{rel} / {expected} / {actual}")
    if yaml_path.read_bytes() != before:
        raise RuntimeError("doctor must not edit config/project.yaml")
    code = 1 if drifts else 0
    return code, drifts, [], fixed, meta.get("name")


def entrypoint_problems(path):
    """Report an old entrypoint. Never rewrites main.py.

    Only when the project names a command or records stdout. check calls this.
    doctor does not, so --fix cannot edit the entrypoint.
    """
    root, yaml_path = _locate(path)
    if not yaml_path.is_file():
        return []
    try:
        meta = yaml.safe_load(yaml_path.read_text()) or {}
    except yaml.YAMLError:
        return []
    if not isinstance(meta, dict) or not _wants_printed_lines(meta):
        return []
    package = str(meta.get("name", "")).replace("-", "_")
    script = root / "src" / package / "main.py"
    if not script.is_file():
        return []
    text = script.read_text()
    rel = script.relative_to(root)
    found = []
    if _dummy_accuracy(text):
        found.append(
            f"error: {rel} still logs accuracy=1.0. "
            "The printed lines are the result. check does not rewrite main.py."
        )
    if _swallows_capture(text):
        found.append(
            f"error: {rel} captures a command and does not write it back. "
            "check does not rewrite main.py."
        )
    if _rewrites_named_python(text) and _command_names_a_path(root, meta):
        found.append(
            f"error: {rel} rewrites a python3 filename. "
            "The command names a path. check does not rewrite main.py."
        )
    return found


def _wants_printed_lines(meta):
    if meta.get("stdout_record") is True:
        return True
    entry = meta.get("entry")
    if isinstance(entry, str) and entry.strip():
        return True
    pointer = meta.get("entry_file")
    return isinstance(pointer, str) and pointer.strip() == LOCAL_ENTRY


def _dummy_accuracy(text):
    return (
        'log_metric("accuracy", 1.0)' in text
        or "log_metric('accuracy', 1.0)" in text
    )


def _rewrites_named_python(text):
    """The old entrypoint rewrote any filename that started with python3."""
    return (
        '.startswith("python3")' in text
        or ".startswith('python3')" in text
    )


def _command_names_a_path(root, meta):
    """True when the configured command's first word contains a path separator.

    A missing entry file is not a failure here. check does not require it.
    A bare python3 does not trip this.
    """
    command = ""
    entry = meta.get("entry")
    if isinstance(entry, str) and entry.strip():
        command = entry.strip()
    else:
        pointer = meta.get("entry_file")
        if isinstance(pointer, str) and pointer.strip():
            path = root / pointer.strip()
            if path.is_file():
                try:
                    command = path.read_text().strip()
                except OSError:
                    command = ""
    if not command:
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    word = argv[0]
    return "/" in word or "\\" in word


def _swallows_capture(text):
    captures = (
        "capture_output=True" in text
        or "stdout=subprocess.PIPE" in text
        or "stdout=PIPE" in text
    )
    return captures and "sys.stdout.write" not in text
