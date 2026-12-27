"""Discover template directories and render them with {{variable}} placeholders."""
import hashlib
import re
from pathlib import Path
import yaml
from .schema import SLUG, TEMPLATES

PLACEHOLDER = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")
VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

class TemplateError(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))

def builtin_root():
    """Repo checkouts use templates/. Wheels ship goldenpath/builtin_templates."""
    repo = Path(__file__).resolve().parents[1] / "templates"
    if (repo / "ml-pipeline" / "template.yaml").is_file():
        return repo
    return Path(__file__).resolve().parent / "builtin_templates"

def user_root(home=None):
    base = Path(home) if home is not None else Path.home()
    return base / ".config" / "goldenpath" / "templates"

def validate_manifest(directory):
    """Return error strings for one template directory. Empty means valid."""
    directory = Path(directory)
    manifest_path = directory / "template.yaml"
    if not manifest_path.is_file():
        return ["template.yaml is missing"]
    try:
        data = yaml.safe_load(manifest_path.read_text())
    except yaml.YAMLError as e:
        return [f"template.yaml is not valid YAML: {e}"]
    if not isinstance(data, dict):
        return ["template.yaml must be a mapping"]
    errors = []
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append("name is required")
    elif name != directory.name:
        errors.append(f"name {name!r} must match directory {directory.name!r}")
    elif not SLUG.match(name):
        errors.append(f"name {name!r} is invalid (lowercase slug)")
    description = data.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append("description is required")
    variables = data.get("variables", {})
    if not isinstance(variables, dict):
        errors.append("variables must be a mapping")
    else:
        for key, info in variables.items():
            if not VARIABLE.match(str(key)):
                errors.append(f"variable {key!r} is not a placeholder name")
            if info is None:
                continue
            if not isinstance(info, dict):
                errors.append(f"variable {key} must be a mapping")
                continue
            extra = set(info) - {"default", "description"}
            if extra:
                errors.append(f"variable {key} has unknown fields: {', '.join(sorted(extra))}")
            if "default" in info and not isinstance(info["default"], (str, int, float, bool)):
                errors.append(f"variable {key} default must be a scalar")
    files = data.get("files")
    if not isinstance(files, list) or not files:
        errors.append("files must be a non-empty list")
    else:
        for i, entry in enumerate(files):
            if not isinstance(entry, dict):
                errors.append(f"files[{i}] must be a mapping")
                continue
            dest = entry.get("dest")
            if not isinstance(dest, str) or not dest.strip():
                errors.append(f"files[{i}] dest is required")
            elif dest.startswith("/") or ".." in Path(dest).parts:
                errors.append(f"files[{i}] dest {dest!r} must stay inside the project")
            render = entry.get("render", "template")
            if render not in ("template", "metadata"):
                errors.append(f"files[{i}] render {render!r} is unknown")
                continue
            if render == "metadata":
                continue
            src = entry.get("src")
            if not isinstance(src, str) or not src.strip():
                errors.append(f"files[{i}] src is required")
            elif ".." in Path(src).parts or not (directory / src).is_file():
                errors.append(f"files[{i}] src {src!r} not found")
    return errors

def discover(home=None):
    """Map template name to directory. Later roots override earlier ones."""
    found = {}
    errors = []
    for root in (builtin_root(), user_root(home)):
        if not root.is_dir():
            continue
        for directory in sorted(p for p in root.iterdir() if p.is_dir()):
            if not (directory / "template.yaml").is_file():
                continue
            problems = validate_manifest(directory)
            if problems:
                errors.extend(f"{directory.name}: {item}" for item in problems)
                continue
            found[directory.name] = directory
    if errors:
        raise TemplateError(errors)
    return found

def template_names(home=None):
    found = discover(home)
    ordered = [name for name in TEMPLATES if name in found]
    ordered.extend(sorted(name for name in found if name not in ordered))
    return ordered

def render_text(text, ctx):
    missing = []
    def repl(match):
        key = match.group(1)
        if key not in ctx:
            missing.append(key)
            return ""
        return str(ctx[key])
    rendered = PLACEHOLDER.sub(repl, text)
    if missing:
        unique = list(dict.fromkeys(missing))
        raise TemplateError([f"unknown placeholder '{{{{{key}}}}}'" for key in unique])
    return rendered

def render_context(meta, variables):
    ctx = {}
    for key, info in (variables or {}).items():
        info = info or {}
        if key in meta and meta[key] not in (None, ""):
            ctx[key] = meta[key]
        elif "default" in info:
            ctx[key] = info["default"]
    for key, value in meta.items():
        if key not in ctx and value is not None:
            ctx[key] = value
    ctx["description"] = meta.get("description") or ctx.get("description") or ""
    ctx["pkg"] = str(meta.get("name") or ctx.get("name") or "").replace("-", "_")
    return ctx

def template_stamp(directory, spec):
    """sha256 of the template files a project is stamped from.

    The hash is the template source, not the rendered project, so the
    owner and the project name do not change it. config/project.yaml is
    not included. A later edit of the project does not change a stamp
    that was already written.
    """
    directory = Path(directory).resolve()
    digest = hashlib.sha256()
    entries = []
    for entry in spec.get("files") or []:
        dest = entry.get("dest")
        src = entry.get("src")
        if entry.get("render") == "metadata":
            continue
        if not isinstance(dest, str) or not isinstance(src, str):
            continue
        if dest == "config/project.yaml":
            continue
        source = (directory / src).resolve()
        try:
            source.relative_to(directory)
        except ValueError:
            raise TemplateError([f"src {src!r} escapes the template"])
        entries.append((dest, source))
    for dest, source in sorted(entries):
        digest.update(dest.encode("utf-8"))
        digest.update(b"\0")
        digest.update(source.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()

def load_template(name, home=None):
    found = discover(home)
    directory = found.get(name)
    if directory is None:
        known = ", ".join(template_names(home)) or "(none)"
        raise TemplateError([f"unknown template {name!r}; known templates: {known}"])
    data = yaml.safe_load((directory / "template.yaml").read_text())
    return directory, data
