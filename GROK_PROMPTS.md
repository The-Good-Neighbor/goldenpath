# GROK_PROMPTS.md — Build tickets for goldenpath

Copy-paste prompts for building/extending goldenpath with Grok (or any AI
coding assistant), one ticket per session.

## Workflow (read first)
1. **One ticket at a time**, in order — they're sequenced by dependency.
2. Paste the **Master Context Prompt** at the start of every fresh session,
   then paste the ticket prompt.
3. After each ticket: **review the diff yourself**, run the tests
   (`python3 -m unittest discover -s tests -v`), try the CLI by hand, then
   **commit** before starting the next ticket. Never stack two tickets in one
   unreviewed diff.
4. If Grok drifts (renames things, adds frameworks, skips tests), stop and
   re-paste the master context with: "Re-read the constraints and redo only
   this ticket."
5. Tickets 1–3 verify/harden what already exists (v0.1 scaffold). Tickets 4+
   extend it. Skip any ticket whose outcome you don't want yet.

---

## Master Context Prompt (paste first, every session)

```
You are helping me build "goldenpath" (placeholder name), an open-core
developer tool. Read SPEC.md and README.md in this repo before writing code.

VISION: A lightweight, opinionated CLI that launches ML / agent /
data-pipeline projects on a "golden path". One command scaffolds a
production-shaped project with REQUIRED metadata (name, owner, project,
cost_center, environment, template) stored in config/project.yaml, and that
metadata is propagated as tags into cloud resources, MLflow runs, Docker
labels, Kubernetes labels, and CI env vars — so cost dashboards
(CloudZero-style) and ownership questions work from day one.

POSITIONING: Kedro/Cookiecutter = structure only. ZenML/MLflow = run
tracking. Backstage = heavy platform. CloudZero/Kubecost = downstream cost
allocation that breaks when tags are messy. We are the lightweight launcher
upstream that makes clean tags unavoidable.

OPEN-CORE MODEL: Free Apache-2.0 core = CLI, templates, schema, validators,
tag propagation, local generation. Paid later = hosted control plane (org
registry, policy enforcement, SSO/RBAC, audit, template drift detection,
cost integrations). Never put core scaffolding/validation behind a paywall
or a network call; the CLI must work fully offline.

CLEAN-ROOM CONSTRAINT (hard rule): This is an original, clean-room project.
Use only generic platform-engineering concepts. Do not copy, reference, or
imitate any employer-internal code, schemas, template names, or naming
conventions. If I paste anything that looks employer-internal, stop and flag
it instead of using it.

ARCHITECTURE (current): Python 3.11+, stdlib + PyYAML only in the core.
Package `goldenpath/` with schema.py (validation), tags.py (tag dialects:
aws/mlflow/docker/k8s), generate.py (embedded templates), cli.py
(argparse: init / validate / tags). Tests in tests/ using unittest.
config/project.yaml in each generated project is the single source of truth
for metadata; everything else is derived from it, never hand-edited.

CONVENTIONS:
- Small, reviewable diffs. One ticket per session. No drive-by refactors.
- No new dependencies without asking me first and justifying it.
- Every behavior change ships with a test. Tests must pass before you
  declare a ticket done; show me the test output.
- Reject blank/invalid metadata loudly (nonzero exit, clear message).
  Never guess or silently default owner/cost_center/environment.
- Keep the CLI offline and deterministic. No telemetry, no network calls.
- Match existing code style; prefer stdlib; type hints where they help.

DEFINITION OF DONE (per ticket): acceptance criteria met, tests added and
passing (output shown), README/SPEC updated if behavior changed, and a short
summary of files changed + how to try it manually.
```

---

## Ticket 1 — Verify and harden the v0.1 scaffold
**Goal:** Confirm the existing CLI actually works; fix rough edges.
**Context to include:** Master prompt + `SPEC.md`.
**Files it should touch:** `goldenpath/*.py`, `tests/test_goldenpath.py` (fixes only).
**Verify before moving on:** all tests pass; manual init/validate/tags run works; invalid metadata exits nonzero.

