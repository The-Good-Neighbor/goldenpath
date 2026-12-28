---
name: goldenpath
description: >
  Use and troubleshoot goldenpath, the Apache-2.0 CLI that scaffolds an ML,
  agent, data-pipeline, eval, compare, or train project and stamps required ownership metadata onto
  tags. Use when the user runs /goldenpath, or asks to init, validate, tag,
  doctor, check, status, deploy, connect aws, compose, upgrade, run, list targets, discover this machine, onboard targets, or open the local UI for a goldenpath project, fix a policy or metadata
  error, add a template, check a composition of pinned modules, or explain why Docker, CI, MLflow, or Kubernetes
  tags do not match config/project.yaml.
---

# Goldenpath

Help the user run or fix goldenpath. It is a command-line launcher, not a
hosted platform. AWS is the one cloud deploy (`connect aws`, then
`deploy --target aws`, dry-run unless `--apply`). Do not invent GCP, Azure,
a PyPI package, a hosted control plane, or a `terraform apply`.

Three jobs, and they do not call each other. The project is `init`, `check`,
`run`, and `status`. Containers are `deploy`: one image, the Compose file
named by `deploy_file`, `deploy/store.yaml` when `resources.store` is
`postgres`, or one App Runner service. Terraform is only
`compose` and `upgrade --check`. `compose` checks pins in `goldenpath.yaml`.
`compose --write` writes `infra/main.tf` with a `goldenpath://modules/<name>`
source and `local.tags`, then prints `applied: no`. That source is not a
registry Terraform can fetch. No command runs `terraform apply`. `cost`,
`catalog`, and `report` only print. `report` does not phone home.
The page set is markdown under `docs/`. It is not a published website.
`examples/packs/example-org` is a policy pack: `policy.yaml`, `prod-only.yaml`,
and a list of template names. It contains no `template.yaml`.

`config/project.yaml` is the source of truth. Dockerfile labels, the CI
`GOLDENPATH_*` env block, and the README metadata block are derived. Read
the yaml before editing any of them.

The package is not on PyPI. It needs Python 3.11 or 3.12 and PyYAML. The
goldenpath package itself must not depend on MLflow. Generated projects may.

## Ways to use it

The README section of the same name is the map. This version can:

- Stamp owner, project, cost center, and environment, then print or check those tags (`init`, `validate`, `tags`, `cost`, `catalog`, `report`, `doctor`, `check`). `cost` prints Prometheus labels and a Grafana panel. It writes nothing and does not query Prometheus. `catalog` prints a Backstage Component. `--write` saves `catalog-info.yaml` and does not edit `project.yaml` or call Backstage. `report` prints one note per path. The first line is the path you passed, then a policy rule that failed, and `template_stamp` when `init` wrote one. It writes nothing and does not look past those paths. An optional policy file can restrict the fields.
- Run the generated entrypoint on this machine (`run`). `agent` works without MLflow. `data-pipeline` needs it on this interpreter. `eval` scores `evals/answers.yaml` against `evals/golden.yaml` and prints a pass or fail line per case. It does not call a model. `evals/judge.txt` is the prompt. `tracking.py` can log the counts when the project has MLflow. goldenpath does not call that hook. The example-org pack does not allow `eval`. `compare` pairs `fixtures/answers.txt` with `fixtures/golden.txt` and prints `data_id`, `metric`, `value`, and `count`. A mismatch still exits 0. `fixtures/prompt.txt` is not read. It does not call a model. The example-org pack does not allow `compare`. `train` fits the rows in `fixtures/sample-v1.yaml`, writes `artifacts/fit.txt`, and prints `dataset_id`, `device_class`, `metric`, and `value`. `value` is the residual. When that field is omitted the line is `cpu`. It does not look at a GPU and it does not call a remote model. `tracking.log_fit` can log the intercept, slope, and residual when the project has MLflow. goldenpath does not call that hook. The example-org pack does not allow `train`. `ml-pipeline` runs an `entry` command, or a gitignored `config/entry.local`, not both, without a shell, and writes the output back. Only a bare `python` or `python3` is rewritten to this interpreter. A path is run as given.
- Save that stdout to `records/stdout.txt` and diff it (`--record` or `stdout_record: true`). Status lines go to stderr. A zero exit with no stdout fails. A non-zero exit does not replace that file. Stderr is saved to `records/stderr.txt` and is not diffed. `records/status.txt` stores the verdict, exit code, time, stdout hash, and the four identity fields. A failure keeps the baseline fields. Every printed line is kept. `status` prints that sidecar and whether the hash matches. It does not run. `check` exits 1 only when both record files exist and the hash or the four identity fields disagree.
- Print a fit plan and still run locally (`run --target`, `compute_target`, `doctor --target`). It does not copy. `device_class: cpu` prints `gpu_used: false`, and that line is not stored.
- Serve a loopback page (`ui`). Deploy from the page is a dry-run.
- Plan local Docker or one AWS App Runner service. Nothing is created until `--apply`. Optional `deploy_file` is a relative path to a Docker Compose file. That dry-run prints the compose command and does not run it. `--apply` runs `docker compose -f <file> up -d` in the project. `resources.store: postgres` is the same shape for a file goldenpath writes: the dry-run names `deploy/store.yaml` and two containers, and `--apply` writes the file and runs `docker compose -f deploy/store.yaml up -d`. `connect aws` stores a profile name, not a key.
- Check Terraform module pins (`compose`) and report bumps (`upgrade --check`). `--write` writes `infra/main.tf` and prints `applied: no`. It does not run Terraform.

