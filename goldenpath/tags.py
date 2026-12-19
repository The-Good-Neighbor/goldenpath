"""Propagate one metadata record into each system's tag dialect."""
import json, re

def _k8s_value(v):
    v = re.sub(r"[^A-Za-z0-9_.-]", "-", str(v))[:63].strip("-_.")
    return v or "unknown"

def tag_map(meta):
    tags = {
        "goldenpath:name": meta["name"],
        "goldenpath:project": meta["project"],
        "goldenpath:owner": meta["owner"],
        "goldenpath:cost-center": meta["cost_center"],
        "goldenpath:environment": meta["environment"],
        "goldenpath:template": meta["template"],
        "goldenpath:managed-by": "goldenpath",
    }
    compute_target = meta.get("compute_target")
    if isinstance(compute_target, str) and compute_target.strip():
        tags["goldenpath:compute-target"] = compute_target.strip()
    return tags

def format_tags(meta, fmt):
    tags = tag_map(meta)
    if fmt == "aws":  # also Azure/GCP-style key=value, JSON for CLI --tags
        return json.dumps([{"Key": k, "Value": v} for k, v in tags.items()], indent=2)
    if fmt == "mlflow":
        return "\n".join(f"{k}={v}" for k, v in tags.items())
    if fmt == "docker":
        return "\n".join(f'LABEL {k.replace(":", ".")}="{v}"' for k, v in tags.items())
    if fmt == "k8s":
        lines = ["labels:"]
        for k, v in tags.items():
            lines.append(f"  {k.replace(':', '/')}: {_k8s_value(v)}")
        return "\n".join(lines)
    raise ValueError(f"unknown format {fmt!r}; use aws|mlflow|docker|k8s")
