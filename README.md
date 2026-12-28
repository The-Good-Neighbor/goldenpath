# goldenpath

[![CI](https://github.com/The-Good-Neighbor/goldenpath/actions/workflows/ci.yml/badge.svg)](https://github.com/The-Good-Neighbor/goldenpath/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)

v0.1. A command-line launcher for ML, agent, and data-pipeline projects.
One command scaffolds a project with required ownership metadata (owner,
project, cost center, environment). That record is the source for tags,
a Prometheus label print, a Backstage file, Docker labels, and a thin
Terraform root. It is not a hosted platform, and it does not apply Terraform.

## What it is

Three jobs, and they do not call each other:

1. **The project.** `init`, `check`, `run`, and `status`. Metadata lives in
   `config/project.yaml`. A run stays on this machine.
2. **Containers.** `deploy` builds one image, or starts the Docker Compose
   file named by `deploy_file`. `resources.store: postgres` writes
   `deploy/store.yaml` on `--apply` and starts the app plus one Postgres
   container on this machine. `deploy --target aws` is one App Runner
   service when that store is not set. Nothing is created unless `--apply` is passed.
3. **Terraform pins.** `compose` checks `goldenpath.yaml`. `compose --write`
   writes `infra/main.tf` that references pinned modules and prints
   `applied: no`. `upgrade --check` reports a newer pin and edits nothing.
   No command runs `terraform apply`, and the module `source` is a pin
   (`goldenpath://modules/<name>`), not a registry Terraform can fetch.

`cost` prints Prometheus labels and a Grafana panel. It does not query
Prometheus. `catalog` prints a Backstage Component. It does not call
Backstage. `report` prints the path you named, then the owner, project, cost
center, and policy result. It writes nothing and does not phone home.
`init` records `template_stamp`, a hash of the template files it copied.
It also writes `resources.store: none` and `resources.trigger: manual`.
A project that omits `resources` is still valid. `store: directory` makes
a local `deploy` print one named volume and the file `/data`.
`store: sqlite` uses that same volume and the file `/data/store.sqlite`.
`--apply` creates the volume, mounts it on the one container, and for
sqlite writes an empty `data/store.sqlite`. Neither starts a database
server. `store: postgres` prints `compose file: deploy/store.yaml`, the
app container, one postgres container, and
`docker compose -f deploy/store.yaml up -d`. `--apply` writes that file
and starts those two services. The image is `postgres:16`, auth is trust,
and the postgres container publishes no host port and stores no password.
It does not run `psql` or a migration. It cannot be combined with `deploy_file`.
`deploy --target aws` with this store still starts that local file.
`trigger: manual`, and an omitted trigger, removes the container when the
process exits. The template name does not decide that. `trigger: always_on`
prints one `resource: port` line, `8080` unless `port` is set. `--apply`
starts that one container detached, with `--publish`, `--restart unless-stopped`,
and one health check. `status` prints whether that container is running.
`stop` runs `docker stop` on that container only. `always_on` cannot be
combined with `deploy_file`. A schedule unit is not in this version.
`run` does not read the block.
That hash is not a hash of files edited later, and it is not uploaded.
A paid control plane is a design note in `SPEC.md`, not a command.
The same facts, one page each, are in [docs/index.md](docs/index.md).
`examples/packs/example-org/` is a policy an org can copy. It is not a
template directory.

## Why
Kedro/Cookiecutter give structure, ZenML/MLflow track runs, Backstage is a
platform you have to staff, and CloudZero/Kubecost allocate cost *after* the
fact — badly, if tags are messy. goldenpath is the lightweight launcher
upstream of all of them that makes clean tags unavoidable.

## Ways to use it

The main path is scaffold, check, run, and status. Machine fit, deploy,
the loopback page, and compose are previews in this version. A fit plan
is advisory and the run stays on this machine. There is no hosted control
plane.

**Stamp a project and keep the tags honest.** `init` writes owner, project,
cost center, and environment into `config/project.yaml`. `tags` prints that
record as AWS tags, MLflow tags, Docker labels, and Kubernetes labels.
`cost` prints the same record as Prometheus labels and a Grafana panel.
It writes nothing and does not query Prometheus. `catalog` prints a
Backstage Component from the same record. It writes `catalog-info.yaml`
only with `--write` and does not call Backstage. `report` prints that
record for each path you pass. The first line is that path, so two
projects with the same name stay distinct. It names the policy rule when
one fails, and it prints `template_stamp` when `init` wrote one. It does
not look for other projects, and it writes nothing.
`doctor` compares the Dockerfile, the CI env block, and the README header
with the yaml. `--fix` rewrites those derived files only. `check` runs
`validate` and `doctor` and does not rewrite. An optional policy file can
restrict fields. Generated CI and the pre-commit hook call `check`.

**Run it on this machine.** `goldenpath run` starts `python -m <package>.main`
with `GOLDENPATH_*` set. It uses the interpreter that installed goldenpath.
It does not create a virtualenv and does not install the project's
dependencies.

- `agent` prints `hello world` when MLflow is missing, and logs the example
  run when MLflow imports.
- `data-pipeline` needs MLflow on that same interpreter. A missing import
  prints the next step instead of a traceback.
- `eval` scores `evals/answers.yaml` against `evals/golden.yaml` and prints
  one pass or fail line per case. It does not call a model. `evals/judge.txt`
  is the prompt. `tracking.py` can log the counts when this project has
  MLflow. goldenpath does not call that hook and does not depend on MLflow.
  The example-org pack does not allow this template.
- `compare` pairs `fixtures/answers.txt` with `fixtures/golden.txt` and prints
  `data_id`, `metric`, `value`, and `count`. `value` is the number of lines
  that match. A mismatch still exits 0. `fixtures/prompt.txt` is not read.
  It does not call a model. The example-org pack does not allow this template.
- `train` fits the rows in `fixtures/sample-v1.yaml`, writes
  `artifacts/fit.txt`, and prints `dataset_id`, `device_class`, `metric`,
  and `value`. `value` is the residual. When `device_class` is omitted the
  line is `cpu`. It does not look at a GPU and it does not call a remote
  model. `tracking.log_fit` can log the intercept, slope, and residual when
  this project has MLflow. goldenpath does not call that hook and does not
  depend on MLflow. The example-org pack does not allow this template.
- `ml-pipeline` does not need MLflow. Set `entry` to a command that already
  prints, or set `entry_file: config/entry.local` and put the command in
  that gitignored file. Set one of those, not both. The command is not a
  shell. Only a bare `python` or `python3` is rewritten to this interpreter.
  A path is run as given. Captured stdout and
  stderr are written back. `entry_cwd` is the working directory. No `entry`
  prints `entry: not set` and exits 0. An existing project keeps its old
  `main.py` until that file is edited. `check` and `doctor` do not rewrite it.

**Diff the lines a run prints.** `stdout_record: true`, or
`goldenpath run --record`, stores only the entrypoint's stdout in
`records/stdout.txt`. The first run prints `record: wrote`. The same bytes
print `record: unchanged` and are not rewritten. A difference prints
`record: changed` and a unified diff. A zero exit with no stdout prints
`record: empty` and exits 1. A non-zero exit does not write or replace
that file, and it prints no record-change line. The same recorded runs
save stderr to `records/stderr.txt`. That file is not part of the diff.
The same recorded runs write `records/status.txt` after the stdout
decision. It holds the verdict, the exit code, the time, a hash of the
stdout file, and the owner, project, cost center, and environment. A
non-zero exit does not change those baseline fields. It records the
time, the exit code, and that the baseline was kept.
Those status lines go to stderr and are not stored in the stdout file.
The sidecar stores the verdict. Every printed line
is kept. Generated projects ignore `records/`.
`goldenpath status` prints the project name, that sidecar, and whether
the hash matches. When `trigger` is `always_on` it also prints whether
that container is running. It does not run the entrypoint or write a file. A
missing sidecar is said and the command exits 0. A hash mismatch is
shown and the command exits 1. When both `records/stdout.txt` and the
sidecar exist, `check` exits 1 if the hash does not match or the
sidecar's owner, project, cost center, or environment differs from
`config/project.yaml`. `check` does not fail when no stdout record
exists, and it still does not run the command or rewrite a file.
The CPU lines below are not part of the stdout file.
Without the field and without `--record`, run is unchanged.

**See whether a machine fits, then run here anyway.** `targets` lists a
fleet. `targets discover` records this machine. `targets onboard` prints a
table and writes it only with `--yes`. `doctor --target <name>` prints the
fit plan and does not connect or copy. `run --target <name>`, or
`compute_target`, prints that plan and then runs locally. `--target` wins.
An unknown name exits 2 before the run. A fit error does not stop the local
run. `device_class: cpu` prints `gpu_used: false` and that this CPU job runs
on this machine, including when no target is named. A CPU job cannot also
declare `needs: [cuda]`. A named GPU target still says its GPU stays idle.
This version does not SSH to the machine and does not sync a data file.

**Use a page on this computer.** `goldenpath ui` serves `127.0.0.1:8765`
only. It lists and creates projects, edits metadata, lists targets, runs,
and shows a deploy plan. Deploy from the page is a local-docker dry-run.
The page does not pass `--target`.

**Deploy, as a dry-run until you say apply.** The default target is local
Docker. `--apply` builds and starts the container. Set `deploy_file` in
`config/project.yaml` to a relative path of a Docker Compose file in the
project. A dry-run then prints that file and the `docker compose` command
and does not run it. `--apply` runs `docker compose -f <file> up -d` in the
project. Without the key,
deploy stays one image and one container, unless `resources.store` is
`postgres`. That store writes `deploy/store.yaml` on `--apply` and starts
the app plus one Postgres container. `connect aws` saves a
profile name or the word `env`. It does not copy a key. `deploy --target aws`
plans one App Runner service, a URL, and a monthly estimate. `--apply`
creates it. GCP and Azure are not targets.

**Pin Terraform modules without applying them.** `compose` checks a
`goldenpath.yaml`. It writes nothing. `compose --write` writes
`infra/main.tf` and, when the CI module is included, a workflow. The root
references each module by version and passes `local.tags`. It does not
contain module bodies, provider blocks, or resource blocks. It prints
`applied: no`. `upgrade --check` reports a newer pin and changes nothing.
Nothing in this CLI runs Terraform. The first `init` does not need
`goldenpath.yaml`.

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
goldenpath cost churn-model                # Prometheus labels and a Grafana panel
goldenpath catalog churn-model             # Backstage Component; add --write to save it
goldenpath report churn-model              # identity and policy; one note per path
goldenpath doctor churn-model              # Dockerfile, CI env, README vs project.yaml
goldenpath doctor churn-model --fix        # rewrite those files; never edits project.yaml
goldenpath check churn-model               # validate + doctor; non-zero if either fails
goldenpath status churn-model              # sidecar and hash; does not run
goldenpath stop churn-model                # stop the always-on container only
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
entrypoint runs that command without a shell and writes its stdout and
stderr back. Only a bare `python` or `python3` is rewritten to this
interpreter. A path is run as given. It does
not log a dummy metric. With no `entry`, it prints `entry: not set` and
exits 0. Set `entry` or `entry_file`, not both.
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
A non-zero exit does not write or replace `records/stdout.txt` and prints
no record-change line. Recorded runs also save stderr to
`records/stderr.txt`, which is not part of the diff.
An empty record can still leave `check` at 0. `check` reads
`records/stdout.txt` only when `records/status.txt` is also present, and
then only to compare the hash. The `record:` status lines go to stderr. It does not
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

Templates: `ml-pipeline` · `agent` · `data-pipeline` · `eval` · `compare` · `train`, loaded from `templates/`
in this repo. A directory dropped in `templates/` or
`~/.config/goldenpath/templates/` (with a `template.yaml` manifest) is usable
without changing the CLI.

## Open core
Free and Apache-2.0: the CLI, templates, schema, validators, and tag
propagation. There is no hosted control plane in this version. A paid
registry, SSO, and audit log are a design note in `SPEC.md`, not commands.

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
