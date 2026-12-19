"""Write a thin Terraform root and report pin bumps. Never applies."""
import re
import sys
from pathlib import Path
from .compose import read_composition
from .doctor import _expected_env
from .tags import tag_map

_MISMATCH = re.compile(r"^(.+) is pinned to (\S+) but the module is (\S+)$")
_ROOT = Path("infra") / "main.tf"
_WORKFLOW = Path(".github") / "workflows" / "ci.yml"


def write_composition(path, modules_root=None, recipes_root=None):
    """Write infra/main.tf and, with the ci module, a workflow. Apply nothing."""
    file, data, errors, selected, code = read_composition(
        path, modules_root=modules_root, recipes_root=recipes_root,
    )
    if not file.is_file():
        print(f"error: {file} not found", file=sys.stderr)
        return 2
    if code == 2:
        print(f"error: {file} is not valid YAML: {errors[0]}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print("error: composition must be a mapping", file=sys.stderr)
        return 1
    if errors:
        _print_invalid(errors)
        return 1
    root = file.parent
    written = []
    tf = root / _ROOT
    tf.parent.mkdir(parents=True, exist_ok=True)
    tf.write_text(render_root(data, selected))
    written.append(_ROOT.as_posix())
    if any("ci" in module["capabilities"] for module in selected):
        workflow = root / _WORKFLOW
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text(render_workflow(data["metadata"]))
        written.append(_WORKFLOW.as_posix())
    for rel in written:
        print(f"Wrote {rel}")
    print("applied: no")
    print("Next: pins are in infra/main.tf. Nothing was applied.")
    return 0


def upgrade_check(path, modules_root=None, recipes_root=None):
    """Print pin bumps. Do not edit the composition, the root, or any cloud."""
    file, data, errors, selected, code = read_composition(
        path, modules_root=modules_root, recipes_root=recipes_root,
    )
    if not file.is_file():
        print(f"error: {file} not found", file=sys.stderr)
        return 2
    if code == 2:
        print(f"error: {file} is not valid YAML: {errors[0]}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print("error: composition must be a mapping", file=sys.stderr)
        return 1
    if errors and not all(_MISMATCH.match(item) for item in errors):
        _print_invalid(errors)
        return 1
    lines = ["upgrade check: read-only"]
    bumped = False
    for module in selected:
        pin = str(module.get("pin") or "")
        have = str(module["version"])
        if pin != have:
            lines.append(f"{module['name']} {pin} -> {have}")
            lines.append("--- pin")
            lines.append(f"-version: {pin}")
            lines.append("+++ module")
            lines.append(f"+version: {have}")
            bumped = True
        else:
            lines.append(f"{module['name']} {pin}")
    if not bumped:
        lines.append("no bumps")
    lines.append("no pins were changed")
    lines.append("no resources will be created")
    print("\n".join(lines))
    return 1 if bumped else 0


def render_root(data, selected):
    """HCL that names pins and tags. It does not contain module bodies."""
    meta = data["metadata"]
    profile = _profile(data)
    lines = [
        "# Thin root. Modules are referenced by version.",
        "# Bodies are not in this file. goldenpath does not apply this root.",
        "",
        "locals {",
        f"  account = {_hcl(profile.get('account', ''))}",
        f"  region  = {_hcl(profile.get('region', ''))}",
        f"  network = {_hcl(profile.get('network', ''))}",
        "  tags = {",
    ]
    for key, value in tag_map(meta).items():
        lines.append(f"    {_hcl(key)} = {_hcl(value)}")
    lines.append("  }")
    lines.append("}")
    lines.append("")
    for module in selected:
        block = module["name"].replace("-", "_")
        lines.append(f"module {_hcl(block)} {{")
        lines.append(f"  source  = {_hcl('goldenpath://modules/' + module['name'])}")
        lines.append(f"  version = {_hcl(module['version'])}")
        for key, value in module.get("provided", {}).items():
            if isinstance(value, str):
                lines.append(f"  {key} = {_hcl(value)}")
        lines.append("  tags    = local.tags")
        lines.append("}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_workflow(meta):
    """CI env from the composition. Emitted only when a ci module is selected."""
    lines = ["name: ci", "on: [push, pull_request]", "env:"]
    for key, value in _expected_env(meta).items():
        lines.append(f"  {key}: {_yaml(value)}")
    lines.extend([
        "jobs:",
        "  compose:",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - uses: actions/checkout@v4",
        "      - uses: The-Good-Neighbor/goldenpath@main",
        "        with:",
        "          path: .",
        "      - run: goldenpath compose",
        "",
    ])
    return "\n".join(lines)


def _profile(data):
    profiles = data.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        return {}
    environment = str(data.get("metadata", {}).get("environment") or "")
    if environment in profiles and isinstance(profiles[environment], dict):
        return profiles[environment]
    first = next(iter(profiles.values()))
    return first if isinstance(first, dict) else {}


def _hcl(value):
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def _yaml(value):
    text = str(value)
    if text == "" or any(ch in text for ch in ":#{}[]&*!|>%@`'\""):
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return text


def _print_invalid(errors):
    print("error: composition is invalid:", file=sys.stderr)
    for item in errors:
        print(f"  - {item}", file=sys.stderr)