It does not create a virtualenv, install the project's dependencies, rewrite an existing `main.py`, SSH to a homelab machine, sync a data file, schedule a run, or filter printed lines. GCP, Azure, PyPI, and a hosted control plane are not in this version.

```bash
python3 -m pip install -e .          # from a checkout of this repo
python3 -m pip install "git+https://github.com/The-Good-Neighbor/goldenpath.git@main"
```

## What to run

Commands other than `targets`, `connect`, `compose`, and `upgrade` take the project directory, or `config/project.yaml`. `compose` and `upgrade` take a `goldenpath.yaml` path, or a directory that contains that file.

```bash
goldenpath init <name> [--owner <handle>] [--project <slug>] \
  [--cost-center <id>] [--environment <env>] [--template <template>]
goldenpath run [project] [--record] [--target name]
                                          # local run. --target prints the plan first
goldenpath validate <project>
goldenpath tags <project> --format all    # aws | mlflow | docker | k8s
goldenpath cost <project>                 # Prometheus labels and a Grafana panel
goldenpath catalog <project>              # Backstage Component; --write saves it
goldenpath report <project> [project ...] # identity and policy; writes nothing
goldenpath doctor <project>               # report drift; change nothing
goldenpath doctor <project> --fix         # rewrite derived files only
goldenpath check <project>                # validate, then doctor; no rewrite
goldenpath status <project>               # sidecar and hash; does not run
                                          # always_on also prints the container state
goldenpath stop <project>                 # docker stop of that container only
goldenpath deploy <project>               # local-docker dry-run
goldenpath deploy <project> --apply       # docker build, then docker run
                                          # deploy_file: compose up -d
                                          # store postgres: write deploy/store.yaml, then compose up -d
goldenpath connect aws                    # save a profile or env reference
goldenpath deploy <project> --target aws  # App Runner dry-run; --apply creates it
goldenpath compose [goldenpath.yaml]      # check pins; writes nothing
goldenpath compose [goldenpath.yaml] --write
                                          # thin root and CI; does not apply
goldenpath upgrade --check [goldenpath.yaml]
                                          # pin bumps; changes nothing
goldenpath targets                        # list the fleet; no connection
goldenpath targets discover               # probe this machine; merge targets.yaml
goldenpath targets onboard [--describe TEXT] [--yes]
                                          # table first; --yes writes it
goldenpath ui                             # local page on 127.0.0.1:8765 only
goldenpath doctor <project> --target <name>
                                          # fit check and port plan; no copy
```

