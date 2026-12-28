# goldenpath — Product Spec (v0.1, 2026-12-19)

> Working name **goldenpath** is a placeholder. Clean-room project: generic
> platform-engineering concepts only; no employer-internal code, schemas, or naming.

## Problem
ML/agent projects start ad hoc. Nobody tags resources (owner, project, cost
center) consistently unless forced, so months later finance/platform teams
cannot answer "what does this project cost, and who owns it?" Cost tools
downstream (CloudZero, Kubecost, Vantage, cloud-native cost explorers) are
only as good as the tags they ingest — and tags are usually an afterthought.

## The gap
The pieces exist; the combination doesn't:
- **Kedro / Cookiecutter Data Science** — project structure/templates. No
  required ownership/cost metadata, no tag propagation.
- **ZenML / MLflow** — pipeline orchestration, experiment tracking, registry.
  They record runs; they don't standardize how projects are launched or owned.
- **Backstage** — golden-path scaffolder + software catalog with owners.
  Powerful, but a heavy TypeScript platform a team must staff; overkill for
  ML/agent teams who just want a paved path.
- **CloudZero / Kubecost / Vantage** — cost allocation *after* resources
  exist. They suffer when tagging is messy or missing.

**goldenpath** is the lightweight, opinionated launcher upstream of all of
them: one command creates an ML/agent/data project with *required* metadata,
and that metadata is propagated into every system the project touches, so
cost and ownership data is clean from day one.

## MVP scope (v0.1, built)
1. `goldenpath init <name>` — scaffold from a built-in template
   (`ml-pipeline`, `agent`, `data-pipeline`, `eval`, `compare`, `train`). Omitted metadata defaults to
   owner from git config, cost center `personal`, environment `dev`, and
   template `agent`. An explicit blank or invalid value is rejected.
2. Generated project: README, `pyproject.toml`, src layout,
   `config/project.yaml` (single source of truth for metadata), MLflow
   tracking stub that tags every run from that file, Dockerfile with labels
   from metadata, GitHub Actions CI with metadata as env vars, `.gitignore`,
   smoke test.
3. `goldenpath validate [path]` — check `config/project.yaml` against schema.
4. `goldenpath tags [path] --format aws|mlflow|docker|k8s|all` — print the
   propagated tags in each dialect.

Out of scope for the first cut: a hosted control plane and a template
marketplace. Drift detection, local Docker deploy, and a dry-run AWS App
Runner deploy shipped as later tickets. GCP and Azure are not connected.
The README section "Ways to use it" is the map of this version. The main
path is scaffold, check, run, and status. A fit plan, deploy, the loopback
page, and compose are previews. The fit plan is advisory and the run stays
on this machine. This version does not schedule a run, copy a data file,
SSH to a homelab machine, filter printed lines, or rewrite an existing
`main.py`.

## Metadata schema
Single source of truth: `config/project.yaml` in each generated project.

| Field | Required | Rules |
|---|---|---|
| `name` | yes | lowercase slug `a-z0-9-_`, 2–63 chars |
| `owner` | yes | handle or email, no spaces |
| `project` | yes | lowercase slug (defaults to `name`) |
| `cost_center` | yes | alphanumeric + `._-`, no spaces |
| `environment` | yes | one of `sandbox dev test staging prod` |
| `template` | yes | one of `ml-pipeline agent data-pipeline eval compare train` |
| `description` | no | free text |
| `resources` | no | mapping. `init` writes `store: none` and `trigger: manual`. An omitted mapping is valid. `store` may be `directory`, `sqlite`, or `postgres`. `directory` and `sqlite` print `resource: volume goldenpath-<project>-<environment>-data` and mount it on the one container. `directory` prints `resource: file /data`. `sqlite` prints `resource: file /data/store.sqlite`, and `--apply` writes an empty `data/store.sqlite`. Those two do not add a container and do not start a database server. `postgres` prints `compose file: deploy/store.yaml`, `resource: container goldenpath-<project>-<environment> (app)`, `resource: container goldenpath-<project>-<environment>-postgres (postgres)`, and `docker compose -f deploy/store.yaml up -d`. `--apply` writes that file and starts it. The file has exactly two services. The postgres image is `postgres:16`, auth is trust, the postgres container has no host port and no password, and goldenpath does not run `psql` or a migration. `postgres` cannot be combined with `deploy_file`. `deploy --target aws` with this store still starts that local file and does not create a hosted database. `trigger` may be `manual` or `always_on`. `manual`, and an omitted trigger, is a `--rm` job. The template name does not decide that. `always_on` prints one `resource: port` line. The port is `8080` unless `resources.port` is set. `--apply` starts that one container detached, with `--publish`, `--restart unless-stopped`, and one `--health-cmd`. `port` is rejected unless the trigger is `always_on`. `status` prints whether that container is running. `stop` runs `docker stop` on that container only. `always_on` cannot be combined with `deploy_file`. A schedule unit is not in this version. `run` does not read the block. |
| `team` | no (planned) | slug; reserved for control-plane grouping |

