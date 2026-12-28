"""Print the shipped dataset id and the local device class. Does not fit a model."""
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

def report(root):
    """Return (stdout, stderr). stderr is set when the dataset file is unusable."""
    path = root / "fixtures" / "sample-v1.yaml"
    if not path.is_file():
        return None, "error: dataset file is missing\n"
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as exc:
        return None, f"error: could not read dataset file: {exc}\n"
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"].strip():
        return None, "error: dataset file needs an id\n"
    text = f"dataset_id: {data['id'].strip()}\ndevice_class: {_device(root)}\n"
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
