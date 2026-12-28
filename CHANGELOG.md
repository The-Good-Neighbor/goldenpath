# Changelog

## 0.1.0 — 2026-12-19

First public cut. Not published to PyPI.

- `resources.trigger: always_on` detaches one container, publishes one
  port, and sets `--restart unless-stopped` and one health check. The
  port is `8080` unless `resources.port` is set. The template name does
  not decide detach. `manual`, and an omitted trigger, is a `--rm` job.
  `status` prints whether that container is running. `stop` runs
  `docker stop` on that container only. `run` does not read the block.
- `resources.store: postgres` makes a local `deploy` print
  `compose file: deploy/store.yaml`, the app container, and one postgres
  container. `--apply` writes that file and runs
  `docker compose -f deploy/store.yaml up -d`. The file has those two
  services. The image is `postgres:16`, auth is trust, and the postgres
  container has no host port or password. It does not run `psql`. It cannot be combined
  with `deploy_file`. `run` does not read the block.
- `resources.store: sqlite` uses the same named volume and prints
  `resource: file /data/store.sqlite`. `--apply` writes an empty
  `data/store.sqlite` and mounts it on the one container. It does not
  start a database server.
- `resources.store: directory` makes a local `deploy` print one named
  volume and the file `/data`. `--apply` creates that volume and mounts
  it on the one container. It does not add a container and it does not
  start a database. `run` does not read the block.
- `init` writes `resources.store: none` and `resources.trigger: manual`.
  A project that omits `resources` is still valid. A store other than
  `none`, `directory`, `sqlite`, or `postgres` is rejected, and any
  trigger other than `manual` or `always_on` is rejected. `store: none`
  does not change `deploy` or `run`.
- `train` includes `tracking.log_fit(intercept, slope, residual)`. The
  caller installs MLflow. `goldenpath run` does not call the hook, and the
  package does not depend on MLflow.
- `init --template train` fits the rows in `fixtures/sample-v1.yaml` and
  writes `artifacts/fit.txt` with the intercept and slope. `goldenpath run`
  prints `dataset_id`, `device_class`, `metric`, and `value`. `value` is
  the residual of that line. When `device_class` is omitted the line is
  `cpu`. It does not look at a GPU and it does not call a remote model.
  The example-org pack does not allow `train`.
- `init --template compare` writes `fixtures/golden.txt`,
  `fixtures/answers.txt`, and `fixtures/prompt.txt`. `goldenpath run` prints
  `data_id`, `metric`, `value`, and `count`. `value` is how many lines match
  by position. A mismatch still exits 0. The prompt file is not read. The
  command does not call a model. `--record` stores that stdout. The
  example-org pack does not allow `compare`.
- `init --template eval` writes a local scorer, `evals/golden.yaml`,
  `evals/answers.yaml`, and `evals/judge.txt`. `goldenpath run` prints one
  pass or fail line per case. It does not call a model. `tracking.py` can
  log the counts when the project has MLflow. The package does not depend
  on MLflow and does not call that hook. The example-org pack does not
  allow `eval`. Five to ten teams using the tool is backlog, not a command.
- Docs pages under `docs/` cover the project, containers, Terraform
  pins, cost, catalog, and report. They are markdown, not a published
  website. `examples/packs/example-org` is a policy pack. `prod-only.yaml`
  allows only `prod`. It does not contain a `template.yaml`.
- `init` writes `template_stamp` into `config/project.yaml`. The value
  is a sha256 of the template files that were copied, not of the project
  after someone edits it. `report` prints the key only when it is already
  there. Nothing is uploaded.
- `goldenpath report` prints one note per path. The first line is the path
  you passed, then the identity fields and the policy result.
  `template_version` is printed only when the yaml already has it. A
  missing path exits 2 and the other paths are still printed. It writes
  nothing and does not phone home.
- Docs name three jobs: the project, container deploy, and Terraform pins.
  `compose` and `upgrade --check` do not run Terraform. The thin root's
  module `source` is a pin, not a registry Terraform can fetch. The CLI is
  not a hosted platform.
- `goldenpath catalog` prints a Backstage Component from
  `config/project.yaml`. The label keys use the Prometheus form and the
  values stay as they are in the yaml. `--write` saves `catalog-info.yaml`
  and does not edit `project.yaml`. It does not call Backstage.
- `goldenpath cost` prints the project tags as Prometheus labels and a
  Grafana panel the person pastes. `goldenpath:cost-center` becomes
  `goldenpath_cost_center`. It writes nothing and does not query Prometheus.
  `tags --format prometheus` prints the same labels. `--format all` stays
  the four existing dialects.
- `deploy_file` in `config/project.yaml` points at a Docker Compose file
  in the project. A dry-run prints that file and the `docker compose`
  command and does not run Docker. `--apply` runs
  `docker compose -f <file> up -d` in the project. Without the key, deploy
  stays one image and one container. `compose`
  still only checks Terraform pins.
- `goldenpath status` prints the project name, `records/status.txt`, and
  whether the hash matches. It does not run the entrypoint or write a file.
  A missing sidecar exits 0. When both record files exist, `check` exits 1
  if the hash or the four identity fields disagree. A missing record does
  not fail `check`.
- A recorded run writes `records/status.txt` after the stdout decision:
  verdict, exit code, time, a hash of `records/stdout.txt`, and the owner,
  project, cost center, and environment. A non-zero exit does not change
  those baseline fields. It records the time, the exit code, and that the
  baseline was kept. An unchanged run may refresh the time.