Validation rejects blanks and invalid values at scaffold time — the whole
point is that unowned/untagged projects cannot be created through the tool.

## Tag propagation design
One metadata record → many dialects, all derived, never hand-edited:

| System | Format | Example |
|---|---|---|
| AWS/Azure/GCP tags | `goldenpath:<field>` keys | `goldenpath:cost-center=CC-1042` |
| MLflow run tags | same keys on every run | set in generated `tracking.py`. Each run also logs params `git_commit`, `template`, and `template_version`. |
| Docker/OCI labels | `goldenpath.<field>` | `LABEL goldenpath.owner="adam"` |
| Kubernetes labels | `goldenpath/<field>`, values sanitized to ≤63 chars | `goldenpath/environment: dev` |
| Prometheus labels | `goldenpath_<field>` | `goldenpath_cost_center=CC-1042` |
| CI env vars | `GOLDENPATH_<FIELD>` | in generated workflow |

Canonical keys: `name, project, owner, cost-center, environment, template,
managed-by=goldenpath`. Downstream cost tools group by `cost-center` /
`project`; ownership questions resolve via `owner`.

## CLI commands
```
goldenpath init <name> [--owner <h>] [--cost-center <cc>] [--environment <env>]
                       [--project <p>] [--template ml-pipeline|agent|data-pipeline|eval|compare|train]
                       [--description <d>] [--output <dir>] [--force]
                       # defaults: git owner, personal, dev, template agent.
                       # Prints one next-step line. No prompt.
goldenpath run [path] [--record] [--target <name>]
                           # run the generated entrypoint with GOLDENPATH_* set.
                           # --record saves stdout to records/stdout.txt and
                           # prints a diff. It does not use MLflow.
                           # --target prints the fit plan, then runs locally.
                           # It does not copy. An unknown name exits 2 first.
goldenpath ui [--root .] [--port 8765]
                           # local page; calls the same commands; loopback only
goldenpath validate [path]     # exit 0 valid, 1 invalid, 2 not found
goldenpath tags [path] [--format aws|mlflow|docker|k8s|prometheus|all]
                           # all stays the four dialects. prometheus is explicit.
goldenpath cost [path]     # Prometheus labels and a Grafana panel. Writes nothing.
                           # The panel groups SERIES by goldenpath_cost_center.
goldenpath catalog [path] [--write]
                           # print a Backstage Component. --write saves
                           # catalog-info.yaml and does not edit project.yaml.
                           # It does not call Backstage.
goldenpath report [path ...] [--policy FILE]
                           # one note per path. The first line is the path you passed,
                           # then identity fields, template_version and template_stamp
                           # only when the yaml already has them, then policy.
                           # policy is none, ok, or the rule error. Writes nothing.
                           # Does not search beyond the paths. Exit 1 keeps printing.
                           # Exit 2 is a missing path. A hosted registry is not this.
goldenpath doctor [path] [--fix]  # exit 0 clean, 1 drift, 2 missing or invalid
goldenpath check [path]        # validate, then doctor; non-zero if either fails
goldenpath connect aws [--profile NAME] [--region REGION] [--access-role ARN]
                           # saves a profile name or the word env outside the project
                           # and checks identity with a read-only call
goldenpath deploy [path] [--target local-docker|aws] [--apply]
                           # dry-run unless --apply. local-docker builds and runs.
                           # deploy_file points at a Docker Compose file.
                           # That dry-run prints the compose command and does not run it.
                           # --apply runs docker compose -f <file> up -d.
                           # store postgres writes deploy/store.yaml on --apply
                           # and runs docker compose -f deploy/store.yaml up -d.
                           # That file is the app plus one postgres container.
                           # trigger always_on detaches one container, publishes one port,
                           # and sets a restart policy and a health check.
                           # aws plans one App Runner service, a URL, and a monthly estimate.
goldenpath status [path]       # sidecar and hash. always_on also prints the container state.
goldenpath stop [path]         # docker stop of that always-on container only.
goldenpath targets [--file path]       # list the registry; default is examples/targets.yaml
goldenpath targets discover [--file path]
                           # probe this machine and merge it into targets.yaml
goldenpath doctor [path] --target <name>
                           # fit check and port plan; does not connect or copy
goldenpath compose [path]      # check goldenpath.yaml. Writes nothing.
                           # exit 0 valid, 1 invalid, 2 missing or not YAML
goldenpath compose [path] --write
                           # thin root infra/main.tf plus CI when the ci
                           # module is selected. Does not apply or copy bodies.
goldenpath upgrade --check [path]
                           # read-only pin bump report. Never edits or applies.
```
Omitted init fields use those defaults. There is no prompt. An explicit blank
or invalid value is rejected and nothing is written. `goldenpath run` executes
`python -m <package>.main` from the project with the metadata env vars set.
The default agent still exits 0 when MLflow is not installed.
`data-pipeline` does not. Its init line says MLflow has to be importable on
this interpreter before run, and a missing import prints that same next step
instead of a traceback. `ml-pipeline` reads an optional `entry` command from
`config/project.yaml`, runs it without a shell, and writes the captured
stdout and stderr back. Only a bare `python` or `python3` is rewritten to
this interpreter. A path is run as given.
No `entry` prints `entry: not set` and exits 0. It does not log a dummy
metric and it does not require MLflow. `entry` must be a command string when
it is set. Optional `entry_cwd` is the command's working directory. A
relative path is relative to the project. An absolute path is used as given.
With no `entry_cwd`, the command runs in the project directory. `entry_cwd`
must be a directory path when it is set. `check` does not look for that
directory. A missing directory fails when the command runs.
Optional `entry_file` must be `config/entry.local`. That file is the command
string. Generated projects ignore it. `config/project.yaml` only points at
it. Set `entry` or `entry_file`, not both. `check` does not require the file
to exist. `run` exits 2 when it is missing or empty, and does not start the
entrypoint.
`stdout_record: true`, or `goldenpath run --record`, writes the entrypoint's
stdout to `records/stdout.txt` and prints a diff against the previous file.
The first run prints `record: wrote records/stdout.txt`. The same bytes print
`record: unchanged` and are not rewritten. A change prints
`record: changed records/stdout.txt` and a unified diff. The file is only
stdout. Generated projects ignore `records/`. Remove that gitignore line to
commit the file. A zero exit with no stdout prints
`record: empty records/stdout.txt` and exits 1. A non-zero exit does not
write or replace `records/stdout.txt` and prints no record-change line.
The same recorded runs save stderr to `records/stderr.txt`. That file is
not diffed and is not stored inside the stdout record. After the stdout
decision, the run writes `records/status.txt` with the verdict, exit code,
time, a hash of the stdout file, and the owner, project, cost center, and
environment. A non-zero exit does not change those baseline fields. It
records the time, the exit code, and that the baseline was kept. An
unchanged run may refresh the time. `goldenpath status` prints the project
name, that sidecar, and whether the hash matches. It does not start the
entrypoint, write a file, or walk from the home directory. A missing
sidecar is said and the command exits 0. A hash mismatch exits 1.
`check` does not fail when no stdout record exists. When
`records/stdout.txt` and the sidecar both exist, `check` exits 1 if the
hash does not match, or if the sidecar's owner, project, cost center, or
environment differs from `config/project.yaml`. `check` still does not
run the command or rewrite files. `record: wrote`,
`record: unchanged`, and `record: changed` go to stderr, as the empty line
does, so a script that does not end with a newline does not glue the status
to its last line. The hash compare above is the only time `check` reads
`records/stdout.txt`. When `entry`,
`entry_file`, or `stdout_record` is set, `check` reads `main.py` and exits 1
if that file still logs `accuracy=1.0` or captures a command without writing
the output back. It does not rewrite `main.py`. Without those fields, run is
unchanged. `check` does not rewrite the entrypoint. `doctor` does not edit
`main.py`. This does not import or install MLflow.
`--target`, or `compute_target`, prints the fit plan before the entrypoint.
The plan is not part of `records/stdout.txt`. An unknown name exits 2 and
the entrypoint does not start. A fit error does not stop the local run.
`device_class: cpu` is printed on that local run even when no target is
named: `device_class: cpu`, `gpu_used: false`, and `This cpu job runs on
this machine.` A CPU job is not described as a GPU run. Those lines are not
part of the stdout record. They do not stop the run and they do not copy.
A named GPU target still prints that its GPU stays idle.

