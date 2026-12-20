# goldenpath

[![CI](https://github.com/The-Good-Neighbor/goldenpath/actions/workflows/ci.yml/badge.svg)](https://github.com/The-Good-Neighbor/goldenpath/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)

v0.1. Launch ML, agent, and data-pipeline projects on a golden path: one command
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
# from a checkout. Not on PyPI yet.
python3 -m pip install -e .
# or, without a checkout:
# python3 -m pip install "git+https://github.com/The-Good-Neighbor/goldenpath.git@main"

goldenpath init my-agent
cd my-agent
goldenpath run
```

That is the whole first run. Owner comes from `git config --global` (your
account name if git has none), the cost center is `personal`, the environment is `dev`,
and the template is `agent`. Init prints one next step and does not prompt.
The agent prints `hello world` when MLflow is not installed, and logs the
example run when it is. Recording this machine is optional and not required
for that first run: `goldenpath targets discover`. `goldenpath targets onboard`
prints the same kind of inventory, plus SSH aliases and cloud profile names,
and writes it only when you pass `--yes`. A local page for the same
commands is also optional: `goldenpath ui` serves only this computer at
`http://127.0.0.1:8765`. It is not required, and it does not deploy to the cloud.
Connecting AWS is also optional and not required for that first run.
`goldenpath connect aws` checks the AWS CLI profile or environment you already
have and saves only that reference. It does not copy the key into the project.
`goldenpath deploy --target aws` then prints a plan, a service URL, and a
monthly estimate. Nothing is created until you add `--apply`.
A composition file is also optional and not required for that first run.
`goldenpath compose examples/goldenpath.yaml` checks pinned modules,
required inputs, and environment profiles. It writes nothing.
`goldenpath compose --write` adds a thin Terraform root that references
those pins and, when the CI module is included, a workflow. It does not
copy module bodies and it does not apply. `goldenpath upgrade --check`
reports a newer module version and changes nothing. None of this is
required for the first run.

Set the metadata yourself when you want to:

```bash
goldenpath init churn-model --owner adam --cost-center CC-1042 \
    --environment dev --template ml-pipeline
goldenpath validate churn-model
goldenpath tags churn-model --format all   # aws | mlflow | docker | k8s
goldenpath doctor churn-model              # Dockerfile, CI env, README vs project.yaml
goldenpath doctor churn-model --fix        # rewrite those files; never edits project.yaml
goldenpath check churn-model               # validate + doctor; non-zero if either fails
goldenpath deploy churn-model               # local Docker dry-run; add --apply to run it
goldenpath connect aws                     # optional; saves a profile or env reference
goldenpath deploy churn-model --target aws # optional dry-run; add --apply to create
goldenpath compose examples/goldenpath.yaml # optional; checks pins, writes nothing
goldenpath compose examples/goldenpath.yaml --write # optional thin root; does not apply
goldenpath upgrade --check examples/goldenpath.yaml # optional; reports bumps, changes nothing
goldenpath targets                         # example fleet, or your targets.yaml
goldenpath targets onboard                 # print a table; add --yes to write it
goldenpath doctor churn-model --target rtx4070
```
An explicit blank or invalid value is rejected and nothing is written.
`data-pipeline` imports MLflow on the same interpreter that runs
`goldenpath`. Init says so. Install it there before `goldenpath run`.
It does not create a virtualenv and does not install `pyproject.toml`.
If that import is missing, the entrypoint prints the same next step instead
of a traceback. `ml-pipeline` does not need MLflow to run. Set `entry` in
`config/project.yaml` to the command that already prints. The generated
entrypoint runs that command and writes its stdout back. It does not log a
dummy metric. With no `entry`, it prints `entry: not set` and exits 0.
Optional `entry_cwd` is that command's working directory. A relative path
is relative to the project. An absolute path is used as given. With no
`entry_cwd`, the command runs in the project directory. Optional
`entry_file` must be `config/entry.local`. That gitignored file is the
command. `config/project.yaml` only points at it. `check` does not require
the file. `run` exits 2 when it is missing or empty.
The goldenpath package does not depend on MLflow. The `agent` template
still runs without it.

Optional `stdout_record: true` in `config/project.yaml`, or
`goldenpath run --record`, saves the lines the entrypoint already prints to
`records/stdout.txt` and prints a diff against the previous file. The same
bytes print `record: unchanged` and are not rewritten. A zero exit that
wrote nothing prints `record: empty records/stdout.txt` and exits 1.
`check` does not look at `records/stdout.txt`, so an empty record can still
leave check at 0. The `record:` status lines go to stderr. It does not
import or install MLflow. Without the field and without `--record`, run is
unchanged, including the agent first run. When `entry`, `entry_file`, or
`stdout_record` is set, `check` reads `main.py` and exits 1 if it still logs
`accuracy=1.0` or captures a command without writing the output back. It
does not rewrite that file. `doctor` does not edit `main.py`. Generated
projects ignore `records/` and `config/entry.local`. Remove a line from
`.gitignore` only when that file is safe to publish.

Generated project: `README.md`, `pyproject.toml`, `src/<pkg>/` (entry point +
MLflow `tracking.py` that tags every run from `config/project.yaml` and logs
the git commit, template name, and template version),
`config/project.yaml` (metadata source of truth), `Dockerfile` (labels from
metadata), `.github/workflows/ci.yml`, `.gitignore`, smoke test.

## Check metadata in CI

`goldenpath check` runs `validate` and then `doctor`. It exits non-zero if
either one fails. It does not rewrite files.

GitHub Actions, from a generated project:

```yaml
- uses: actions/checkout@v4
- uses: The-Good-Neighbor/goldenpath@main
  with:
    path: .
```

An optional org policy (`--policy`, `GOLDENPATH_POLICY`, or `./goldenpath-policy.yaml`)
can require extra fields and restrict cost centers, projects, environments, and
templates. See `examples/org-policy.yaml`. With no policy file, validation is unchanged.

Pin `@main` to a commit SHA once you depend on it. Generated projects already
include this step in `.github/workflows/ci.yml`.

## Compute targets

`goldenpath targets` lists a fleet. With no file of your own it prints
`examples/targets.yaml` (Mac Studio, DGX Spark, an RTX 4070 box, a Mac mini,
and two Pis). Copy that file to `./targets.yaml` or
`~/.config/goldenpath/targets.yaml` to replace it. `GOLDENPATH_TARGETS`
points at another file.

`goldenpath targets discover` probes this machine only: OS, architecture,
RAM, and `nvidia-smi` or `system_profiler` when the command exists. It merges
that one entry into `./targets.yaml` if that file is already there, otherwise
into `~/.config/goldenpath/targets.yaml`. Re-running refreshes this machine
and leaves every other name alone. It does not SSH, and it does not copy the
sample fleet. Apple silicon is recorded as unified memory with `gpu: false`,
because that GPU is not CUDA. A discrete NVIDIA card sets `gpu: true` and
`gpu_memory_gb`.

`goldenpath targets onboard` detects this machine, whether `docker info`
responds, model ports on `127.0.0.1`, SSH host aliases, and cloud profile
names. `--describe "DGX Spark running vLLM, a Windows box with a 4070 named
win-box, two Pis, prod is AWS us-east-1."` adds machines that detection
missed. The keyword parser is the source of truth. A model already
listening on this machine may only add names. Nothing is written until
`--yes`. A failed probe is saved as unverified and does not block `init`.
The file stores names, not keys, account ids, or addresses.

`compute_target` and `needs` in `config/project.yaml` are optional. A project
that needs `cuda` fits `rtx4070` and does not fit `pi-1`. A CPU job with a
data binding aimed at the 4070 is a port: the plan syncs the binding and
records that the GPU stays idle. A model endpoint whose `weights_gb` is
larger than the target GPU does not start, and the message names both sizes.
`goldenpath doctor <project> --target <name>` prints that plan. It does not
connect to the machine or copy the data. SSH to a homelab machine is not in
this version. `goldenpath run --target <name>`, or a `compute_target` in the
project file, prints that same plan and then runs on this machine. `--target`
wins when both are set. A fit problem is printed and does not stop the local
run. An unknown name exits 2 and does not run. The run does not copy the
binding and does not refuse a machine that lacks the file. A project with
`device_class: cpu` prints `gpu_used: false` and `This cpu job runs on this
machine.` before the entrypoint, including when no target is named. That
line is not part of `records/stdout.txt`. A CPU job is not described as a
GPU run. A named GPU target still prints that its GPU stays idle. AWS is separate:
`goldenpath connect aws`, then `goldenpath deploy --target aws`.

When `compute_target` is set, `goldenpath tags` adds `goldenpath:compute-target`
to the AWS, MLflow, Docker, and Kubernetes output.

pre-commit, in a repo whose root is the generated project:

```yaml
repos:
  - repo: https://github.com/The-Good-Neighbor/goldenpath
    rev: main
    hooks:
      - id: goldenpath
```

Templates: `ml-pipeline` · `agent` · `data-pipeline`, loaded from `templates/`
in this repo. A directory dropped in `templates/` or
`~/.config/goldenpath/templates/` (with a `template.yaml` manifest) is usable
without changing the CLI.

## Open core
Free and Apache-2.0: CLI, templates, schema, validators, tag propagation.
Planned paid hosted control plane: org registry, policy enforcement, SSO,
audit, template drift detection, cost-dashboard integrations. See `SPEC.md`.

## Agent skill

Agents that scaffold, validate, or debug a project should read
[`.agents/skills/goldenpath/SKILL.md`](.agents/skills/goldenpath/SKILL.md)
before editing metadata, tags, or a composition file. That file is the
context starter: install, commands, exit codes, and what to do with a
doctor, policy, deploy, compose, or MLflow failure.

Grok, Cursor, Codex, and other agents that scan `.agents/skills/` load it
from a checkout of this repo. Claude Code does not scan that directory, so
`.claude/skills/goldenpath` is a link to the same folder. Grok also sees
`.grok/skills/goldenpath`, the same link. Invoke it with `/goldenpath`.

## Develop
```bash
python3 -m unittest discover -s tests -v
```
See `CONTRIBUTING.md` for setup, how to add a template, and the clean-room
rule (no employer code, no secrets). Building this with an AI coding
assistant? See `GROK_PROMPTS.md` for a sequenced set of copy-paste build tickets.

## License
Apache-2.0. See `LICENSE`.
