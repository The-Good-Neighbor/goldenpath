"""Probe this machine and merge it into targets.yaml. No other host is contacted."""
import os
import platform
import re
import socket
import subprocess
from pathlib import Path
import yaml
from .schema import SLUG
from .targets import TargetError, _one_target

def _run(argv, timeout=5):
    try:
        out = subprocess.run(
            argv, check=False, capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if out.returncode != 0:
        return ""
    return out.stdout


def _meminfo_bytes(text):
    for line in (text or "").splitlines():
        if not line.startswith("MemTotal:"):
            continue
        parts = line.split()
        if len(parts) < 2:
            return None
        try:
            return int(float(parts[1]) * 1024)
        except ValueError:
            return None
    return None


def _windows_memory_bytes():
    if os.name != "nt":
        return None
    import ctypes
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return int(status.ullTotalPhys) or None


def collect_probe(run=_run, meminfo_text=None):
    """Raw facts about this machine. `run` executes a local command and returns stdout."""
    system = platform.system()
    probe = {
        "hostname": socket.gethostname(),
        "system": system,
        "machine": platform.machine(),
        "nvidia_smi": run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"]
        ),
        "system_profiler": "",
        "memory_bytes": None,
    }
    if system == "Darwin":
        probe["memory_bytes"] = _parse_int(run(["sysctl", "-n", "hw.memsize"]))
        probe["system_profiler"] = run(["system_profiler", "SPHardwareDataType"], timeout=15)
    elif system == "Linux":
        if meminfo_text is None:
            meminfo = Path("/proc/meminfo")
            meminfo_text = meminfo.read_text() if meminfo.is_file() else ""
        probe["memory_bytes"] = _meminfo_bytes(meminfo_text)
    elif system == "Windows":
        probe["memory_bytes"] = _windows_memory_bytes()
    return probe


def destination_path(explicit=None, cwd=None, home=None):
    """Where discover writes. An existing ./targets.yaml wins over the home file."""
    if explicit:
        return Path(explicit)
    env = os.environ.get("GOLDENPATH_TARGETS")
    if env:
        return Path(env)
    cwd = Path.cwd() if cwd is None else Path(cwd)
    local = cwd / "targets.yaml"
    if local.is_file():
        return local
    home = Path.home() if home is None else Path(home)
    return home / ".config" / "goldenpath" / "targets.yaml"


def local_target(probe):
    """One registry entry for this machine. Apple silicon is not marked CUDA."""
    if not isinstance(probe, dict):
        raise TargetError("probe result must be a mapping")
    system = str(probe.get("system") or "")
    arch = _arch(probe.get("machine") or "")
    nvidia_gb = _nvidia_gb(probe.get("nvidia_smi") or "")
    total_gb = _gb(probe.get("memory_bytes"))
    if total_gb is None:
        total_gb = _profiler_gb(probe.get("system_profiler") or "")
    apple = system == "Darwin" and arch in ("arm64", "aarch64")
    gpu = nvidia_gb is not None
    if system == "Darwin":
        kind = "local-mac"
    elif system == "Windows" and gpu:
        kind = "windows-gpu"
    elif system == "Windows":
        kind = "local-windows"
    else:
        kind = "local-linux"
    caps = {"gpu": gpu}
    if arch:
        caps["arch"] = arch
    if gpu:
        caps["gpu_memory_gb"] = nvidia_gb
    if total_gb and apple:
        caps["unified_memory_gb"] = total_gb
    elif total_gb:
        caps["memory_gb"] = total_gb
    name = _hostname_slug(probe.get("hostname") or "")
    labels = {"role": "local"}
    chip = _chip(probe.get("system_profiler") or "")
    if chip:
        labels["chip"] = chip
    return {"name": name, "type": kind, "host": name, "capabilities": caps, "labels": labels}


def discover_to(explicit=None, probe=None):
    """Merge this machine into the registry. Returns (path, target)."""
    path = destination_path(explicit)
    target = local_target(collect_probe() if probe is None else probe)
    normalized = _one_target(target, path)
    _merge(path, target)
    return path, normalized


def _merge(path, target):
    path = Path(path)
    if path.is_file():
        original = path.read_text()
        try:
            data = yaml.safe_load(original)
        except yaml.YAMLError as exc:
            raise TargetError(f"{path} is not valid YAML: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("targets"), list):
            raise TargetError(f"{path} must contain a targets list")
        for item in data["targets"]:
            if isinstance(item, dict) and str(item.get("name") or "").strip() == target["name"]:
                continue
            _one_target(item, path)
    else:
        data = {"targets": []}
    targets = data["targets"]
    for index, item in enumerate(targets):
        if isinstance(item, dict) and str(item.get("name") or "").strip() == target["name"]:
            targets[index] = target
            break
    else:
        targets.append(target)
    if not targets:
        raise TargetError(f"{path} has no targets")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(data, sort_keys=False)
    path.write_text(
        "# Refreshed by `goldenpath targets discover`. Other targets are kept.\n" + body
    )


def _parse_int(text):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def _gb(num_bytes):
    if type(num_bytes) not in (int, float) or num_bytes <= 0:
        return None
    gb = int(round(num_bytes / (1024 ** 3)))
    return gb or None


def _nvidia_gb(text):
    sizes = []
    for line in (text or "").splitlines():
        token = line.strip().split(",")[0].strip().replace("MiB", "").strip()
        if not token:
            continue
        try:
            sizes.append(float(token))
        except ValueError:
            continue
    if not sizes:
        return None
    gb = int(round(max(sizes) / 1024))
    return gb or None


def _profiler_gb(text):
    match = re.search(r"^\s*Memory:\s*([0-9]+(?:\.[0-9]+)?)\s*GB\s*$", text, re.M)
    if not match:
        return None
    gb = int(round(float(match.group(1))))
    return gb or None


def _chip(text):
    match = re.search(r"^\s*Chip:\s*(.+?)\s*$", text or "", re.M)
    if not match:
        return ""
    return match.group(1).strip()


def _arch(machine):
    value = str(machine).strip().lower()
    if value in ("amd64", "x64"):
        return "x86_64"
    if re.fullmatch(r"[a-z0-9_]+", value):
        return value
    return ""


def _hostname_slug(hostname):
    text = str(hostname).strip().lower().rstrip(".")
    if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", text):
        return "this-machine"
    if text.endswith(".local"):
        text = text[: -len(".local")]
    text = re.sub(r"[^a-z0-9_-]+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    if len(text) > 63:
        text = text[:63].rstrip("-")
    if SLUG.match(text):
        return text
    return "this-machine"