```
Ticket 1: Audit the existing v0.1 scaffold against SPEC.md. Run the test
suite and the CLI end-to-end (init a sample ml-pipeline project in /tmp,
validate it, print tags in all four formats). List every discrepancy between
SPEC.md and actual behavior, then fix them with the smallest possible diffs.
Add tests for anything you fix that wasn't covered. Do not add features.
Show me: test output, the sample project tree, and your discrepancy list.
Acceptance: tests pass; init rejects blank owner/cost_center and invalid
environment/template; generated Dockerfile labels and config/project.yaml
match the metadata given.
```

## Ticket 2 — External template format
**Goal:** Move templates out of `generate.py` into directories with a manifest, so new golden paths don't require forking the CLI.
**Context to include:** Master prompt + Ticket 1 outcome.
**Files it should touch:** new `templates/<name>/template.yaml` + template files, `goldenpath/generate.py`, `goldenpath/cli.py`, tests.
**Verify:** the three built-in templates produce byte-identical output to v0.1 (diff a generated project before/after).

```
Ticket 2: Refactor embedded templates into external template directories.
Design: templates/<template-name>/template.yaml manifest (name, description,
variables with defaults, files list) plus template files using {{variable}}
placeholders for metadata fields. The CLI discovers templates from the
repo's templates/ dir and optionally ~/.config/goldenpath/templates/.
Migrate ml-pipeline, agent, and data-pipeline. Generated output must be
identical to current v0.1 output for the same inputs — prove it with a diff
in your summary. Add tests: template discovery, placeholder rendering,
unknown template error, manifest validation. No new dependencies; implement
placeholder substitution with stdlib string handling.
Acceptance: tests pass; `goldenpath init --help` lists discovered templates;
dropping a new template dir in makes it usable without code changes.
```

## Ticket 3 — `goldenpath doctor` + richer validation
**Goal:** Catch metadata drift in existing projects (Dockerfile labels / CI env out of sync with project.yaml).
**Context to include:** Master prompt.
**Files it should touch:** `goldenpath/cli.py`, new `goldenpath/doctor.py`, tests, README.
**Verify:** hand-edit a generated project's Dockerfile label → doctor flags it; fix → doctor passes.

```
Ticket 3: Add `goldenpath doctor [path]`. It loads config/project.yaml,
validates it against the schema, then checks derived artifacts for drift:
Dockerfile LABELs, CI workflow env vars, and README metadata block must match
the tags derived from project.yaml. Report each drift as
file / expected / found, exit 1 if any, 0 if clean, 2 if project.yaml is
missing/invalid. Add a --fix flag that rewrites the derived artifacts from
project.yaml (never edits project.yaml itself). Tests: clean project passes,
tampered label is caught, --fix repairs it, missing file errors clearly.
Acceptance: tests pass; doctor on a fresh init exits 0.
```

## Ticket 4 — MLflow integration depth
**Goal:** Make generated projects genuinely MLflow-native, not a stub.
**Context to include:** Master prompt. Note: MLflow is a dependency of *generated projects*, not of the goldenpath core.
**Files it should touch:** template files (tracking.py, main.py per template), SPEC.md, tests.
**Verify:** generate a project, run its main.py with a local file-store MLflow, confirm the run carries all goldenpath:* tags.

```
Ticket 4: Deepen the generated MLflow integration. In templates, tracking.py
should: resolve tracking URI from env with a sane local default, set/create
the experiment named after `project`, tag every run with all goldenpath:*
metadata, and log git commit + template name/version as params. main.py for
ml-pipeline logs a dummy metric end-to-end; agent template logs an
input/output example; data-pipeline logs row counts. Keep goldenpath core
free of an mlflow dependency. Add a test that renders the template and
asserts the tag keys present in tracking.py match tags.py output exactly.
Acceptance: tests pass; manual run of a generated project creates an MLflow
run with all six goldenpath:* tags (show me the tag list).
```

## Ticket 5 — CI validation action (policy without a server)
**Goal:** A reusable GitHub Action / pre-commit hook that fails PRs when metadata is missing or drifted — the free-tier taste of the paid policy engine.
**Context to include:** Master prompt.
**Files it should touch:** new `action.yml` (or `.github/actions/validate/`), `.pre-commit-hooks.yaml`, README, tests if applicable.
**Verify:** action runs `goldenpath validate` + `doctor` and fails on a deliberately broken fixture.