Omitted init flags default to owner from `git config --global user.email`
(then `user.name`, then the account name), cost center `personal`,
environment `dev`, and template `agent`. A git name with spaces is skipped.
Init prints one `Next:` line. There is no prompt. `targets onboard` does
not add one. An explicit blank exits 2
and writes nothing. `init` does not write `goldenpath.yaml`. A composition
is optional. `compose` checks it and writes nothing. `compose --write`
writes a thin root and does not apply. `upgrade --check` only reports bumps.

| Command | 0 | non-zero |
| --- | --- | --- |
| `init` | project written, one `Next:` line | 2: invalid metadata, policy, template error, or destination not empty. Nothing is written on metadata or policy failure. |
| `run` | the entrypoint exited 0. `--record` or `stdout_record: true` also saves stdout. A named target prints the fit plan and does not change a zero exit. `device_class: cpu` prints that this run is cpu and the GPU is not used. | the entrypoint's code. 1: metadata invalid, including a non-bool `stdout_record`, a bad `entry`, a bad `entry_cwd`, a bad `entry_file`, or `device_class: cpu` with `needs: [cuda]`. Also 1 when a recorded run exits 0 and writes no stdout. 2: yaml or `src/<package>/main.py` missing, the target name is not in the registry, or `config/entry.local` is missing or empty. A record write error returns the entrypoint code, or 2. The plan does not stop a local run. |
| `validate` | metadata ok | 1: schema or policy failed. 2: `config/project.yaml` missing. |
| `tags` | tags printed | 1: metadata invalid. 2: file missing. |
| `cost` | Prometheus labels and a Grafana panel. Writes nothing. | 1: metadata invalid. 2: file missing. |
| `catalog` | a Backstage Component. `--write` saves `catalog-info.yaml` and does not edit `project.yaml`. | 1: metadata invalid. 2: file missing. |
| `report` | one note per path. The first line is the path you passed. Then `policy: none` or `policy: ok`, or the rule error. `template_version` and `template_stamp` only when the yaml has those keys. Writes nothing. | 1: metadata invalid or a policy rule failed. Other paths are still printed. 2: a path is missing or not YAML. Other paths are still printed. |
| `doctor` | derived files match | 1: drift, printed as `file / expected / found`. 2: yaml missing, not YAML, or metadata invalid. |
| `check` | validate and doctor passed, and the entrypoint is not the old captured-command file | the validate code, otherwise the doctor code. Also 1 when `entry`, `entry_file`, or `stdout_record` is set and `main.py` still logs `accuracy=1.0`, captures a command without writing it back, or rewrites a `python3` filename while the command names a path. A bare `python3` does not trip that last check. Also 1 when both `records/stdout.txt` and `records/status.txt` exist and the hash mismatches, or the sidecar's owner, project, cost center, or environment differs from `config/project.yaml`. A missing record does not fail. Never rewrites. Never runs the entry. |
| `status` | project name, the sidecar, and `hash: matches`. A missing sidecar is said. `trigger: always_on` also prints `container: <name> running` or another state. That line does not change the exit code. | 1: the hash does not match the stdout file. 2: yaml missing or not YAML. Does not run the entry or write a file. |
| `stop` | `docker stop` of the always-on container named for this project, and no other container. | 2: the trigger is not `always_on`, or the metadata is invalid. Docker's own code if the stop fails. |
| `compose` | pins, inputs, and profiles ok. Writes nothing. | 1: the composition is invalid. 2: the file is missing or not YAML. Nothing is written. |
| `compose --write` | `infra/main.tf` and, with a ci module, a workflow. `applied: no`. | 1 or 2, as `compose`. An invalid file is not written. Nothing is applied. |
| `upgrade --check` | pins match the modules. `no bumps`. | 1: a module version differs. Nothing is written. 2: the file is missing, not YAML, or `--check` was omitted. |
| `connect aws` | reference saved, one `Next:` line | 2: identity failed, the aws CLI is missing, or the home file is invalid. Nothing is written. |
| `deploy` | dry-run plan, or the target was created. With `deploy_file`, the dry-run names that file and the `docker compose` command and does not run Docker. `--apply` runs `docker compose -f <file> up -d`. With `store: postgres`, the dry-run names `deploy/store.yaml` and two containers and writes nothing. `--apply` writes that file and runs `docker compose -f deploy/store.yaml up -d`. | 2: bad metadata, unknown target, no Dockerfile, a bad or missing `deploy_file`, or `deploy/store.yaml` could not be written. Docker's own code, or the aws CLI's, if `--apply` fails. Also 2 when aws is not connected, `deploy_file` is absent, and `store` is not `postgres`. |
| `targets` | fleet printed | 2: the targets file is missing or invalid. |
| `targets discover` | this machine merged into `targets.yaml` | 2: the destination is not a valid registry. The file is left as it was. |
| `targets onboard` | table printed. `--yes` merges rows, including unverified ones. | 2: `--yes` and the destination is not a valid registry. The file is left as it was. |
| `ui` | prints `Next: open http://127.0.0.1:<port>` and serves that page | 2: the port is already in use. |
| `doctor --target` | drift result, then the fit plan | 1: this target cannot start the job. 2: the name is not in the registry. Nothing is copied. |

