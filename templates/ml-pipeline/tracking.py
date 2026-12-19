"""MLflow setup: experiment + tags come from config/project.yaml, never ad hoc."""
import os
from pathlib import Path
import yaml

def load_metadata():
    for p in [Path("config/project.yaml"), *Path(__file__).resolve().parents]:
        f = p if p.name == "project.yaml" else p / "config/project.yaml"
        if f.exists():
            return yaml.safe_load(f.read_text())
    raise FileNotFoundError("config/project.yaml not found")

def start_run(run_name=None):
    import mlflow
    meta = load_metadata()
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns"))
    mlflow.set_experiment(meta["project"])
    tags = {f"goldenpath:{k.replace('_','-')}": str(meta[k]) for k in
            ("name","project","owner","cost_center","environment","template")}
    tags["goldenpath:managed-by"] = "goldenpath"
    return mlflow.start_run(run_name=run_name, tags=tags)
