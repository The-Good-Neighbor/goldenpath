"""Confirm compute targets, then write them.

Nothing here prompts or downloads a model. A keyword parser is the source
of truth for a plain-English description. A model already listening on
127.0.0.1 may only add names that parser did not produce. Keys, account
ids, and addresses are never written.
"""
import json
import re
import shlex
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

from .probe import collect_probe, destination_path, local_target
from .schema import SLUG
from .targets import TargetError, _one_target

HEADER = "# Written by `goldenpath targets onboard`. Other targets are kept.\n"
_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_STOP = {"a", "an", "the", "this", "that", "it", "is", "aws"}
_LEAK = re.compile(
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|wJalrXUtnFEMI|"
    r"123456789012|(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"
)
_REGION = re.compile(r"(?:us|eu|ap|sa|ca|me|af)-[a-z0-9]+-\d+")


def command_output(argv, timeout=5):
    """Stdout of a local command, or "" when it fails. Never raises."""
    try:
        out = subprocess.run(
            argv, check=False, capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if out.returncode != 0:
        return ""
    return out.stdout or ""


def loopback_endpoints(timeout=0.2):
    """Model ports on 127.0.0.1 only. A closed port is skipped."""
    found = []
    for port, kind in ((11434, "ollama"), (8000, "vllm")):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout):
                found.append({"host": "127.0.0.1", "port": port, "kind": kind})
        except OSError:
            continue
    return found


def ask_loopback(text, endpoints, timeout=2):
    """Ask a loopback model for extra targets. None means use keywords only."""
    if _bad(text or ""):
        return None
    for item in endpoints or []:
        if str(item.get("host") or "") != "127.0.0.1":
            continue
        try:
            port = int(item.get("port"))
        except (TypeError, ValueError):
            continue
        try:
            rows = _post_parse(port, text, timeout)
        except Exception:
            continue
        if rows:
            return rows
    return None


def parse_description(text, model_rows=None):
    """Targets from a sentence. Keyword rows win on name. Model rows only add."""
    rows = _keyword_targets(text or "")
    names = {row["name"] for row in rows}
    for raw in model_rows or []:
        row = _model_row(raw)
        if row and row["name"] not in names:
            rows.append(row)
            names.add(row["name"])
    return rows


def onboard(path=None, describe="", yes=False, home=None, run=None, probe=None,
            endpoints=(), ask_model=None, cwd=None):
    """Print the confirmation table. Write only when yes is true.

    Returns 0, or 2 when --yes finds a destination that is not a registry.
    A failed probe is still saved. This does not prompt.
    """
    text = describe or ""
    rows = _inventory(home, run, probe, endpoints, text, ask_model)
    printable = []
    for row in rows:
        item = _dumpable(row, _verify(row, run))
        if item is not None:
            printable.append(item)
    print(format_rows(printable))
    if not yes:
        print(_next(text, path, wrote=False))
        return 0
    if not printable:
        print("error: no targets to write", file=sys.stderr)
        return 2
    dest = destination_path(path, cwd=cwd, home=home)
    try:
        _write(dest, printable)
    except TargetError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {dest}")
    print(_next(text, path, wrote=True))
    return 0


def format_rows(rows):
    lines = []
    for row in rows:
        parts = [
            row["name"],
            f"type={row['type']}",
            f"verified={str(bool(row.get('verified'))).lower()}",
        ]
        if row.get("host"):
            parts.append(f"host={row['host']}")
        caps = row.get("capabilities") or {}
        for key in ("gpu", "arch", "memory_gb", "gpu_memory_gb", "unified_memory_gb"):
            if key in caps:
                value = caps[key]
                if isinstance(value, bool):
                    value = str(value).lower()
                parts.append(f"{key}={value}")
        labels = row.get("labels") or {}
        if labels:
            rendered = ",".join(f"{key}={value}" for key, value in labels.items())
            parts.append(f"labels={rendered}")
        lines.append("  ".join(parts))
    return "\n".join(lines)


