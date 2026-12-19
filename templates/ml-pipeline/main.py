"""Training entry point. Logs params/metrics to MLflow with project tags."""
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
    with start_run(run_name="baseline"):
        mlflow.log_metric("accuracy", 1.0)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
