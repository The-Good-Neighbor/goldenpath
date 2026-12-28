"""Fit the shipped rows and print the residual. Does not call a remote model."""
import sys
from pathlib import Path

import yaml

def _root():
    return Path(__file__).resolve().parents[2]

def _device(root):
    """The optional project.yaml value, or cpu. This does not look at hardware."""
    try:
        meta = yaml.safe_load((root / "config" / "project.yaml").read_text())
    except (OSError, yaml.YAMLError):
        return "cpu"
    if isinstance(meta, dict):
        value = meta.get("device_class")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return "cpu"

def _number(value):
    nearest = round(value)
    if abs(value - nearest) < 1e-9:
        return str(int(nearest))
    return f"{value:.6g}"

def _pairs(rows):
    if not isinstance(rows, list) or len(rows) < 2:
        return None
    pairs = []
    for row in rows:
        if (
            isinstance(row, bool)
            or not isinstance(row, list)
            or len(row) != 2
            or isinstance(row[0], bool)
            or isinstance(row[1], bool)
            or not isinstance(row[0], (int, float))
            or not isinstance(row[1], (int, float))
        ):
            return None
        pairs.append((float(row[0]), float(row[1])))
    return pairs

def _fit(pairs):
    count = len(pairs)
    sum_x = sum(x for x, _ in pairs)
    sum_y = sum(y for _, y in pairs)
    sum_xx = sum(x * x for x, _ in pairs)
    sum_xy = sum(x * y for x, y in pairs)
    denom = count * sum_xx - sum_x * sum_x
    if denom == 0:
        return None
    slope = (count * sum_xy - sum_x * sum_y) / denom
    intercept = (sum_y - slope * sum_x) / count
    residual = sum((y - (intercept + slope * x)) ** 2 for x, y in pairs)
    return intercept, slope, residual

def report(root):
    """Return (stdout, stderr). stderr is set when the rows cannot be fit."""
    path = root / "fixtures" / "sample-v1.yaml"
    if not path.is_file():
        return None, "error: dataset file is missing\n"
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        return None, f"error: could not read dataset file: {exc}\n"
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"].strip():
        return None, "error: dataset file needs an id\n"
    pairs = _pairs(data.get("rows"))
    if pairs is None:
        return None, "error: dataset file needs at least two numeric rows\n"
    fit = _fit(pairs)
    if fit is None:
        return None, "error: rows do not determine a line\n"
    intercept, slope, residual = fit
    artifact = root / "artifacts" / "fit.txt"
    body = f"intercept: {_number(intercept)}\nslope: {_number(slope)}\n"
    try:
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(body)
    except OSError as exc:
        return None, f"error: could not write the fit: {exc}\n"
    text = (
        f"dataset_id: {data['id'].strip()}\n"
        f"device_class: {_device(root)}\n"
        "metric: residual\n"
        f"value: {_number(residual)}\n"
    )
    return text, None

def main():
    text, err = report(_root())
    if err:
        sys.stderr.write(err)
        return 2
    sys.stdout.write(text)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