def _inventory(home, run, probe, endpoints, describe, ask_model):
    home = Path.home() if home is None else Path(home)
    rows = []
    local = _local(run, probe, endpoints)
    if local:
        _place(rows, local)
    for row in _ssh_targets(_read(home / ".ssh" / "config")):
        _place(rows, row)
    for row in _aws_targets(_read(home / ".aws" / "config")):
        _place(rows, row)
    for row in _gcloud_targets(home):
        _place(rows, row)
    listed = _invoke(run, ["az", "account", "list", "--query", "[].name", "-o", "tsv"])
    for row in _azure_targets(listed):
        _place(rows, row)
    model_rows = None
    if describe.strip() and ask_model is not None and endpoints and not _bad(describe):
        try:
            model_rows = ask_model(describe)
        except Exception:
            model_rows = None
    have = {row["name"] for row in rows}
    for row in parse_description(describe, model_rows):
        if row["name"] in have:
            continue
        rows.append(row)
        have.add(row["name"])
    return rows


def _local(run, probe, endpoints):
    try:
        facts = probe if probe is not None else collect_probe(
            run=lambda argv, timeout=5: _invoke(run, argv)
        )
        row = local_target(facts)
    except (TargetError, OSError):
        return None
    labels = dict(row.get("labels") or {})
    if _invoke(run, ["docker", "info"]).strip():
        labels["docker"] = "true"
    for item in endpoints or []:
        if str(item.get("host") or "") != "127.0.0.1":
            continue
        kind = str(item.get("kind") or "")
        if kind in ("ollama", "vllm"):
            labels[kind] = "true"
    return _row(
        row["name"], row["type"], row.get("host") or row["name"],
        labels=labels, caps=row.get("capabilities") or {},
    )


def _ssh_targets(text):
    rows = []
    aliases = []

    def flush():
        nonlocal aliases
        for alias in aliases:
            row = _ssh_alias(alias)
            if row:
                rows.append(row)
        aliases = []

    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or re.match(r"(?i)^hostname\b", line):
            continue
        if re.match(r"(?i)^host\s+\S", line):
            flush()
            aliases = line.split(None, 1)[1].split()
    flush()
    return rows


def _ssh_alias(alias):
    name = alias.strip().lower()
    if not SLUG.match(name) or _bad(name):
        return None
    if name.startswith("pi"):
        kind = "pi"
    elif "dgx" in name:
        kind = "dgx"
    else:
        kind = "ssh"
    return _row(name, kind, name, labels={"source": "ssh"})


def _aws_targets(text):
    found = []
    profile = None
    region = ""

    def flush():
        nonlocal profile, region
        if profile:
            row = _aws_profile(profile, region)
            if row:
                found.append(row)
        profile = None
        region = ""

    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        header = re.match(r"^\[(?:profile\s+)?([^]]+)\]$", line, re.I)
        if header:
            flush()
            profile = header.group(1).strip()
            region = ""
            continue
        match = re.match(r"(?i)region\s*=\s*(\S+)", line)
        if match and profile:
            region = match.group(1).strip()
    flush()
    return found


def _aws_profile(profile, region):
    lowered = profile.strip().lower()
    if not lowered or _bad(profile) or _bad(lowered):
        return None
    if lowered == "default":
        name, host = "aws", "default"
    elif SLUG.match(lowered):
        name, host = lowered, lowered
    else:
        return None
    labels = {"provider": "aws"}
    if region and _REGION.fullmatch(region.lower()):
        labels["region"] = region.lower()
    return _row(name, "aws", host, labels=labels)