`--dry-run` is the default. Passing both `--dry-run` and `--apply` exits 2.
`check` has no `--policy` flag. `init`, `validate`, and `report` do. `check` still
enforces a policy discovered from the environment or a policy file, because
it runs `validate`.

After a change, run `goldenpath check <project>`. In this repo, run
`python3 -m unittest discover -s tests -q`.

## Metadata

Required keys: `name`, `owner`, `project`, `cost_center`, `environment`,
`template`. `description` is optional. `init` writes those keys plus
`resources.store: none`, `resources.trigger: manual`, and
`template_stamp`, a sha256 of the template source files it copied.
An older file without `resources` is still valid. `store` may be `none`,
`directory`, `sqlite`, or `postgres`. `trigger` may be `manual` or
`always_on`. Any other store or trigger is rejected. `run` does not
read the block. `manual`, and an omitted trigger, is a `--rm` job. The
template name does not decide that. `always_on` prints one
`resource: port` line. The port is `8080` unless `resources.port` is
set, and `port` is rejected on any other trigger. `--apply` starts that
one container with `--detach`, one `--publish`, `--restart unless-stopped`,
and one `--health-cmd`. `status` prints whether that container is
running. `stop` runs `docker stop` on that container only. `always_on`
cannot be combined with `deploy_file`. A local `deploy` of `directory`
prints one named volume and `resource: file /data`. `sqlite` prints
`resource: file /data/store.sqlite`. `--apply` creates that volume and
mounts it on the one container. For sqlite it also writes an empty
`data/store.sqlite`. Those two do not add a container or start a database
server. `postgres` prints `compose file: deploy/store.yaml`, the app
container, and one postgres container, then
`docker compose -f deploy/store.yaml up -d`. `--apply` writes that file
and starts it. The file has exactly two services. The postgres image is
`postgres:16`, auth is trust, the postgres container has no host port and no password, and
goldenpath does not run `psql`. `postgres` cannot be combined with
`deploy_file`. `deploy --target aws` with this store still starts that
local file and does not create a hosted database.
`config/project.yaml` is not part of that hash. The owner and the project
name do not change it. A later edit of the generated project does not
change the stored value. When the key is present it must be 64 lowercase
hex characters. An older file without the key is still valid. `report`
prints it only when the key is already there. Nothing uploads it.
Add any other key by editing `config/project.yaml` afterward. `validate` leaves
unknown keys in place. `compute_target`, `needs` (`cuda` or
`model_endpoint`), `device_class`, `weights_gb`, `data`, `stdout_record`,
`entry`, `entry_cwd`, `entry_file`, `deploy_file`, and `resources` are optional and are checked when present. `resources` may set `store` to `none`, `directory`, `sqlite`, or `postgres`, and `trigger` to `manual` or `always_on`. `port` is an integer from 1 to 65535 and is set only when the trigger is `always_on`. Other values are rejected. `postgres` and `always_on` cannot be set with `deploy_file`. Absent, `deploy` is unchanged. `deploy_file` is a relative path inside the project, with no `..`. It points at a Docker Compose file. The services stay in that file. A dry-run prints the file and `docker compose -f <file> up -d` and does not run Docker. `--apply` runs that command in the project. Absent, deploy is unchanged. A `cpu`
job cannot also need `cuda`. On `run`, `device_class: cpu` prints
`device_class: cpu`, `gpu_used: false`, and `This cpu job runs on this
machine.`, including when no target is named. A CPU job is not described as
a GPU run. Those lines are not stored in `records/stdout.txt`. They do not
stop the run. `stdout_record` must be true or false. When it is true,
`run` saves stdout to `records/stdout.txt` and prints a diff. It does not
use MLflow. `entry` is a command string. The `ml-pipeline` entrypoint runs
it without a shell and writes the captured stdout back. Only a bare
`python` or `python3` is rewritten to this interpreter. A path is run as
given. No `entry` prints `entry: not set`.
Optional `entry_cwd` is that command's working directory. A relative path
is relative to the project. An absolute path is used as given. With no
`entry_cwd`, the command runs in the project directory. `check` does not
look for the directory. `entry_file` must be `config/entry.local`. That
gitignored file is the command, and `config/project.yaml` only points at it.
`check` does not require the file. `run` exits 2 when it is missing or empty.
Set `entry` or `entry_file`, not both. That template does not log a dummy
metric and does not require MLflow. `data-pipeline` still does.

