"""Agent entry point. Traces are tagged via MLflow when it is installed."""

def main():
    try:
        import mlflow
    except ModuleNotFoundError as exc:
        if exc.name != "mlflow":
            raise
        print("hello world")
        return 0
    from .tracking import start_run
    with start_run(run_name="agent-session"):
        mlflow.log_param("example_input", "hello")
        mlflow.log_param("example_output", "hello world")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