def _gcloud_targets(home):
    directory = Path(home) / ".config" / "gcloud" / "configurations"
    if not directory.is_dir():
        return []
    rows = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or not path.name.startswith("config_"):
            continue
        slug = path.name[len("config_"):].lower()
        if _bad(path.name) or _bad(slug):
            continue
        if slug == "default":
            row = _row("gcloud", "gcp", "default", labels={"provider": "gcloud"})
        elif SLUG.match(slug):
            row = _row(slug, "gcp", slug, labels={"provider": "gcloud"})
        else:
            row = None
        if row:
            rows.append(row)
    return rows


def _azure_targets(text):
    body = text or ""
    if not body.strip() or body.lstrip()[:1] in "{[":
        return []
    rows = []
    for line in body.splitlines():
        name = line.strip()
        if not name:
            continue
        if name[:1] in "{[\"":
            return []
        lowered = name.lower()
        if not SLUG.match(lowered) or _bad(lowered):
            continue
        row = _row(lowered, "azure", lowered, labels={"provider": "azure"})
        if row:
            rows.append(row)
    return rows


def _keyword_targets(text):
    rows = []
    names = set()
    for clause in _clauses(text):
        for row in _clause_rows(clause):
            if row["name"] in names:
                continue
            rows.append(row)
            names.add(row["name"])
    return rows


def _clauses(text):
    parts = re.split(r"[,;]|\band\b", text, flags=re.I)
    return [part.strip() for part in parts if part.strip()]


def _clause_rows(clause):
    pieces = []
    match = re.search(r"\bdgx(?:\s+spark|-spark)?\b", clause, re.I)
    if match:
        labels = {}
        if re.search(r"\bvllm\b", clause, re.I):
            labels["model"] = "vllm"
        elif re.search(r"\bollama\b", clause, re.I):
            labels["model"] = "ollama"
        row = _row("dgx-spark", "dgx", "dgx-spark", labels=labels, caps={"gpu": True})
        if row:
            pieces.append((match.start(), [row]))
    match = re.search(r"\b(?:windows|rtx\s*\d{3,4}|4070)\b", clause, re.I)
    if match:
        caps = {"gpu": True}
        if re.search(r"\b4070\b", clause):
            caps["gpu_memory_gb"] = 12
        row = _row("rtx4070", "windows-gpu", "rtx4070", caps=caps)
        if row:
            pieces.append((match.start(), [row]))
    match = re.search(
        r"\b(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:raspberry\s+)?pis?\b",
        clause, re.I,
    )
    if match:
        rows = _pi_rows(match.group(1))
        if rows:
            pieces.append((match.start(), rows))
    else:
        match = re.search(r"\braspberry\s+pis?\b|\bpis?\b(?!-)", clause, re.I)
        if match:
            rows = _pi_rows("one")
            if rows:
                pieces.append((match.start(), rows))
    for pattern, name in ((r"\bmac\s+studio\b", "mac-studio"), (r"\bmac\s+mini\b", "mac-mini")):
        match = re.search(pattern, clause, re.I)
        if not match:
            continue
        row = _row(name, "local-mac", name, caps={"gpu": False})
        if row:
            pieces.append((match.start(), [row]))
    aws = _aws_clause(clause)
    if aws:
        match = re.search(r"\baws\b", clause, re.I)
        pieces.append((match.start() if match else 0, [aws]))
    named = re.search(r"\bnamed\s+([A-Za-z0-9][A-Za-z0-9_-]{1,62})\b", clause)
    if named:
        slug = named.group(1).lower()
        if SLUG.match(slug) and not _bad(slug):
            candidates = [
                (index, pos, group)
                for index, (pos, group) in enumerate(pieces)
                if group and group[0]["type"] != "aws" and len(group) == 1
            ]
            if candidates:
                index, pos, group = min(
                    candidates, key=lambda item: abs(item[1] - named.start())
                )
                renamed = _rename(group[0], slug)
                if renamed:
                    pieces[index] = (pos, [renamed])
    flat = []
    seen = set()
    for _, group in pieces:
        for row in group:
            if row["name"] in seen:
                continue
            flat.append(row)
            seen.add(row["name"])
    return flat


