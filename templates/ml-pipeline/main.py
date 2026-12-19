"""Training entry point. Logs params/metrics to MLflow with project tags."""
from .tracking import start_run

def main():
    with start_run(run_name="baseline"):
        pass  # TODO: load data, train, log metrics/model

if __name__ == "__main__":
    main()
