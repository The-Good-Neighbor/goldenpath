"""Pipeline entry point. Run metadata is tagged via MLflow (see tracking.py)."""
import shlex
import sys

def main():
    try:
        import mlflow
    except ModuleNotFoundError as exc:
        if exc.name != "mlflow":
            raise
        exe = shlex.quote(sys.executable)
        print(
            "Next: MLflow has to be importable on this interpreter before run. "
            f"{exe} -m pip install mlflow && goldenpath run"
        )
        return 1
    from .tracking import start_run
    with start_run(run_name="pipeline-run"):
        mlflow.log_metric("rows_in", 3)
        mlflow.log_metric("rows_out", 3)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
