"""Pipeline entry point. Run metadata is tagged via MLflow (see tracking.py)."""
from .tracking import start_run

def main():
    with start_run(run_name="pipeline-run"):
        pass  # TODO: extract -> transform -> load; log row counts/checks

if __name__ == "__main__":
    main()
