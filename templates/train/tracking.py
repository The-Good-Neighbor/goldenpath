"""MLflow setup: experiment + tags come from config/project.yaml, never ad hoc."""
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
import yaml

TEMPLATE_VERSION = "{{template_version}}"

def load_metadata():
    for p in [Path("config/project.yaml"), *Path(__file__).resolve().parents]:
        f = p if p.name == "project.yaml" else p / "config/project.yaml"
        if f.exists():
            return yaml.safe_load(f.read_text())
    raise FileNotFoundError("config/project.yaml not found")

def _git_commit():
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return commit or "unknown"

@contextmanager
def start_run(run_name=None):
    import mlflow
    meta = load_metadata()
    # MLflow 3 refuses file:./mlruns unless this opt-in is set.
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns"))
    mlflow.set_experiment(meta["project"])
    tags = {f"goldenpath:{k.replace('_','-')}": str(meta[k]) for k in
            ("name","project","owner","cost_center","environment","template")}
    tags["goldenpath:managed-by"] = "goldenpath"
    with mlflow.start_run(run_name=run_name, tags=tags) as active:
        mlflow.log_param("git_commit", _git_commit())
        mlflow.log_param("template", str(meta["template"]))
        mlflow.log_param("template_version", TEMPLATE_VERSION)
        yield active

def log_fit(intercept, slope, residual):
    """Log the line the entry already wrote. The caller installs MLflow."""
    import mlflow
    with start_run(run_name="train"):
        mlflow.log_metric("intercept", intercept)
        mlflow.log_metric("slope", slope)
        mlflow.log_metric("residual", residual)
