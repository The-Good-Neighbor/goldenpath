"""Print a local note for each named project. Do not phone home."""

_FIELDS = ("name", "project", "owner", "cost_center", "environment", "template")


def report_block(meta, policy_lines):
    """Identity lines, then template_version only when the yaml already has it.

    policy_lines is `policy: none`, `policy: ok`, or the rule errors from
    enforce_policy. This does not hash template files.
    """
    lines = [f"{key}: {meta[key]}" for key in _FIELDS]
    if "template_version" in meta:
        value = meta["template_version"]
        lines.append("template_version: " + ("" if value is None else str(value)))
    lines.extend(policy_lines)
    return "\n".join(lines)