```
Ticket 5: Ship enforcement that runs in CI, no server required.
1) A composite GitHub Action (action.yml at repo root) that installs
goldenpath and runs `goldenpath validate` and `goldenpath doctor` on a
configurable path, failing the job on any error with readable output.
2) A .pre-commit-hooks.yaml exposing the same checks as a pre-commit hook.
3) Update generated projects' ci.yml template to use the action.
Document usage in README with a copy-paste snippet. Keep everything offline
apart from the action's own pip install.
Acceptance: action YAML is valid; a broken-metadata fixture fails; a clean
generated project passes; README snippet is accurate.
```

## Ticket 6 — `goldenpath deploy` (first cloud target)
**Goal:** First deploy path that stamps tags on real resources. **Decide the cloud first** (AWS/GCP/Azure/local-Docker) and tell Grok which.
**Context to include:** Master prompt + your cloud choice + any account constraints. No credentials in prompts, ever — env/CLI auth only.
**Files it should touch:** new `goldenpath/deploy.py`, `cli.py`, templates, SPEC.md, tests (mocked cloud calls).
**Verify:** dry-run prints exactly what would be created, with tags; tests mock the cloud SDK/CLI — no real resources created in tests.

```
Ticket 6: Add `goldenpath deploy [path] --target <CHOSEN_CLOUD> --dry-run`
first, real deploy second. Deploy must: validate metadata (refuse if
invalid), build/tag the Docker image with goldenpath.* labels, and create
the minimal runtime resource for the template type with ALL goldenpath:*
tags applied. --dry-run prints the full plan (resources + tags) and changes
nothing; it is the default if --apply is not passed. Auth via the cloud
CLI's existing credentials only; never prompt for or store secrets. Prefer
shelling out to the cloud CLI over adding an SDK dependency — justify if you
disagree. Tests mock all external calls and assert tags are present in every
create call.
Acceptance: tests pass; dry-run output shows every resource with its tags;
deploy refuses to run on invalid metadata.
```

## Ticket 7 — Org template/policy packs (pre-control-plane)
**Goal:** Let a team define its own required fields and allowed values (e.g. cost_center must match a list) via a shareable config — validates the paid-tier policy idea in the free core.
**Context to include:** Master prompt.
**Files it should touch:** `goldenpath/schema.py`, `cli.py`, new example `examples/org-policy.yaml`, tests, SPEC.md.
**Verify:** init with a cost_center outside the allowlist is rejected when a policy file is present; without one, v0.1 behavior is unchanged.

```
Ticket 7: Add optional org policy support. A policy YAML (discovered via
--policy flag, GOLDENPATH_POLICY env, or ./goldenpath-policy.yaml) can:
require extra fields, restrict environment/template values, and allowlist
cost_center / project patterns (regex). goldenpath init and validate enforce
it and name the policy rule in error messages. Ship examples/org-policy.yaml
and document it in SPEC.md. No policy file = exactly current behavior
(prove with existing tests passing unchanged).
Acceptance: tests cover allowlist pass/fail, extra required field, and
no-policy regression; error messages cite the violated rule.
```

## Ticket 8 — Publish readiness
**Goal:** Everything needed to open-source it (do not actually publish without my explicit go-ahead).
**Context to include:** Master prompt + final name decision.
**Files it should touch:** `pyproject.toml`, `LICENSE` (full Apache-2.0 text), `CONTRIBUTING.md`, `CHANGELOG.md`, README badges/quickstart polish, `.github/workflows/` for this repo.
**Verify:** `pip install .` in a clean venv works; `goldenpath --help` is clean; sdist/wheel build succeeds.

```
Ticket 8: Prepare for public release but do NOT publish, push, or create
any accounts. Replace LICENSE with the full Apache-2.0 text. Add
CONTRIBUTING.md (dev setup, test command, template contribution guide,
clean-room note), CHANGELOG.md starting at 0.1.0, and CI for this repo
(tests on push/PR, Python 3.11/3.12). Polish pyproject metadata (authors,
urls as placeholders I fill in, classifiers). Verify a clean-venv install
and a wheel build; show me both outputs and a final pre-publish checklist
of things only I can do (name/trademark check, GitHub org, PyPI account).
Acceptance: tests + build pass; checklist is explicit about manual steps.
```