def _pi_rows(token):
    count = _WORDS.get(token.lower())
    if count is None:
        try:
            count = int(token)
        except ValueError:
            return []
    # A sentence cannot add more than eight of one kind.
    count = max(1, min(count, 8))
    rows = []
    for index in range(1, count + 1):
        name = f"pi-{index}"
        row = _row(name, "pi", name, caps={"gpu": False})
        if row:
            rows.append(row)
    return rows


def _aws_clause(clause):
    if not re.search(r"\baws\b", clause, re.I):
        return None
    profile = re.search(
        r"\b([A-Za-z0-9][A-Za-z0-9_-]{1,62})\s+is\s+aws\b", clause, re.I,
    )
    region = re.search(
        r"\b((?:us|eu|ap|sa|ca|me|af)-[a-z0-9]+-\d+)\b", clause, re.I,
    )
    slug = "aws"
    if profile:
        candidate = profile.group(1).lower()
        if candidate not in _STOP and SLUG.match(candidate) and not _bad(candidate):
            slug = candidate
    labels = {"provider": "aws"}
    if region:
        labels["region"] = region.group(1).lower()
    return _row(slug, "aws", slug, labels=labels)


def _rename(row, slug):
    return _row(slug, row["type"], slug, labels=row.get("labels"), caps=row.get("capabilities"))


def _model_row(raw):
    if not isinstance(raw, dict):
        return None
    caps = raw.get("capabilities") or {}
    labels = raw.get("labels") or {}
    if not isinstance(caps, dict) or not isinstance(labels, dict):
        return None
    kept = {}
    for key in ("gpu", "arch", "memory_gb", "gpu_memory_gb", "unified_memory_gb"):
        if key in caps:
            kept[key] = caps[key]
    clean = {}
    for key, value in labels.items():
        if isinstance(key, str) and isinstance(value, str):
            clean[key] = value
    name = str(raw.get("name") or "").strip().lower()
    kind = str(raw.get("type") or "").strip().lower()
    host = raw.get("host") or name
    if not isinstance(host, str):
        return None
    return _row(name, kind, host.strip().lower(), labels=clean, caps=kept)


def _place(rows, row):
    if not row:
        return
    taken = {item["name"] for item in rows}
    if row["name"] not in taken:
        rows.append(row)
        return
    prefix = {"aws": "aws", "gcp": "gcloud", "azure": "azure"}.get(row["type"], row["type"])
    host = row.get("host") or row["name"]
    renamed = re.sub(r"[^a-z0-9_-]+", "-", f"{prefix}-{host}".lower())
    renamed = re.sub(r"-{2,}", "-", renamed).strip("-")[:63].rstrip("-")
    if not SLUG.match(renamed) or renamed in taken or _bad(renamed):
        return
    copy = _row(renamed, row["type"], host, labels=row.get("labels"), caps=row.get("capabilities"))
    if copy:
        rows.append(copy)


def _verify(row, run):
    """True, or false. A probe that fails or raises does not propagate."""
    try:
        if (row.get("labels") or {}).get("role") == "local":
            return True
        kind = row.get("type")
        host = row.get("host") or ""
        if kind == "aws":
            text = _invoke(run, [
                "aws", "sts", "get-caller-identity", "--profile", host, "--output", "text",
            ])
            return bool(text.strip())
        if kind == "gcp":
            text = _invoke(run, ["gcloud", "config", "configurations", "describe", host])
            return bool(text.strip())
        if kind == "azure":
            text = _invoke(run, ["az", "account", "show", "--name", host, "-o", "tsv"])
            if text.lstrip()[:1] in "{[":
                return False
            return bool(text.strip())
        if not host or _bad(host):
            return False
        text = _invoke(run, [
            "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=2",
            "-o", "StrictHostKeyChecking=accept-new", host, "echo", "ok",
        ])
        return text.strip() == "ok"
    except Exception:
        return False


