"""Metadata schema and validation. Clean-room, generic concepts only."""
import re

ENVIRONMENTS = ("sandbox", "dev", "test", "staging", "prod")
TEMPLATES = ("ml-pipeline", "agent", "data-pipeline")
REQUIRED = ("name", "owner", "project", "cost_center", "environment", "template")
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")
COST_CENTER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{1,127}$")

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
    return errors

def normalize(meta):
    return {k: (v.strip() if isinstance(v, str) else v) for k, v in meta.items() if v not in (None, "")}
