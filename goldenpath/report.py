"""Print a local note for each named project. Do not phone home."""

_FIELDS = ("name", "project", "owner", "cost_center", "environment", "template")


def _present(meta, key):
    if key not in meta:
        return None
    value = meta[key]
    return f"{key}: " + ("" if value is None else str(value))

def report_block(meta, policy_lines, path):
    """The path that was named, then identity lines.

    template_version and template_stamp are printed only when present.
    policy_lines is `policy: none`, `policy: ok`, or the rule errors from
    enforce_policy. This does not hash template files.
    """
    lines = [f"path: {path}"]
    lines.extend(f"{key}: {meta[key]}" for key in _FIELDS)
    for key in ("template_version", "template_stamp"):
        line = _present(meta, key)
        if line is not None:
            lines.append(line)
    lines.extend(policy_lines)
    return "\n".join(lines)
