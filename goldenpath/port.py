"""Plan a move onto another machine. The move is the feature."""

DEVICE_CLASSES = ("cpu", "cuda", "model_endpoint")


def plan_port(job, target):
    """Return a plan. starts is false only when this target cannot run the job."""
    if not isinstance(job, dict) or not isinstance(target, dict):
        return _stop("job and target must be mappings")
    device = job.get("device_class")
    if device not in DEVICE_CLASSES:
        return _stop("device_class must be cpu, cuda, or model_endpoint")
    name = target.get("name") or target.get("host") or "target"
    caps = target.get("capabilities") or {}
    if not isinstance(caps, dict):
        return _stop(f"{name} capabilities must be a mapping")
    sync = _syncs(job.get("data") or [], target)
    if isinstance(sync, dict):
        return sync
    gpu = bool(caps.get("gpu"))
    if device == "cpu":
        return _go(device, False, sync, name, _cpu_message(name, job, sync, gpu))
    if device == "cuda":
        if not gpu:
            return _stop(
                f"{name} has no CUDA device. Pick a target with a GPU, "
                "or set device_class to cpu."
            )
        return _go(device, True, sync, name, _work_message(name, job, sync, "cuda"))
    weights = job.get("weights_gb")
    budget, budget_name = _memory_budget(caps)
    if type(weights) not in (int, float):
        return _stop("model_endpoint requires weights_gb")
    if not gpu or budget is None:
        return _stop(
            f"{name} does not report gpu_memory_gb or unified_memory_gb. "
            f"This job needs {weights:g} GB. "
            "Pick a target that publishes that number and fits."
        )
    if weights > budget:
        return _stop(
            f"weights are {weights:g} GB and {name} has {budget:g} GB of {budget_name}. "
            "Point this job at a target that fits, or use a smaller checkpoint."
        )
    return _go(
        device, True, sync, name,
        _work_message(name, job, sync, "model") + f" It loads {weights:g} GB on the GPU.",
    )


def _syncs(data, target):
    if not isinstance(data, list):
        return _stop("data must be a list of bindings")
    here = {target.get("name"), target.get("host")} - {None}
    sync = []
    for item in data:
        if not isinstance(item, dict):
            return _stop("each data binding must be a mapping")
        for key in ("name", "host", "path"):
            value = item.get(key)
            if not isinstance(value, str) or not value.strip():
                return _stop(f"data binding {key} is required")
        if item["host"].strip() not in here:
            sync.append({
                "name": item["name"].strip(),
                "from_host": item["host"].strip(),
                "path": item["path"].strip(),
                "to": target.get("name") or target.get("host"),
            })
    return sync


def _memory_budget(caps):
    if type(caps.get("gpu_memory_gb")) in (int, float):
        return caps["gpu_memory_gb"], "GPU memory"
    if type(caps.get("unified_memory_gb")) in (int, float):
        return caps["unified_memory_gb"], "unified memory"
    return None, None


def _bound(job):
    data = job.get("data") or []
    return isinstance(data, list) and len(data) > 0


def _listed(sync):
    return ", ".join(item["name"] for item in sync)


def _cpu_message(name, job, sync, gpu):
    if sync:
        text = f"{name} will receive {_listed(sync)} and run this cpu job."
    elif _bound(job):
        text = f"{name} already has the data. This cpu job runs there."
    else:
        text = f"This cpu job runs on {name}."
    if gpu:
        text += " The GPU on that machine stays idle."
    return text


def _work_message(name, job, sync, kind):
    if sync:
        return f"{name} will receive {_listed(sync)} and run this {kind} job."
    if _bound(job):
        return f"{name} already has the data. This {kind} job runs there."
    return f"This {kind} job runs on {name}."


def _go(device, gpu_used, sync, name, message):
    return {
        "starts": True,
        "action": "sync_and_run" if sync else "run",
        "device_class": device,
        "gpu_used": gpu_used,
        "target": name,
        "sync": sync,
        "message": message,
    }


def _stop(message):
    return {
        "starts": False,
        "action": "not_started",
        "device_class": None,
        "gpu_used": False,
        "target": None,
        "sync": [],
        "message": message,
    }