- `name` and `project`: lowercase slug, 2–63 characters, `[a-z0-9][a-z0-9_-]*`.
- `owner`: handle or email, no spaces.
- `cost_center`: letters, digits, `.`, `_`, `-`, no spaces.
- `environment`: `sandbox`, `dev`, `test`, `staging`, or `prod`.
- `template`: `ml-pipeline`, `agent`, `data-pipeline`, `eval`, `compare`, or
  `train`, unless a discovered template adds a name. The example-org pack
  does not allow `eval`, `compare`, or `train`.

Built-in templates live in `templates/<name>/` in a checkout, and in
`goldenpath/builtin_templates/` inside a wheel. A directory of the same name
in `~/.config/goldenpath/templates/` replaces the built-in. Each directory
needs a `template.yaml` whose `name` matches the directory. A broken manifest
fails discovery for every template (`error: template:`), including the
built-ins. An unknown template name exits 2.

`{{variable}}` in a template file is a placeholder. `config/project.yaml` is
not rendered that way. It is a PyYAML dump, so quoting stays exact.

## Tags

`goldenpath tags` prints seven entries. `managed-by` is always `goldenpath`.
An eighth, `goldenpath:compute-target`, is printed only when `compute_target`
is set.

| Format | Shape |
| --- | --- |
| aws | JSON list of `Key` / `Value`. Key keeps the colon: `goldenpath:owner`. |
| mlflow | `goldenpath:owner=adam` |
| docker | `LABEL goldenpath.owner="adam"` (colon becomes a dot) |
| k8s | `goldenpath/owner: adam`. The name key is `goldenpath/name`, not `app.kubernetes.io/name`. Characters outside `[A-Za-z0-9_.-]` become `-`, and the value is cut at 63 characters. `adam@example.com` becomes `adam-example.com`. |
| prometheus | `goldenpath_cost_center=CC-1042`. The colon and the hyphen become underscores. `cost` also prints a panel whose query is `sum by (goldenpath_cost_center) (SERIES)`. `SERIES` is the person's metric. `--format all` does not include this dialect. |

Local deploy puts every tag from that map on **both** `docker build` and
`docker run`. Image: `goldenpath-<project>:<environment>`. Container:
`goldenpath-<project>-<environment>`. `trigger: always_on` is a detached
service with one published port, `--restart unless-stopped`, and one
health check. Every other trigger is a `--rm` job. The template name
does not decide that. When
`deploy_file` is set, `--apply` does not add these labels. The compose file
owns the services. When `store` is `postgres`, the written compose file
puts those labels on both the app service and the postgres service.

