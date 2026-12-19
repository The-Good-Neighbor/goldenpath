"""Training entry point. Logs params/metrics to MLflow with project tags."""
import mlflow
from .tracking import start_run

def main():
    with start_run(run_name="baseline"):
        mlflow.log_metric("accuracy", 1.0)

if __name__ == "__main__":
    main()
