"""Agent entry point. Traces/runs are tagged via MLflow (see tracking.py)."""
import mlflow
from .tracking import start_run

def main():
    with start_run(run_name="agent-session"):
        mlflow.log_param("example_input", "hello")
        mlflow.log_param("example_output", "hello world")

if __name__ == "__main__":
    main()