`deploy --target aws` puts those same tags on the image build and on one
App Runner service. The default `deploy` is still local Docker. The page's
deploy action does not take a cloud target.

## Policy

Optional. With no policy file, validation is the table above and nothing
more. Discovery order: `--policy`, then `GOLDENPATH_POLICY`, then
`./goldenpath-policy.yaml`, and for `validate` and `report` also
`<project>/goldenpath-policy.yaml`. Example: `examples/org-policy.yaml`.

A failure names the rule: `required_fields`, `environments`, `templates`,
`cost_center_allow`, or `project_allow`. Patterns use a full match.

`init` cannot set an extra required field. There is no `--team` flag. If the
policy requires `team`, init exits 2 and creates nothing. Init without that
policy, add the field to `config/project.yaml`, then `validate --policy`.

## Troubleshooting

Match the stderr line, then do that one thing.

- **`goldenpath: command not found`.** The venv is not active, or the package
  is not installed. Install from the git URL above. Do not look on PyPI.
- **`error: no templates discovered` or `error: template:`.** Discovery
  aborted. One broken `template.yaml` on the path fails every template, not
  just its own name. A same-named directory in
  `~/.config/goldenpath/templates/` replaces the built-in, so a broken file
  there is enough. Fix or remove that directory. In a checkout,
  `templates/ml-pipeline/template.yaml` must exist.
- **`goldenpath ui` is open.** It listens on `127.0.0.1` only. Each page
  has one `Next:` line. Creating a project calls `init`. Saving details
  edits `config/project.yaml` and leaves every other key alone. Run and the
  deploy plan call `run` and `deploy`. The page does not pass `--target`.
  If the project sets `compute_target`, the page shows the fit plan and then
  the entrypoint output. It does not copy a file. The page's deploy action
  is a dry run: it does not build a container and it does not take a cloud
  target.
- **`targets discover` replaced the sample fleet.** A user file wins over
  `examples/targets.yaml`. Discover writes this machine only. Copy the
  example to `~/.config/goldenpath/targets.yaml` or `./targets.yaml` first
  if those other names should stay; discover then refreshes this machine
  and leaves the rest. It does not SSH.
- **`targets onboard` printed a table and did not write.** That is success
  without `--yes`. Re-run the printed `Next:` line to write the rows. A row
  with `verified: false` is still saved. `init` does not read it and does
  not prompt. The command stores a profile name, not a key or an address.
- **`run` printed `hello world`.** The default agent found no MLflow and
  still finished. Install MLflow on that same interpreter to log the example
  run. Do not add it to the goldenpath package. That first run does not
  write `records/stdout.txt`.
- **`record: wrote records/stdout.txt`.** That is success. The file is the
  entrypoint's stdout. Generated projects ignore `records/`. Remove that
  `.gitignore` line only when the output is safe to publish. A later run
  prints `record: changed records/stdout.txt` and a diff, or
  `record: unchanged` when the bytes match and the file is left as it was.
  Those status lines go to stderr, including `record: empty`. They are not
  part of the recorded stdout. `check` does not rewrite the entrypoint
  and does not run it. When `entry`, `entry_file`, or `stdout_record` is
  set, `check` reads `main.py` and exits 1 if it still logs `accuracy=1.0`
  or captures a command without writing it back. It does not rewrite that
  file. Without those fields it does not read `main.py`. When both
  `records/stdout.txt` and `records/status.txt` exist, `check` exits 1 if
  the hash mismatches or the four identity fields differ from
  `config/project.yaml`. A missing record does not fail `check`.
  `goldenpath status` prints the name, the sidecar, and whether the hash
  matches. When `trigger` is `always_on` it also prints whether that
  container is running. It does not run or write. `goldenpath stop`
  runs `docker stop` on that container only. `doctor` does not edit `main.py`.
  Pass `--record` or set `stdout_record: true`. Neither imports MLflow. A
  fit plan printed before the entrypoint is not part of that file. A
  non-zero exit does not write or replace `records/stdout.txt` and prints
  no `record:` change line. Stderr from that run is in
  `records/stderr.txt`, not in the diff.