## Ticket 9 — Control-plane spike (only after team adoption)
**Goal:** Design doc only — no code. Validate the paid tier before building it.
**Context to include:** Master prompt + whatever adoption feedback exists by then.
**Files it should touch:** new `docs/control-plane-design.md` only.
**Verify:** design answers registry data model, policy enforcement point, auth, pricing unit, and what stays free forever.

```
Ticket 9 (design only, no code): Write docs/control-plane-design.md for the
paid hosted tier: project registry data model (derived from
config/project.yaml), how policy enforcement hooks into CI/deploy, SSO/RBAC
approach, audit log requirements, template versioning + drift detection
across repos, cost-dashboard integrations, pricing unit options (per active
project vs % of cloud spend) with pros/cons, and an explicit list of what
remains free forever. Flag the top 3 risks and the cheapest experiment to
test willingness to pay. Keep it under 4 pages.
Acceptance: doc exists, decisions are framed as options with a
recommendation, no code changes.
```

---

## Parking lot (future tickets, not yet sequenced)
- CloudZero is not a command. `goldenpath cost` prints Prometheus labels and a Grafana panel. It does not query Prometheus and it does not read a billing export.
- `goldenpath catalog` prints a Backstage Component and can write `catalog-info.yaml`. It does not call Backstage.
- `goldenpath report` prints one note per named path. The first line is the path you passed, then the identity fields and the policy rule when one fails. It does not scan for projects, write a file, or phone home. A hosted registry is still not a command.
- `init` writes `template_stamp`, a sha256 of the template files it copied. `report` prints it only when the yaml already has the key. A blessed-hash comparison on a hosted view is still not a command.
- The docs pages are markdown under `docs/`. They are not a published website. `examples/packs/example-org` is the policy pack. `prod-only.yaml` changes only `environments` to `prod`. The pack has no `template.yaml`.
- Template update/drift for an already generated `main.py` is not a command. `doctor --fix` rewrites only Dockerfile labels, the CI env block, and the README header. `upgrade --check` reports Terraform pin bumps and edits nothing.
- Five to ten teams running `goldenpath report` is backlog. It is not a command. The example pack and a two-org fixture are not those teams. This does not block the next ticket, and it is not a reason to build the hosted registry.
- `init --template eval` writes a local scorer, a golden file, a judge prompt, and an MLflow hook the person runs later. The package does not depend on MLflow and does not call a model. The example-org pack does not allow `eval`.
- `init --template compare` prints `data_id`, `metric`, `value`, and `count` from shipped line fixtures. A mismatch still exits 0. `--record` stores that stdout. The package does not call a model. The example-org pack does not allow `compare`.
- `init --template train` fits the shipped rows, writes `artifacts/fit.txt`, and prints `dataset_id`, `device_class`, `metric`, and `value`. `value` is the residual. Omitted `device_class` prints `cpu`. It does not look at a GPU and it does not call a remote model. `tracking.log_fit` logs the intercept, slope, and residual when the project has MLflow. goldenpath does not call that hook and does not depend on MLflow. The example-org pack does not allow `train`.
- Multi-container deploy is the optional `deploy_file` key. It is shipped. `goldenpath compose` still only checks Terraform pins and can write a thin root. It does not apply. No scheduler, no remote host, and no `terraform apply`.
- `init` writes `resources.store: none` and `resources.trigger: manual`. An omitted block is valid. `store: directory` is one named volume mounted at `/data` on the one local container. `store: sqlite` is that same volume plus an empty `data/store.sqlite` mounted at `/data/store.sqlite`. `store: postgres` writes `deploy/store.yaml` on `--apply` and starts the app plus one Postgres container with `docker compose -f deploy/store.yaml up -d`. It does not run `psql`. `trigger: always_on` detaches one container, publishes one port, and sets a restart policy and a health check. `status` reports that container. `stop` stops that container only. A schedule unit is not in this version.

## Addendum ticket (insert after Ticket 1): homelab target registry

