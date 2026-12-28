"""Metadata schema and validation. Clean-room, generic concepts only."""
import re
from pathlib import Path

ENVIRONMENTS = ("sandbox", "dev", "test", "staging", "prod")
TEMPLATES = ("ml-pipeline", "agent", "data-pipeline", "eval", "compare", "train")
REQUIRED = ("name", "owner", "project", "cost_center", "environment", "template")
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
LOCAL_ENTRY = "config/entry.local"
COST_CENTER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
STAMP = re.compile(r"^[0-9a-f]{64}$")
OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{1,127}$")

def deploy_file_error(value):
    """Return an error, or None when deploy_file is a relative in-project path."""
    if not isinstance(value, str) or not value.strip():
        return "deploy_file must be a relative path inside the project"
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        return "deploy_file must be a relative path inside the project"
    return None

def validate_metadata(meta, templates=None):
    """Return list of error strings; empty means valid.

    templates, when set, is the allow-list (built-ins plus discovered names).
    """
    errors = []
    if not isinstance(meta, dict):
        return ["metadata must be a mapping"]
    for field in REQUIRED:
        v = meta.get(field)
        if v is None or (isinstance(v, str) and not v.strip()):
            errors.append(f"{field} is required and must not be blank")
    def check(field, pattern, hint):
        v = meta.get(field)
        if isinstance(v, str) and v.strip() and not pattern.match(v.strip()):
            errors.append(f"{field} {v!r} is invalid ({hint})")
    check("name", SLUG, "lowercase slug: a-z, 0-9, -, _")
    check("project", SLUG, "lowercase slug: a-z, 0-9, -, _")
    check("owner", OWNER, "handle or email, no spaces")
    check("cost_center", COST_CENTER, "alphanumeric, ., _, -; no spaces")
    env = meta.get("environment")
    if isinstance(env, str) and env.strip() and env.strip() not in ENVIRONMENTS:
        errors.append(f"environment {env!r} must be one of {', '.join(ENVIRONMENTS)}")
    allowed = tuple(templates) if templates is not None else TEMPLATES
    tpl = meta.get("template")
    if isinstance(tpl, str) and tpl.strip() and tpl.strip() not in allowed:
        errors.append(f"template {tpl!r} must be one of {', '.join(allowed)}")
    _check_compute(meta, errors)
    _check_resources(meta, errors)
    return errors

STORES = ("none", "directory", "sqlite", "postgres")
TRIGGERS = ("manual", "always_on")
DEVICES = ("cpu", "cuda", "model_endpoint")


def _valid_port(value):
    """A host port. True is an int in Python, and it is not a port."""
    return type(value) is int and 1 <= value <= 65535


def _check_resources(meta, errors):
    """Optional resources. Absent matches a project from before this field."""
    if "resources" not in meta:
        return
    resources = meta.get("resources")
    if not isinstance(resources, dict):
        errors.append("resources must be a mapping")
        return
    unknown = sorted(key for key in resources if key not in ("store", "trigger", "port"))
    if unknown:
        errors.append("resources keys must be store, trigger, and port")
    if "store" in resources and resources.get("store") not in STORES:
        errors.append("resources.store must be none, directory, sqlite, or postgres")
    if "trigger" in resources and resources.get("trigger") not in TRIGGERS:
        errors.append("resources.trigger must be manual or always_on")
    trigger = resources.get("trigger")
    if "port" in resources:
        if trigger != "always_on":
            errors.append("resources.port is set only when trigger is always_on")
        elif not _valid_port(resources.get("port")):
            errors.append("resources.port must be an integer from 1 to 65535")
    if resources.get("store") == "postgres" and "deploy_file" in meta:
        errors.append("set deploy_file or resources.store postgres, not both")
    if trigger == "always_on" and "deploy_file" in meta:
        errors.append("set deploy_file or resources.trigger always_on, not both")


NEEDS = ("cuda", "model_endpoint")

def _check_compute(meta, errors):
    """Optional target fields. Absent means v0.1 with no placement check."""
    if "compute_target" in meta:
        value = meta.get("compute_target")
        if not isinstance(value, str) or not SLUG.match(value.strip()):
            errors.append(f"compute_target {value!r} is invalid (lowercase slug)")
    needs = meta.get("needs") if "needs" in meta else None
    if "needs" in meta and (
        not isinstance(needs, list) or not all(isinstance(item, str) and item in NEEDS for item in needs)
    ):
        errors.append(f"needs must be a list of: {', '.join(NEEDS)}")
    device = meta.get("device_class") if "device_class" in meta else None
    if "device_class" in meta and device not in DEVICES:
        errors.append("device_class must be cpu, cuda, or model_endpoint")
    if device == "cpu" and isinstance(needs, list) and "cuda" in needs:
        errors.append("device_class cpu cannot declare need cuda")
    if "weights_gb" in meta and type(meta.get("weights_gb")) not in (int, float):
        errors.append("weights_gb must be a number")
    if "stdout_record" in meta and type(meta.get("stdout_record")) is not bool:
        errors.append("stdout_record must be true or false")
    if "template_stamp" in meta:
        value = meta.get("template_stamp")
        if not isinstance(value, str) or STAMP.match(value) is None:
            errors.append("template_stamp must be a sha256 hex digest")
    if "deploy_file" in meta:
        found = deploy_file_error(meta.get("deploy_file"))
        if found:
            errors.append(found)
    if "entry" in meta:
        value = meta.get("entry")
        if not isinstance(value, str) or not value.strip():
            errors.append("entry must be a command string")
    if "entry_cwd" in meta:
        value = meta.get("entry_cwd")
        if not isinstance(value, str) or not value.strip():
            errors.append("entry_cwd must be a directory path")
    has_entry_file = "entry_file" in meta
    if has_entry_file:
        value = meta.get("entry_file")
        if not isinstance(value, str) or value.strip() != LOCAL_ENTRY:
            errors.append(f"entry_file must be {LOCAL_ENTRY}")
    if "entry" in meta and has_entry_file:
        errors.append("set entry or entry_file, not both")
    wants_endpoint = device == "model_endpoint" or (
        isinstance(needs, list) and "model_endpoint" in needs
    )
    if wants_endpoint and type(meta.get("weights_gb")) not in (int, float):
        errors.append("model_endpoint requires weights_gb")
    if "data" not in meta:
        return
    data = meta.get("data")
    if not isinstance(data, list):
        errors.append("data must be a list of bindings")
        return
    for item in data:
        if not isinstance(item, dict):
            errors.append("each data binding must be a mapping")
            continue
        for key in ("name", "host", "path"):
            value = item.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"data binding {key} is required")

def normalize(meta):
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in meta.items() if v not in (None, "")}
