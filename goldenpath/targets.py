"""Named compute targets. Listing them does not connect to them."""
import os
from pathlib import Path
import yaml
from .port import plan_port
from .schema import SLUG

CAPABILITY_KEYS = {"gpu", "arch", "memory_gb", "gpu_memory_gb", "unified_memory_gb"}
MEMORY_KEYS = ("gpu_memory_gb", "unified_memory_gb", "memory_gb")


class TargetError(Exception):
    pass


def shipped_targets_path():
    packaged = Path(__file__).resolve().parent / "builtin_targets.yaml"
    if packaged.is_file():
        return packaged
    return Path(__file__).resolve().parents[1] / "examples" / "targets.yaml"


def load_targets(path):
    path = Path(path)
    if not path.is_file():
        raise TargetError(f"{path} not found")
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise TargetError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
        raise TargetError(f"{path} must contain a targets list")
    found = {}
    for item in data["targets"]:
        target = _one_target(item, path)
        if target["name"] in found:
            raise TargetError(f"duplicate target {target['name']!r} in {path}")
        found[target["name"]] = target
    if not found:
        raise TargetError(f"{path} has no targets")
    return found


def _one_target(item, path):
    if not isinstance(item, dict):
        raise TargetError(f"a target in {path} must be a mapping")
    name = item.get("name")
    if not isinstance(name, str) or not SLUG.match(name.strip()):
        raise TargetError(f"target name {name!r} is invalid (lowercase slug)")
    kind = item.get("type")
    if not isinstance(kind, str) or not SLUG.match(kind.strip()):
        raise TargetError(f"{name} type {kind!r} is invalid (lowercase slug)")
    host = item.get("host")
    endpoint = item.get("endpoint")
    if not any(isinstance(value, str) and value.strip() for value in (host, endpoint)):
        raise TargetError(f"{name} needs a host or an endpoint")
    caps = item.get("capabilities", {})
    if not isinstance(caps, dict):
        raise TargetError(f"{name} capabilities must be a mapping")
    unknown = set(caps) - CAPABILITY_KEYS
    if unknown:
        raise TargetError(f"{name} has unknown capabilities: {', '.join(sorted(unknown))}")
    if "gpu" in caps and not isinstance(caps["gpu"], bool):
        raise TargetError(f"{name} capabilities.gpu must be true or false")
    if "arch" in caps and (not isinstance(caps["arch"], str) or not caps["arch"].strip()):
        raise TargetError(f"{name} capabilities.arch must be a string")
    for key in MEMORY_KEYS:
        if key in caps and type(caps[key]) not in (int, float):
            raise TargetError(f"{name} capabilities.{key} must be a number")
    labels = item.get("labels", {})
    if not isinstance(labels, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in labels.items()
    ):
        raise TargetError(f"{name} labels must be a mapping of strings")
    return {
        "name": name.strip(),
        "type": kind.strip(),
        "host": host.strip() if isinstance(host, str) else "",
        "endpoint": endpoint.strip() if isinstance(endpoint, str) else "",
        "capabilities": caps,
        "labels": labels,
    }


def discover_targets(explicit=None):
    """User file if they opted in, otherwise the shipped example fleet."""
    if explicit:
        return load_targets(explicit)
    env = os.environ.get("GOLDENPATH_TARGETS")
    if env:
        return load_targets(env)
    candidates = [
        Path.cwd() / "targets.yaml",
        Path.home() / ".config" / "goldenpath" / "targets.yaml",
    ]
    for path in candidates:
        if path.is_file():
            return load_targets(path)
    shipped = shipped_targets_path()
    if shipped.is_file():
        return load_targets(shipped)
    raise TargetError("no targets.yaml found and the example fleet is missing")


def format_registry(targets):
    lines = []
    for target in targets.values():
        caps = target["capabilities"]
        parts = [f"{target['name']}", f"type={target['type']}"]
        if target.get("host"):
            parts.append(f"host={target['host']}")
        if target.get("endpoint"):
            parts.append(f"endpoint={target['endpoint']}")
        for key in ("gpu", "arch", "memory_gb", "gpu_memory_gb", "unified_memory_gb"):
            if key in caps:
                parts.append(f"{key}={caps[key]}")
        if target["labels"]:
            labels = ",".join(f"{key}={value}" for key, value in target["labels"].items())
            parts.append(f"labels={labels}")
        lines.append("  ".join(parts))
    return "\n".join(lines)


def assess(meta, target):
    """Fit one project against one target.

    Returns (errors, plan). An empty error list means the job can start.
    A CPU job on a GPU box is a port, not a failure. No connection is opened.
    """
    needs = list(meta.get("needs") or [])
    device = meta.get("device_class")
    data = meta.get("data") or []
    if device is None:
        if "model_endpoint" in needs:
            device = "model_endpoint"
        elif "cuda" in needs:
            device = "cuda"
        elif data:
            device = "cpu"
    if device is None:
        return [], None
    job = {"device_class": device, "data": data}
    if device == "model_endpoint":
        job["weights_gb"] = meta.get("weights_gb")
    plan = plan_port(job, target)
    if plan["starts"]:
        return [], plan
    return [plan["message"]], plan


def format_plan(plan):
    lines = [
        f"port: {plan['target']}",
        f"starts: {str(plan['starts']).lower()}",
        f"action: {plan['action']}",
        f"device_class: {plan['device_class']}",
        f"gpu_used: {str(plan['gpu_used']).lower()}",
    ]
    if plan["sync"]:
        for item in plan["sync"]:
            lines.append(
                f"sync: {item['name']} from {item['from_host']}:{item['path']} to {item['to']}"
            )
    else:
        lines.append("sync: none")
    lines.append(plan["message"])
    return "\n".join(lines)
