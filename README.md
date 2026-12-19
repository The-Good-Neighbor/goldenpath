# goldenpath

> **Placeholder name.** v0.1 — built 2026-12-19 as a reaction-ready first cut.

Launch ML, agent, and data-pipeline projects on a golden path: one command
scaffolds a production-shaped project with **required** ownership/cost
metadata (owner, project, cost center, environment), and that metadata is
propagated as tags into cloud resources, MLflow runs, Docker labels,
Kubernetes labels, and CI — so cost dashboards and ownership questions just
work from day one.

## Why
Kedro/Cookiecutter give structure, ZenML/MLflow track runs, Backstage is a
platform you have to staff, and CloudZero/Kubecost allocate cost *after* the
fact — badly, if tags are messy. goldenpath is the lightweight launcher
upstream of all of them that makes clean tags unavoidable.

## Quickstart
```bash
pip install -e .            # from this repo; needs Python 3.11+, PyYAML
goldenpath init churn-model --owner adam --cost-center CC-1042 \
    --environment dev --template ml-pipeline
goldenpath validate churn-model
goldenpath tags churn-model --format all   # aws | mlflow | docker | k8s
goldenpath doctor churn-model              # Dockerfile, CI env, README vs project.yaml
goldenpath doctor churn-model --fix        # rewrite those files; never edits project.yaml
```
Omit flags and it prompts. Blank/invalid metadata is rejected — that's the point.

Generated project: `README.md`, `pyproject.toml`, `src/<pkg>/` (entry point +
MLflow `tracking.py` that tags every run from `config/project.yaml` and logs
the git commit, template name, and template version),
`config/project.yaml` (metadata source of truth), `Dockerfile` (labels from
metadata), `.github/workflows/ci.yml`, `.gitignore`, smoke test.

Templates: `ml-pipeline` · `agent` · `data-pipeline`, loaded from `templates/`
in this repo. A directory dropped in `templates/` or
`~/.config/goldenpath/templates/` (with a `template.yaml` manifest) is usable
without changing the CLI.

## Open core
Free and Apache-2.0: CLI, templates, schema, validators, tag propagation.
Planned paid hosted control plane: org registry, policy enforcement, SSO,
audit, template drift detection, cost-dashboard integrations. See `SPEC.md`.

## Develop
```bash
python3 -m unittest discover -s tests -v
```
Building this with an AI coding assistant? See `GROK_PROMPTS.md` for a
sequenced set of copy-paste build tickets.

## License
Apache-2.0. See `LICENSE`.