- **`record: empty records/stdout.txt`.** The entrypoint exited 0 and wrote
  nothing, so `run` exits 1. `check` can still exit 0. A command whose
  output was captured is not stdout until `main.py` writes it back. The
  `ml-pipeline` template does that when `entry` is set. Set `entry` to the
  command that already prints. Do not log a stand-in metric in its place.
- **`run` printed `port:` and then the entrypoint.** That is success. The
  plan is not a refusal. A CPU job on a GPU machine says the GPU stays idle.
  The file named in a data binding is not copied, and a missing path does
  not stop the run. `--target` wins over `compute_target`. `doctor --target`
  is the check that returns 1. An unknown `--target` exits 2 and does not run.
- **`error: entry file not found: config/entry.local`.** `entry_file` is
  set and that file is missing or empty. `check` can still exit 0. Put the
  command string in `config/entry.local`. Do not put the command in
  `config/project.yaml`. The file is gitignored. `run` exits 2 and does not
  start the entrypoint.
- **`error: src/<package>/main.py still logs accuracy=1.0` or `does not
  write it back`.** `entry`, `entry_file`, or `stdout_record` is set and
  the entrypoint is still the old file. Replace that `main.py` with one
  that writes captured stdout back and does not log `accuracy=1.0`. `check`
  does not rewrite it. `doctor --fix` does not either.
- **`error: src/<package>/main.py rewrites a python3 filename`.** The
  command's first word is a path, and `main.py` still rewrites every
  filename that starts with `python3`. A bare `python3` does not do this.
  Edit that `main.py`. `check` does not rewrite it.
- **`entry: not set`.** This was `ml-pipeline` with no `entry` command.
  Put the command that already prints in `config/project.yaml`, then
  `goldenpath run`. The template writes that command's stdout back. It
  does not need MLflow, and it does not log `accuracy=1.0`. An already
  generated project keeps its old `main.py` until that file is edited.
- **A command run by `entry` cannot import a module that sits beside the
  script.** Set `entry_cwd` to that directory. A relative path is relative
  to the project. The command is not a shell, so `cd` in the command string
  does not change the directory. An already generated `main.py` keeps
  running in the project directory until that file is replaced.
- **`device_class: cpu` and `gpu_used: false`.** The project set
  `device_class: cpu`. This run is on this machine and did not use a GPU.
  The lines are not stored in `records/stdout.txt`. A named GPU target still
  prints that its GPU stays idle. Neither line stops the run or copies a file.
- **`Next: MLflow has to be importable on this interpreter before run.`**
  This was `data-pipeline`. `goldenpath run` uses the interpreter that
  installed goldenpath. It does not create a virtualenv and it does not
  install `pyproject.toml`. Run the `pip install mlflow` command on that
  interpreter, then `goldenpath run`. The entrypoint prints this instead
  of a traceback.
- **`error: entrypoint not found`.** `goldenpath run` looks for
  `src/<name-with-underscores>/main.py`. The name in `config/project.yaml`
  is the package name. Do not point `run` at a file that is not a project.
- **`error: invalid metadata` on init (exit 2), and no directory.** Read the
  bullet. Blank field, slug, environment, template, or a policy rule. Fix
  the flag or the policy. Do not create the project by hand to get past it.
- **`INVALID:` on validate (exit 1).** Same rules, against
  `config/project.yaml`. A policy error includes the rule name. Exit 2 means
  the yaml path is wrong or the file is absent.
- **doctor `file / expected / found` (exit 1).** Something derived drifted.
  If `project.yaml` is what the user intends, `goldenpath doctor <project>
  --fix` rewrites the Dockerfile labels, the CI env block, and the README
  header through the Template line. It never edits `project.yaml`, and it
  does not create a missing Dockerfile, CI workflow, or README. If the user
  edited a label on purpose, leave it. Doctor only reports it. Do not run
  `--fix` unless they want the derived files put back in line with the yaml.
- **doctor exit 2.** The yaml is missing, not valid YAML, or fails the
  schema. `--fix` will not repair that. Fix `config/project.yaml`, then
  check again.
