"""Optional org policy. No file and no flag means no extra rules."""
import os
import re
from pathlib import Path
import yaml

KNOWN = {
    "name",
    "required_fields",
    "environments",
    "templates",
    "cost_center_allow",
    "project_allow",
}

class PolicyError(Exception):
    pass

def load_policy(path):
    path = Path(path)
    if not path.is_file():
        raise PolicyError(f"{path} not found")
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise PolicyError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PolicyError(f"{path} must be a mapping")
    unknown = set(data) - KNOWN
    if unknown:
        raise PolicyError(f"{path} has unknown fields: {', '.join(sorted(unknown))}")
    if "required_fields" in data and (
        not isinstance(data["required_fields"], list)
        or not all(isinstance(item, str) and item.strip() for item in data["required_fields"])
    ):
        raise PolicyError("required_fields must be a list of field names")
    for key in ("environments", "templates"):
        if key in data and (
            not isinstance(data[key], list)
            or not all(isinstance(item, str) and item.strip() for item in data[key])
        ):
            raise PolicyError(f"{key} must be a list of strings")
    for key in ("cost_center_allow", "project_allow"):
        if key not in data:
            continue
        if not isinstance(data[key], str) or not data[key].strip():
            raise PolicyError(f"{key} must be a regular expression")
        try:
            re.compile(data[key])
        except re.error as exc:
            raise PolicyError(f"{key} is not a valid regular expression: {exc}") from exc
    data.setdefault("name", path.stem)
    return data

def discover_policy(explicit=None, project_dir=None):
    """Return a policy mapping, or None when the user did not opt in."""
    if explicit:
        return load_policy(explicit)
    env = os.environ.get("GOLDENPATH_POLICY")
    if env:
        return load_policy(env)
    candidates = [Path.cwd() / "goldenpath-policy.yaml"]
    if project_dir is not None:
        candidates.append(Path(project_dir) / "goldenpath-policy.yaml")
    for path in candidates:
        if path.is_file():
            return load_policy(path)
    return None

def enforce_policy(meta, policy):
    """Return error strings. Each one names the rule that failed."""
    if not policy:
        return []
    name = policy.get("name") or "policy"
    errors = []
    for field in policy.get("required_fields") or []:
        value = meta.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is required by rule required_fields ({name})")
    environment = meta.get("environment")
    if "environments" in policy and environment not in policy["environments"]:
        allowed = ", ".join(policy["environments"])
        errors.append(
            f"environment {environment!r} violates rule environments ({name}): allowed {allowed}"
        )
    template = meta.get("template")
    if "templates" in policy and template not in policy["templates"]:
        allowed = ", ".join(policy["templates"])
        errors.append(
            f"template {template!r} violates rule templates ({name}): allowed {allowed}"
        )
    for field, rule in (("cost_center", "cost_center_allow"), ("project", "project_allow")):
        if rule not in policy:
            continue
        value = str(meta.get(field) or "")
        if re.fullmatch(policy[rule], value) is None:
            errors.append(f"{field} {value!r} violates rule {rule} ({name}): {policy[rule]}")
    return errors