## Template format
Templates are directories discovered from the repo `templates/` folder and
from `~/.config/goldenpath/templates/` (the user directory overrides the same
name). Each directory has a `template.yaml` manifest — name, description,
variables with defaults, and a files list — plus template files that use
`{{variable}}` placeholders. `config/project.yaml` is still written with
PyYAML from the metadata mapping so quoting stays exact. Built-ins:
`ml-pipeline`, `agent`, `data-pipeline`, `eval`, `compare`, and `train`. `eval` scores
`evals/answers.yaml` against `evals/golden.yaml` and prints a pass or fail
line per case. `evals/judge.txt` is the prompt. The scorer does not call a
model. `tracking.py` can log the counts when the project has MLflow.
goldenpath does not call that hook and does not depend on MLflow. The
example-org pack does not allow `eval`. `compare` pairs lines in
`fixtures/answers.txt` with `fixtures/golden.txt` and prints `data_id`,
`metric`, `value`, and `count`. A mismatch still exits 0. `fixtures/prompt.txt`
is not read. The command does not call a model. The example-org pack does
not allow `compare`. `train` reads `fixtures/sample-v1.yaml` and prints
`dataset_id`, `device_class`, `metric`, and `value`. `value` is the residual
of the line fit to the shipped rows, and `artifacts/fit.txt` holds the
intercept and slope. When `device_class` is omitted the line is `cpu`. It
does not look at a GPU and it does not call a remote model.
`tracking.log_fit` can log the intercept, slope, and residual when the
project has MLflow. goldenpath does not call that hook and does not depend
on MLflow. The
example-org pack does not allow `train`. A new directory is usable without
changing the CLI. This is the community-contribution surface.

