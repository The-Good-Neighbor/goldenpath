"""Pipeline entry point. Run metadata is tagged via MLflow (see tracking.py)."""
import mlflow
from .tracking import start_run

def main():
    with start_run(run_name="pipeline-run"):
        mlflow.log_metric("rows_in", 3)
        mlflow.log_metric("rows_out", 3)

if __name__ == "__main__":
    main()