Context: the first user's compute is a home lab — Mac Studio M1 (2TB/64GB,
primary build host, Grok + Hermes agent), DGX Spark (Qwen 27B-class inference
endpoint), Windows RTX 4070 (CUDA training/tests), Mac mini (always-on
backend), 2x Raspberry Pi (one runs daily workflows, some agent steps ping
the DGX). See SPEC.md addendum "homelab compute targets".

Prompt:
```
Implement the target registry from SPEC.md's homelab addendum.
- Add `targets.yaml` schema + loader: named targets with type, host/endpoint,
  capabilities (gpu, arch, memory_gb), labels. Ship an example file with
  mac-studio, dgx-spark, rtx4070, mac-mini, pi-1, pi-2 entries.
- Projects declare `compute_target` and `needs` in config/project.yaml;
  extend schema validation accordingly (both optional in v0.1, validated
  when present).
- Add `goldenpath targets` (list + capabilities) and
  `goldenpath doctor --target <name>` capability-fit check with clear errors.
- Tag propagation: include compute_target in aws/mlflow/docker/k8s tag output.
- Tests for registry loading, capability fit pass/fail, and tag output.
Acceptance: tests pass; `goldenpath targets` lists the example fleet;
a project needing cuda validates against rtx4070 and fails against pi-1
with a readable error. A cpu job with a data binding aimed at rtx4070 is a
port: sync the binding, then run. It must not fail because the job does not
use CUDA, and the plan records that the GPU stays idle. A model_endpoint
whose weights_gb exceeds capabilities.gpu_memory_gb does not start; the
message names both sizes, and a target that fits does start. That fit check
is not a ban on moving experiments. Do not implement actual remote deploy yet.
```

## Addendum tickets (product principles): zero-fluff UX, UI, connect-to-prod

Context: founder principles in SPEC.md Addendum 2 — any compute, minutes to
first run, flexible UI, connect cloud credentials to push to production.

Ticket A — zero-config first run:
```
Make `goldenpath init <name> && cd <name> && goldenpath run` work with no
flags and no prompts on a fresh machine: sensible defaults for
owner (git config), environment (dev), cost_center (personal), template
(agent). Add `goldenpath run` executing the generated project's entrypoint
with metadata env vars set. First-run must print one next-step line.
Tests: init+run in a temp dir with empty config succeeds.
```
Ticket B — target auto-discovery:
```
Add `goldenpath targets discover`: probe local machine (OS, arch, RAM, GPU
via nvidia-smi / system_profiler where available) and write/merge
targets.yaml. No manual YAML editing required for the common case.
Tests with mocked probe output.
```
Ticket C — local web UI:
```
Add `goldenpath ui`: a local web UI (stdlib http.server or FastAPI if
already a dep — prefer zero new deps) to list/create projects, view/edit
metadata, list targets, and trigger run/deploy. It must call the same core
functions as the CLI, not duplicate logic. Plain-language copy, one clear
next action per screen.
```
Ticket D — connect cloud + deploy:
```
Add `goldenpath connect aws` (first provider): guide credential connection,
store secrets in OS keychain or env reference — never in repo files; verify
with a read-only identity call. Add `goldenpath deploy --target aws` that
packages the project (container) with all metadata tags and deploys to a
single managed service, printing URL + estimated monthly cost. Dry-run mode
required. Tests mock the cloud client.
Acceptance for each: tests pass, README quickstart updated, no new required
config for the beginner path.
```

## Addendum tickets (modular composition)

Ticket E — module manifest + composition file:
```
Implement modules/recipes/environment-profiles per SPEC.md Addendum 3.
- Module manifest schema (module.yaml): name, version, inputs, outputs,
  required metadata, capabilities, cost drivers, infra path.
- goldenpath.yaml composition file: chosen recipe/modules + pinned versions,
  metadata, environment profiles (dev/uat/prod -> account/region/network).
- Validator: module compatibility + required inputs + metadata completeness,
  readable errors. Ship two example modules (ci-pipeline, container-service)
  and one recipe (agent-service) as fixtures.
Tests: valid composition passes; missing dependency and unpinned version fail.
```
Ticket F — thin-root generation + upgrade:
```
From a valid composition, generate a thin Terraform root referencing pinned
module versions (no copied .tf bodies), plus CI workflow from the ci module.
Add `goldenpath upgrade --check` reporting available module version bumps
with a diff summary; never auto-apply infra changes.
Tests: generated root contains version pins and metadata tags; upgrade check
is read-only.
```