- **`error: composition is invalid:`.** Read the bullet. A version must be
  `N.N.N`, a required input is missing, metadata is incomplete, or a module
  `requires` another module that is not listed. `goldenpath compose` without
  `--write` does not generate Terraform and does not deploy. The first
  `init` / `run` does not need `goldenpath.yaml`. Exit 2 means the file is
  missing or not YAML.
- **`compose --write` printed `applied: no`.** That is success. `infra/main.tf`
  references module versions and tags. It does not contain module bodies.
  Nothing was applied. Do not run Terraform from this command.
- **`upgrade check: read-only`.** A line `name old -> new` is a bump. The
  composition file was not edited. There is no apply. Change the pin by
  hand, then `compose` again. `no bumps` means the pins match the modules.
- **`check` failed.** It prints both results and writes nothing. It also
  enforces a discovered policy even though it has no `--policy` flag. Look
  for `GOLDENPATH_POLICY` and for `goldenpath-policy.yaml` in the working
  directory and in the project. Fix metadata or drift, then re-run `check`.
- **`deploy` printed a plan and `dry-run: no resources will be created`.**
  That is success. Nothing was built. If the plan names a compose file,
  re-run with `--apply` to start that file detached. Otherwise, for local Docker,
  re-run with `--apply` to build and start the container. For AWS, the plan also shows
  a URL and `estimated monthly cost`. Re-run with `--target aws --apply`
  only after `connect aws`. `gcp` and `azure` are not targets. A compose
  file is started on this machine even when `--target aws` is passed.
  That includes the file written for `store: postgres`. It does not create
  a hosted database. `compose` still checks pins. Stop the stack with
  `docker compose -f <file> down` from the project.
- **`error: aws is not connected`.** Run `goldenpath connect aws`. Use an
  AWS CLI profile (`--profile NAME` after `aws sso login`) or export
  `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in the shell. The key is
  not copied. The home file stores the profile name, or the word `env`.
- **`--apply` failed.** For local Docker, the plan is valid and Docker
  returned non-zero. A name already in use is the container
  `goldenpath-<project>-<environment>`. Remove that container, or pick
  another environment, and run `--apply` again. For AWS, `--apply` also
  needs an App Runner access role:
  `goldenpath connect aws --access-role arn:aws:iam::ACCOUNT:role/NAME`.
  Do not put the key in the project. Auth is the AWS CLI profile or the
  environment.
- **MLflow refuses `file:./mlruns`.** Generated `tracking.py` sets
  `MLFLOW_ALLOW_FILE_STORE=true` when that variable is unset, then uses
  `MLFLOW_TRACKING_URI` or `file:./mlruns`. A separate MLflow command needs
  the same variable. The experiment name is the `project` field, not the
  directory name. Outside a git repo, `git_commit` is `unknown`. Install
  MLflow in the generated project, not in the goldenpath package.
- **CI on a generated project fails `goldenpath check`.** The action installs
  this repo and runs `check` on `path` (default `.`). Pin
  `The-Good-Neighbor/goldenpath@main` to a commit SHA before another repo
  depends on it. A policy file shipped in the project will fail the job
  when metadata does not satisfy it.

## Do not

- Do not put secrets, employer code, or real account ids in examples,
  templates, or commits. The public examples are `adam`, `CC-1042`, and
  `churn-model`. `targets onboard` may record a gcloud or az profile name.
  It does not connect those clouds and it does not deploy to them.
- Do not add a cloud SDK. Local deploy shells out to `docker`. AWS deploy
  shells out to the `aws` CLI and to `docker`. Do not copy keys into the
  repo or into `connections.yaml`.
- Do not treat `compose` or `upgrade` as a deploy. `compose` checks pins.
  `compose --write` writes a thin root and does not apply it. `upgrade
  --check` does not edit pins. Do not add an apply flag to upgrade.
- Do not publish the package, open a PyPI account, or create a release
  unless the user explicitly says to.
- Do not treat `docs/control-plane-design.md` as behavior. It is a design
  note. The CLI does not phone home.