## Org policy
Optional. Discovered from `--policy`, `GOLDENPATH_POLICY`, or
`./goldenpath-policy.yaml` (and, for `validate`, the project directory).
`init` and `validate` enforce it. A violation names the rule
(`required_fields`, `environments`, `templates`, `cost_center_allow`,
`project_allow`). No policy file means the v0.1 checks only. Example:
`examples/org-policy.yaml`.

## Open-core split
- **Free, Apache-2.0:** CLI, templates, schema, validators, tag propagation,
  local generation. Adoption engine; also the author's daily tool.
- **Paid hosted control plane (later):** org-wide project registry, policy
  enforcement (block deploys missing required tags), SSO/RBAC, audit log,
  template versioning + drift detection across repos, cost-dashboard
  integrations (CloudZero/AWS Cost Explorer), approval workflows.

## Business model sketch
Platform-team pricing, not per-seat: base fee + per active project/agent, or
tiers by cloud spend under management. Reference points: FinOps tools
downstream already command real money (enterprise cost platforms start in the
tens of thousands/yr; Kubernetes cost tools ~hundreds/mo). goldenpath sells
"your cost/ownership data is clean from day one" upstream of them. A services
wedge (paid golden-path implementation) is the likely first revenue.
Caveat: the paid layer only has a buyer once *teams* adopt the free layer.

## Roadmap
1. **MVP (done, v0.1):** local CLI, 3 templates, schema, tags, tests.
2. **Harden:** external template format (done), local Docker and one AWS
   App Runner target (done). Terraform is `compose` / `compose --write` /
   `upgrade --check` only. It does not apply. The page set is markdown
   under `docs/`. It is not a published website.
3. **Publish:** rename if needed, GitHub repo, PyPI, launch post. The
   GitHub repo exists. PyPI is not the default. A launch post is not in
   this repo.