Ticket G — compute onboarding (detect/describe/confirm/verify):
```
Implement ONBOARDING.md: deterministic detection (OS/arch/RAM/GPU, Docker,
localhost model endpoints, SSH hosts, cloud CLI profiles by name), optional
plain-English target description parsed via detected local model endpoint
or keyword fallback, confirmation table, non-blocking verification probes,
targets.yaml output. No bundled LLM download; no credential handling.
Tests: detection on fixtures; parser turns sample descriptions into targets;
unverified targets don't block init.
```

Ticket H — stdout record without MLflow:
```
goldenpath run can keep the lines a project already prints. Optional
stdout_record: true in config/project.yaml, or goldenpath run --record,
writes those lines to records/stdout.txt and prints a diff against the
previous file. It does not import or install MLflow. Without the field and
without --record, run is unchanged, including the agent first run.
check does not rewrite the entrypoint. doctor does not edit main.py.
Tests: a two-line fixture is recorded; a second run with one line changed
prints a diff; the agent first run does not write a record and does not
need MLflow.
```

Ticket I — optional device class and a data name:
```
A project may set device_class: cpu. That project must not set
needs: [cuda]. It may name a data binding (name, host, and path).
goldenpath run still executes on this machine. It does not sync the
binding and does not refuse to run when the file is absent. If the project
names compute_target, or run is given --target, run prints the existing
fit plan and then runs locally. A CPU job on a GPU target shows that the
GPU stays idle. That is not a failure.
Tests: cpu plus needs cuda fails validation and does not run; a cpu project
with a named binding runs locally when the path is missing; naming rtx4070
prints the idle-GPU plan and still runs.
```

Ticket J — the record and the entrypoint are the same result:
```
stdout_record saves whatever the entrypoint writes. A captured command is
not that stdout until main.py writes it back. An empty records/stdout.txt
after a zero exit is reported, and the run exits 1. check does not read
main.py, so check can still exit 0. The ml-pipeline template runs an
optional entry command from config/project.yaml and writes the captured
stdout back. It does not import MLflow first and it does not log a dummy
metric. No entry prints entry: not set. Generated projects ignore records/.
Removing that gitignore line is the opt-in to commit the file.
The command stays in the project file. The public repo does not contain it.
```

Ticket K — entry has a working directory, and a cpu job is not a gpu run:
```
Optional entry_cwd in config/project.yaml is the working directory for the
ml-pipeline entry command. A relative path is relative to the project. An
absolute path is used as given. No entry_cwd keeps the project directory.
entry_cwd must be a directory path when it is set. check does not look for
that directory. A missing directory fails when the command runs. The command
is still not a shell.
device_class: cpu is printed on the local run, including when no target is
named: device_class: cpu, gpu_used: false, and that this cpu job runs on
this machine. A cpu job is not described as a gpu run. Those lines are not
part of records/stdout.txt. They do not stop the run, do not copy, and do
not replace the fit plan. A cpu job aimed at a GPU target still prints that
the GPU stays idle. check still does not read main.py.
Tests: a command that imports a sibling fails from the project directory and
succeeds when entry_cwd is that directory; a non-string entry_cwd fails
validation; a cpu project with no target prints gpu_used: false and still
runs; that line is not in the record.
```

Ticket L — the command stays in a local file:
```
Optional entry_file in config/project.yaml must be config/entry.local.
That file is the command string. Generated projects ignore it, so the
command is not committed. project.yaml only points at the file. Set entry
or entry_file, not both. check does not require the file to exist. run
exits 2 when the file is missing or empty, and does not start the entrypoint.
record: wrote, record: unchanged, and record: changed go to stderr, as
record: empty already does. A script that does not end with a newline does
not glue the status onto its last line.
When entry, entry_file, or stdout_record is set, check reads main.py and
exits 1 if that file still logs accuracy=1.0 or captures a command without
writing the output back. check does not rewrite main.py. doctor does not
edit it. Without those fields, check does not read main.py.
The printed lines are the result. Do not add a metric scraper or an MLflow
requirement. The command stays in the local file. The public repo does not
contain it.
```