def _write(path, rows):
    path = Path(path)
    incoming = {row["name"]: row for row in rows}
    if path.is_file():
        try:
            data = yaml.safe_load(path.read_text())
        except yaml.YAMLError as exc:
            raise TargetError(f"{path} is not valid YAML: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
            raise TargetError(f"{path} must contain a targets list")
        for item in data["targets"]:
            if isinstance(item, dict) and str(item.get("name") or "").strip() in incoming:
                continue
            _one_target(item, path)
    else:
        data = {"targets": []}
    targets = data["targets"]
    for name, row in incoming.items():
        for index, item in enumerate(targets):
            if isinstance(item, dict) and str(item.get("name") or "").strip() == name:
                targets[index] = row
                break
        else:
            targets.append(row)
    body = yaml.safe_dump(data, sort_keys=False)
    if _bad(body):
        raise TargetError(f"{path} would store a credential or an address")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEADER + body)


def _dumpable(row, verified):
    item = {
        "name": row["name"],
        "type": row["type"],
        "host": row.get("host") or "",
        "capabilities": row.get("capabilities") or {},
        "labels": row.get("labels") or {},
        "verified": bool(verified),
    }
    if not item["host"]:
        item.pop("host")
    if _bad_tree(item):
        return None
    return item


def _row(name, kind, host, labels=None, caps=None):
    item = {
        "name": name,
        "type": kind,
        "host": host,
        "capabilities": dict(caps or {}),
        "labels": {str(key): str(value) for key, value in (labels or {}).items()},
    }
    if _bad_tree(item):
        return None
    try:
        checked = _one_target(item, "onboard")
    except TargetError:
        return None
    if not checked.get("endpoint"):
        checked.pop("endpoint", None)
    return checked


def _read(path):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def _invoke(run, argv):
    try:
        if run is None:
            return command_output(argv)
        try:
            result = run(argv)
        except TypeError:
            result = run(argv, 5)
    except Exception:
        return ""
    if isinstance(result, tuple):
        code = result[0]
        text = result[1] if len(result) > 1 else ""
        if code not in (0, None):
            return ""
        return text or ""
    return result or ""


def _post_parse(port, text, timeout):
    payload = {
        "model": "local",
        "messages": [
            {
                "role": "system",
                "content": (
                    "Reply with a JSON array of compute targets. "
                    "Each item has name, type, host, capabilities, and labels. "
                    "Do not include credentials or IP addresses."
                ),
            },
            {"role": "user", "content": text},
        ],
    }
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.URLError:
        return None
    parsed = json.loads(body)
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    if isinstance(parsed, dict) and isinstance(parsed.get("targets"), list):
        return [item for item in parsed["targets"] if isinstance(item, dict)]
    content = parsed["choices"][0]["message"]["content"]
    return _json_targets(content)


def _json_targets(content):
    text = re.sub(r"^```(?:json)?\s*", "", content.strip())
    text = re.sub(r"\s*```$", "", text)
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("targets")
    if not isinstance(data, list):
        return None
    return [item for item in data if isinstance(item, dict)]


def _next(describe, explicit, wrote):
    if wrote:
        return "Next: goldenpath init my-agent"
    cmd = ["goldenpath", "targets", "onboard", "--yes"]
    if explicit:
        cmd.extend(["--file", str(explicit)])
    if describe and describe.strip():
        cmd.extend(["--describe", describe.strip()])
    return "Next: " + shlex.join(cmd)


def _bad(value):
    text = str(value)
    if _LEAK.search(text):
        return True
    return bool(re.fullmatch(r"\d{12,}", text))


def _bad_tree(value):
    if isinstance(value, str):
        return _bad(value)
    if isinstance(value, dict):
        return any(_bad_tree(key) or _bad_tree(item) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return any(_bad_tree(item) for item in value)
    return False