4. **Team adoption:** `examples/packs/example-org` is a policy pack and a
   list of template names. It is not a copy of the templates. `catalog`
   already prints a Component. An MLflow server and CloudZero are not
   commands. Five to ten teams using the tool is backlog in
   `GROK_PROMPTS.md`. It is not a command and it does not stop the next
   change. `eval`, `compare`, and `train` are built-ins the example pack does not allow.
5. **Control plane:** hosted registry/policy/audit — the paid tier. Do not
   build it until a team pays for the weekly list.

## Open questions for the owner
1. **Name:** keep "goldenpath" or pick something ownable/trademarkable?
2. **First template priority:** which of ml-pipeline / agent / data-pipeline
   gets depth first (it's the demo and the daily driver)?
3. **First deploy target (decided 2026-12-19):** `local-docker`. Dry-run is the default. Cloud accounts stay behind a later `connect` command. No credentials are stored.
4. **MLflow (decided 2026-12-19):** local file store `file:./mlruns` is the default. `MLFLOW_TRACKING_URI` overrides it. No shared server is assumed. MLflow 3 refuses that file store unless `MLFLOW_ALLOW_FILE_STORE` is set; generated `tracking.py` sets it when the variable is unset.
5. Publish under personal GitHub or a new org (affects future open-core)?

## Definition of done (v0.1)
CLI installs/runs locally, init/validate/tags work end-to-end, invalid
metadata is rejected, tests pass. Verified 2026-12-19 (see README).

## Addendum (2026-12-19): homelab compute targets

The first user runs a heterogeneous home lab, and the architecture must treat
"deploy target" as a first-class, pluggable concept — not cloud-only:

- **Mac Studio M1** (2TB, 64GB unified memory): primary dev/build host; Grok
  build + Hermes agent run here.
- **DGX Spark**: LLM inference host (Qwen 27B-class model); agent workflows
  call it as a model endpoint.
- **Windows RTX 4070 machine**: CUDA training / GPU tests.
- **Mac mini**: always-on backend services.
- **2x Raspberry Pi**: one runs daily n8n-style workflows, some with AI-agent
  steps that ping the DGX Spark; the other is spare/edge.

Design consequences:
1. **Target registry** (`targets.yaml`, user-level, not per-project): named
   targets with type (`local-mac`, `dgx`, `windows-gpu`, `pi`, `cloud-aws`, ...),
   host/endpoint, capabilities (gpu, unified_memory_gb, arch), and labels.
   Projects declare `compute_target` and `needs` in `config/project.yaml`.
   Both are optional. When present they are validated. `goldenpath targets`
   lists the registry. `goldenpath doctor --target` checks fit and prints
   the port plan. It does not connect, copy data, or deploy. Example fleet:
   `examples/targets.yaml`. `goldenpath targets discover` probes this machine
   (OS, arch, RAM, and `nvidia-smi` or `system_profiler` when present) and
   merges that one entry into the user registry. It does not contact other hosts.
   `goldenpath targets onboard` also reads SSH aliases and cloud profile
   names, and an optional `--describe` sentence. It prints a table and writes
   only with `--yes`. A failed probe is stored as unverified. It does not
   block `init`, and it does not store keys, account ids, or addresses.
2. **Capability-based placement**: templates declare needs (e.g.
   `needs: [cuda]`, `min_memory_gb: 32`, `model_endpoint: true`); the CLI
   reports when the chosen target cannot satisfy a need the job actually
   has. A job that does not need CUDA still ports onto a GPU box. See
   Addendum 4.
3. **Model endpoints as resources**: LLM endpoints (DGX Spark today, cloud
   APIs tomorrow) get the same metadata/tags as any resource, so agent cost
   and usage attribute to project/owner/cost_center. Local inference cost is
   tracked as compute-hours/power estimate, not dollars-per-token.
4. **Remote execution**: deploy/run over SSH or agent runner on the target;
   MLflow tracking server can live on the Mac mini (always-on) so runs from
   every machine land in one registry.
5. **Scheduling**: daily workflows (Pi) are a template type with cron/systemd
   units generated with metadata labels.
6. **Open-core angle**: homelab/small-team heterogeneous targets are a wedge
   Backstage and cloud-only tools ignore; the paid control plane later adds
   fleet registry, placement policy, and usage/cost rollups across targets.

## Addendum 2 (2026-12-19): product principles — anyone, any compute, minutes to running

Stated by the founder: flexibility for ANY compute environment, ruthlessly
developer-friendly, no technical fluff, flexible UI, projects invocable
almost immediately out of the box, and a path to production by simply
connecting a cloud account / cloud credentials to the scaffold.

Principles:
1. **Time-to-first-run is the metric.** `goldenpath init` + `goldenpath run`
   must work with zero config on a laptop; every required field has a sane
   default or is asked once and remembered. Metadata governance happens
   invisibly — defaults pre-filled, never a form-filling exercise.
2. **Any compute is a target.** Laptop, homelab fleet (Mac Studio, DGX Spark,
   RTX box, Pis), a single VPS, or cloud — same project, same commands.
   Target auto-discovery (`goldenpath targets discover`) probes local
   hardware. `goldenpath targets onboard` adds SSH aliases, cloud profile
   names, and an optional sentence, then writes only with `--yes`.
3. **Flexible UI, CLI-first.** CLI is the core; a local web UI
   (`goldenpath ui`) mirrors it for project creation, target management,
   runs, and cost views. Same API underneath; UI never required.
4. **Connect cloud, push to prod.** `goldenpath connect aws|gcp|azure` walks
   through credential connection (OIDC/SSO preferred, keys stored in OS
   keychain / cloud secret manager, never in the repo), then
   `goldenpath deploy --target cloud` promotes the exact project that ran
   locally — same tags, same metadata, now with real cloud cost attribution.
5. **Progressive disclosure.** Beginner path shows three commands
   (init/run/deploy). Power features (policy packs, custom templates,
   capability constraints) exist but never block the first run.
6. **No fluff.** Docs and UI copy in plain language; every screen answers
   "what do I do next" in one line.

Roadmap impact: UI and `connect`/`deploy` move up — they are the product,
not polish. Ticket order in GROK_PROMPTS.md gets a corresponding addendum.

AWS is the first provider implemented. `goldenpath connect aws` stores a
profile name or the word `env` in `~/.config/goldenpath/connections.yaml`
and checks identity with `aws sts get-caller-identity`. It does not copy
the key and it does not write into the project. `goldenpath deploy --target aws`
is a dry-run unless `--apply`. The plan tags one App Runner service and
prints a URL and a monthly estimate. GCP and Azure are not connected.

## Addendum 3 (2026-12-19): modular composition — recipes, modules, environment profiles

The shipped behavior is the paragraph at the end of this section. The
bullets under it are the shape. They are not extra commands. In particular,
`upgrade` does not bump a pin, and no command runs Terraform.

Generic pattern (clean-room): a production deploy is composed, not monolithic.

- **Modules** = versioned, reusable building blocks with a declared interface:
  inputs, outputs, required metadata/tags, capabilities, cost drivers.
  Examples: container service (ECS/Fargate-style), load balancer, CI pipeline,
  scheduled job, model endpoint, database, VPC/networking, observability.
  Each module ships its own infra code (e.g. Terraform) as a versioned unit —
  users never copy-paste .tf files; the generated project contains a thin
  root that *references* pinned module versions.
- **Recipes** = opinionated bundles of modules for a use case ("agent service",
  "ML pipeline", "daily workflow"). A recipe is the pick-and-choose menu:
  take the whole recipe, or take only the CI module, only the infra modules.
- **Environment profiles** = named account/placement maps (dev/uat/prod ->
  cloud account, region, network, security defaults). Connecting a cloud
  account registers it into a profile; deploy resolves profile -> account,
  so security/networking defaults are inherited, not re-asked per project.
- **Composition file** (`goldenpath.yaml`): declares recipe/modules chosen,
  module versions, metadata, target/profile per environment. The CLI
  validates compatibility (module A needs networking module B), generates
  the thin infra root + CI, and stamps tags through every module.
- **Upgrades**: module versions are pinned; `goldenpath upgrade` shows diffs
  and bumps pins — standardization survives over time instead of forking
  at scaffold time. This is the key difference from cookiecutter-style
  one-shot generation.
- **Multi-container / sidecars**: a service module can declare sidecar
  containers (proxy, VPN client, log shipper) as sub-modules with their own
  tags and resource limits.

Shipped: `goldenpath compose [path]` reads `goldenpath.yaml` and checks
pinned versions, required inputs, metadata, module `requires`, and
environment profiles. It does not generate Terraform and it does not
deploy. A project does not need this file for `init` or `run`.
Fixtures: modules `ci-pipeline` and `container-service`, recipe
`agent-service`, example `examples/goldenpath.yaml`. The manifest `engine`
field defaults to `terraform`. No other engine is accepted.
`goldenpath compose --write` writes `infra/main.tf`. Each module is a
`source` and a `version` pin, plus the ownership tags. The file does not
contain module bodies, provider blocks, or resource blocks. When the
composition includes a module with capability `ci`, it also writes
`.github/workflows/ci.yml` with the metadata env. `goldenpath upgrade
--check` prints a diff when a module manifest is not the pin. Neither
command runs Terraform or changes a cloud resource. A project still does
not need `goldenpath.yaml` for `init` or `run`.

## Addendum 4 (2026-12-19): porting a job

Changing the target is how an experiment moves. The harness does the move.
It does not block the move because the destination is a different kind of machine.

Two fields sit on the job, next to `compute_target`:

1. **Device class.** `cpu`, `cuda`, or `model_endpoint`. This records what the
   job uses. A CPU job is allowed on a GPU box. The port runs it there and
   records that the GPU was not used. A CUDA job runs on a target that has a
   GPU. A model endpoint runs on a target that can hold `weights_gb`.
   Discrete cards publish `capabilities.gpu_memory_gb`. A unified-memory
   host publishes `capabilities.unified_memory_gb`, and that number is the
   budget when `gpu_memory_gb` is absent.
2. **Data binding.** Named inputs with a host and a path (`equities_lake` on
   `local-mac`). `goldenpath doctor --target <name>` prints each binding
   that would be synced and whether the job starts. This version does not
   copy files or open a connection. The printed plan is the port.
   `goldenpath run` prints that plan when `compute_target` or `--target` is
   set, then runs on this machine. It does not copy the binding and it does
   not refuse to run. `doctor --target` remains the fit check that returns 1.

Fit is reported per target, not as a ban on porting:

- A CPU correlation bound to a lake on the dev machine ports to the RTX 4070
  by syncing the lake and running there. The 4070 stays idle unless the
  device class is `cuda`.
- A model endpoint whose weight file is larger than the target GPU does not
  start on that target. The message names both sizes. The same job starts
  on a target that fits, or with a smaller checkpoint.
- A CUDA job aimed at a machine with no GPU does not start there. The message
  says to pick a target with a GPU, or to set the device class to `cpu`.

The agent runner's wall clock is not a compute target. A 180-second tool kill
on the dev machine is fixed by the runner timeout or a faster job. Porting
does not raise that clock.

## Decisions log
- 2026-12-19: Terraform-only engine at launch; pluggable IaC later for
  flexibility. Module manifest carries an `engine` field from day one
  (default `terraform`) and the CLI talks to an engine-adapter interface
  (plan/apply/destroy/outputs/state), but only the Terraform adapter is
  implemented until a second engine is demanded by real users. Prefer
  OpenTofu compatibility in generated code where free to do so.
- 2026-12-19: No public registry at launch. Modules are git repos with a
  manifest; official recipes/modules are designed and curated first-party.
  Registry opens later, likely as private registry for paying/enterprise
  customers (their internal standards), public registry only if adoption
  demands it.
- 2026-12-19: State hybrid approved: free tier state in user's cloud account
  (auto-configured backend); paid tier managed state + remote runs + policy.
  Competitor research in COMPETITORS.md: Humanitec/Kratix/Cycloid/IDPs and
  HCP/Spacelift/env0/Scalr occupy adjacent space; differentiation is
  ML/agent recipes + cost metadata + any-compute/homelab + no platform team.
- 2026-12-19: Q4 decided — recipes for the most common agent/data/ML
  workflow shapes, abstracted into 10 primitives (trigger, identity/secrets,
  inputs, compute, state, outputs, guardrails, observability, placement,
  lifecycle). See RECIPES.md. First recipes: agent-service, data-pipeline,
  ml-training, daily-workflow, rag-ingestion.
- 2026-12-19: Q5 drift — generated code is the user's to own; CLI warns on
  drift from pinned modules/metadata (doctor), never blocks or reverts.
  Enforcement is a paid managed-service feature, not a free-tier lock.