## Addendum ticket N (insert before Ticket M): a non-zero entry must not replace the record

Context: a failing entry can print a partial result, or print nothing at
all. Today run writes records/stdout.txt on every recorded run, so a
failure replaces the last good record, and the stderr of a run is not
stored anywhere.

Prompt:
```
Ticket N: a non-zero entry must not replace records/stdout.txt, whether
it printed nothing or a partial result.

When the entry exits non-zero, do not write or replace
records/stdout.txt; the status printed for such a run names no record
change. If no record exists yet, do not create one from that failure.
A zero exit with blank stdout still writes the empty record and still
fails, exactly as before.

Also write records/stderr.txt on every run, including a failure. The
stdout record is not diffed against stderr, and stderr is not stored
inside the stdout record. The generated gitignore already ignores
records/, so nothing new is ignored.

Keep the limits: no new key in config/project.yaml, no new
environment variables (GOLDENPATH_* is already inherited by the
command), no verification mode, no records walker, no filter, no
scheduler, no data sync, no GPU flag, no MLflow metric, no migrator,
and no edit of already-generated projects (they keep the old main.py
until that file is edited).

Tests: a non-zero entry that prints a line leaves an existing record
untouched and writes records/stderr.txt; a non-zero entry that prints
nothing, with no record yet, creates no record and still writes
records/stderr.txt; a zero exit with blank stdout writes the empty
record and exits 1; a successful run's stderr is stored and the stdout
record is not diffed against it.

Acceptance: from the repo, the suite passes under Python 3.11 or 3.12
(python3 -m unittest discover -s tests -q; the system 3.9 is not a
valid runner) and you show me the output; on a freshly generated
ml-pipeline project the four cases above behave as specified; a short
summary of files changed plus how I can try it by hand.
```

## Addendum ticket M (insert after Ticket N): do not rewrite a venv python

Context: the generated ml-pipeline entrypoint rewrites the first word of
the entry command to the current interpreter when that word's filename is
python or starts with python3 (the `_argv` helper in
templates/ml-pipeline/main.py, the only template that has the rewrite).
A command that names `.../.venv/bin/python3` is therefore run by the
interpreter that installed goldenpath, not the one the command named.
Bare `python3` must keep meaning the current interpreter.

Prompt:
```
Ticket M: stop the generated ml-pipeline entrypoint from rewriting an
interpreter the command itself names.

The rewrite lives only in templates/ml-pipeline/main.py. The agent and
data-pipeline templates do not have it and must not gain it.

New rule for the first word of the entry command: rewrite it to the
current interpreter only when the word is exactly "python" or exactly
"python3" (no path separator in the word). A word containing a path
separator names an interpreter; leave it as-is and run it as given.
"python3.12" is another name, not a path: today it is rewritten because
of the startswith check, and after this ticket it is left as-is and run
as named. A bare "python3" still means the current interpreter.

Keep the limits: no new key in config/project.yaml, no migrator, and no
re-init or edit of already-generated projects (they keep the old
main.py until that file is edited). This ticket does not decide when
records/stdout.txt is written or replaced, and it must not undo a
baseline rule from an earlier ticket. entry_cwd and entry_file
behavior is unchanged.

Add this check, without rewriting the file: exit 1 when the command's
first word contains a path separator and main.py still rewrites a
python3 filename. A bare python3 does not trip it. Do not migrate
existing projects.

Update the contract where it is written: the "a leading `python` or
`python3`" line in SPEC.md, the same line in
.agents/skills/goldenpath/SKILL.md, and the two README sentences that
describe the rewrite. The "Ways to use it" section says a leading
`python` or `python3` means this interpreter, including when that word
is a path whose filename is python3, and the quickstart says a leading
`python` or `python3` is this interpreter. Change both to the new rule:
only a bare `python` or `python3` is rewritten, and a path is run as
given. Do not delete those sections.

Tests, in the existing unittest suite, stdlib only. One proof that the
path was not rewritten: an executable stub named "python3" in a
temporary directory that prints one fixed line and exits 0. The entry
names that stub by path. The record must contain the stub's line.
A bare "python3 ..." command runs the current interpreter. An
executable stub named "python3.12" in the temporary directory must be
created and its own line shown in the record. No test may name a real
virtualenv, a real project, or a home-directory path.

Acceptance: from the repo, the suite passes under Python 3.11 or 3.12
(python3 -m unittest discover -s tests -q; the system 3.9 is not a valid
runner) and you show me the output; on a freshly generated ml-pipeline
project the stub, bare python3, and python3.12 entries behave as
specified; the record status lines are unchanged; the new check exits
1 for the old rewrite on a path entry and not for a bare python3; a
short summary of files changed plus how I can try it by hand.
```