- An `ml-pipeline` command rewrites only a bare `python` or `python3`.
  A path, including one whose filename is `python3`, runs as given.
  `check` exits 1, and does not rewrite the file, when the command names
  a path and `main.py` still rewrites a `python3` filename. A bare
  `python3` does not trip that check.
- A recorded non-zero exit does not write or replace `records/stdout.txt`
  and prints no record-change line. The same runs save stderr to
  `records/stderr.txt`. That file is not part of the stdout diff. A zero
  exit with no stdout still writes the empty record and exits 1.
- README, the agent skill, and the spec now list the ways this version is
  used. Behavior is unchanged. `ONBOARDING.md` marks the prompt and model
  steps as design, not as commands.
- `init`, `validate`, and `tags` require owner, project, cost center, and
  environment, and print those values as AWS tags, MLflow tags, Docker
  labels, and Kubernetes labels.
- Built-in templates: `ml-pipeline`, `agent`, `data-pipeline`. A directory
  in `templates/` or `~/.config/goldenpath/templates/` is picked up without
  a CLI change.
- `doctor` compares Dockerfile labels, CI env, and the README metadata block
  with `config/project.yaml`. `--fix` rewrites those derived files only.
- `check` runs `validate` and `doctor` and does not rewrite files. The
  repo-root GitHub Action and the pre-commit hook call it.
- Generated projects log an MLflow run tagged from `config/project.yaml`.
  The goldenpath package does not depend on MLflow.
- `deploy` targets local Docker. The default is a dry-run. `--apply` builds
  the image and starts the container. Both calls carry every goldenpath label.
- Optional org policy (`--policy`, `GOLDENPATH_POLICY`, or
  `./goldenpath-policy.yaml`) can require extra fields and restrict
  environments, templates, cost centers, and project names. No policy file
  leaves validation unchanged.
- `init` with only a name uses defaults: owner from git config, cost center
  `personal`, environment `dev`, template `agent`. It prints one next-step
  line and does not prompt. An explicit blank is still rejected.
- `run` executes the generated entrypoint with `GOLDENPATH_*` set. The
  default agent still runs when MLflow is not installed.
- `run --record`, or `stdout_record: true`, saves the entrypoint's stdout
  to `records/stdout.txt` and prints a diff. It does not import MLflow.
  Without that field or flag, run is unchanged. `check` and `doctor` do
  not edit `main.py`. A zero exit that wrote nothing prints
  `record: empty records/stdout.txt` and exits 1. Generated projects
  ignore `records/`.
- `run --target`, or `compute_target`, prints the fit plan and then runs
  locally. It does not copy a data binding and does not refuse a machine
  that lacks the file. An unknown target exits 2 before the entrypoint.
  A fit error is printed and does not change a successful exit.
- `init` of `data-pipeline` says MLflow has to be importable on this
  interpreter before run. A missing import prints that same next step
  instead of a traceback. The goldenpath package does not depend on MLflow.
- `ml-pipeline` reads `entry` from `config/project.yaml`, runs that command,
  and writes its stdout back. It does not log `accuracy=1.0` and it does
  not ask for MLflow first. No `entry` prints `entry: not set`.
  Optional `entry_cwd` is the command's working directory. A relative path
  is relative to the project. With no `entry_cwd`, the command runs in the
  project directory.
- `device_class: cpu` prints `gpu_used: false` and `This cpu job runs on
  this machine.` on the local run, including when no target is named. Those
  lines are not part of `records/stdout.txt`. A CPU job is not described as
  a GPU run. The fit plan is unchanged, and the run is not refused.
- Optional `entry_file` must be `config/entry.local`. That gitignored file
  is the command. `config/project.yaml` only points at it. `check` does not
  require the file. `run` exits 2 when it is missing or empty.
- `record: wrote`, `record: unchanged`, and `record: changed` go to stderr.
- When `entry`, `entry_file`, or `stdout_record` is set, `check` exits 1 if
  `main.py` still logs `accuracy=1.0` or captures a command without writing
  it back. It does not rewrite `main.py`. `doctor` does not edit it.
- `targets discover` probes this machine and merges it into `targets.yaml`.
  Other entries are kept. No other host is contacted.
- `targets onboard` detects this machine, Docker, loopback model ports, SSH
  aliases, and cloud profile names. `--describe` adds machines from a
  sentence. Nothing is written until `--yes`. A failed probe is saved
  unverified and does not block `init`. Keys and addresses are not stored.
- `ui` serves a local page on 127.0.0.1 to list and create projects, edit
  details, list machines, run, and show a deploy plan. It calls the same
  functions as the CLI. Deploy from the page is a dry run.
- `connect aws` checks identity with a read-only call and saves a profile
  name, or the word `env`, under the home config. The key is not copied.
- `deploy --target aws` prints a dry-run plan for one App Runner service,
  including every tag, a URL, and a monthly estimate. `--apply` builds the
  image and asks AWS to create that service. The default target is still
  local Docker.
- `compose` checks a `goldenpath.yaml` of pinned modules, required inputs,
  metadata, and environment profiles. It does not generate infrastructure.
  The first run does not need the file. Example modules are `ci-pipeline`
  and `container-service`. The example recipe is `agent-service`.
- `compose --write` writes `infra/main.tf` referencing pinned module
  versions and metadata tags. With the CI module it also writes a workflow.
  Module bodies are not copied. Nothing is applied.
- `upgrade --check` prints module pin bumps as a diff summary. It does not
  edit pins, write a root, or apply.
