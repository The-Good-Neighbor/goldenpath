"""Agent entry point. Traces/runs are tagged via MLflow (see tracking.py)."""
from .tracking import start_run

def main():
    with start_run(run_name="agent-session"):
        pass  # TODO: wire model + tools; log inputs/outputs/evals

if __name__ == "__main__":
    main()