## Addendum ticket O (insert after Ticket M): the run's sidecar verdict

Context: the status lines (record: wrote / unchanged / changed / empty)
are printed once and not stored. After a run that updates the baseline,
there is no way to tell later what the last recorded run was.

Prompt:
```
Ticket O: after a run that is allowed to update the baseline, write a
sidecar at records/status.txt. It is not records/stdout.txt.

The sidecar holds: the verdict (wrote, unchanged, changed, or empty),
the exit code, the time, a hash of the stdout file, and the owner,
project, cost center, and environment used for that run. Write it
after the stdout write.

A non-zero run does not change those baseline fields. It records the
time, the exit code, and that the baseline was kept. An unchanged run
may refresh the time. The sidecar does not have to stay
byte-for-byte identical across unchanged runs.

Keep the limits: no new key in config/project.yaml, no new environment
variables (GOLDENPATH_* is already inherited by the command), no
verification mode, no records walker, no filter, no scheduler, no data
sync, no GPU flag, no MLflow metric, no migrator, and no edit of
already-generated projects (they keep the old main.py until that file
is edited).

Tests: after a run that updates the record, the sidecar exists and its
hash matches the stdout file and its verdict is the status just
printed; an unchanged run keeps the sidecar's baseline fields and may
refresh the time; a non-zero run keeps the baseline fields and records
the time, the exit code, and that the baseline was kept.

Acceptance: from the repo, the suite passes under Python 3.11 or 3.12
(python3 -m unittest discover -s tests -q; the system 3.9 is not a
valid runner) and you show me the output; on a freshly generated
ml-pipeline project the three cases above hold; a short summary of
files changed plus how I can try it by hand.
```

## Addendum ticket P (insert after Ticket O): a read-only status

Context: the sidecar from Ticket O stores the last run's verdict, exit
code, and hash. There is no way to look at a project without running
it.

Prompt:
```
Ticket P: add a read-only command, goldenpath status, that prints the
project name, records/status.txt, and whether the hash matches.

It does not start the entry, does not write a file, and does not walk
from the home directory. When the sidecar is missing, it says so and
exits 0.

check: check does not fail when no stdout record exists. When
records/stdout.txt and the sidecar both exist, check exits 1 if the
hash does not match, or if the sidecar's owner, project, cost center,
or environment differs from config/project.yaml. check still does not
run the command or rewrite files.

In the README "Ways to use it" section, name the main path as
scaffold, check, run, and status. Describe the machine fit, deploy,
the loopback page, and compose as previews. A fit plan is advisory
and the run stays on this machine. Do not remove those commands.

Keep the limits: no new key in config/project.yaml, no new environment
variables (GOLDENPATH_* is already inherited by the command), no
verification mode, no records walker, no filter, no scheduler, no data
sync, no GPU flag, no MLflow metric, no migrator, and no edit of
already-generated projects (they keep the old main.py until that file
is edited).

Tests: status on a project with a matching sidecar prints the name,
the sidecar, and a matching hash and exits 0; a stale sidecar (hash
mismatch) shows the mismatch; a missing sidecar is said and exits 0;
check exits 1 on a mismatch or on a sidecar whose owner, project, cost
center, or environment differs from config/project.yaml, and does not
fail when no record exists.

Acceptance: from the repo, the suite passes under Python 3.11 or 3.12
(python3 -m unittest discover -s tests -q; the system 3.9 is not a
valid runner) and you show me the output; on a freshly generated
ml-pipeline project the cases above hold; the README "Ways to use it"
section reads as specified and no listed command was removed; a short
summary of files changed plus how I can try it by hand.
```
