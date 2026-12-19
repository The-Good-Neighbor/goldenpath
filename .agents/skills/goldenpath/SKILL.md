---
name: goldenpath
description: >
  Use and troubleshoot goldenpath, the Apache-2.0 CLI that scaffolds an ML,
  agent, or data-pipeline project and stamps required ownership metadata onto
  tags. Use when the user runs /goldenpath, or asks to init, validate, tag,
  doctor, check, deploy, run, list targets, discover this machine, or open the local UI for a goldenpath project, fix a policy or metadata
  error, add a template, or explain why Docker, CI, MLflow, or Kubernetes
  tags do not match config/project.yaml.
---

# Goldenpath

Help the user run or fix goldenpath. Do not invent cloud deploys, a PyPI
package, or a hosted control plane. Those are not in this version.

`config/project.yaml` is the source of truth. Dockerfile labels, the CI
`GOLDENPATH_*` env block, and the README metadata block are derived. Read
the yaml before editing any of them.

The package is not on PyPI. It needs Python 3.11 or 3.12 and PyYAML. The
goldenpath package itself must not depend on MLflow. Generated projects may.

```bash
python3 -m pip install -e .          # from a checkout of this repo
python3 -m pip install "git+https://github.com/The-Good-Neighbor/goldenpath.git@main"
```

## What to run

Commands other than `targets` take the project directory, or `config/project.yaml`.

```bash
goldenpath init <name> [--owner <handle>] [--project <slug>] \
  [--cost-center <id>] [--environment <env>] [--template <template>]
goldenpath run [project]                      # python -m <package>.main
goldenpath validate <project>
goldenpath tags <project> --format all    # aws | mlflow | docker | k8s
goldenpath doctor <project>               # report drift; change nothing
goldenpath doctor <project> --fix         # rewrite derived files only
goldenpath check <project>                # validate, then doctor; no rewrite
goldenpath deploy <project>               # local-docker dry-run
goldenpath deploy <project> --apply       # docker build, then docker run
goldenpath targets                        # list the fleet; no connection
goldenpath targets discover               # probe this machine; merge targets.yaml
goldenpath ui                             # local page on 127.0.0.1:8765 only
goldenpath doctor <project> --target <name>
                                          # fit check and port plan; no copy
```

Omitted init flags default to owner from `git config --global user.email`
(then `user.name`, then the account name), cost center `personal`,
environment `dev`, and template `agent`. A git name with spaces is skipped.
Init prints one `Next:` line. There is no prompt. An explicit blank exits 2
and writes nothing.

| Command | 0 | non-zero |
| --- | --- | --- |
| `init` | project written, one `Next:` line | 2: invalid metadata, policy, template error, or destination not empty. Nothing is written on metadata or policy failure. |
| `run` | the entrypoint exited 0 | the entrypoint's code. 1: metadata invalid. 2: yaml or `src/<package>/main.py` missing. |
| `validate` | metadata ok | 1: schema or policy failed. 2: `config/project.yaml` missing. |
| `tags` | tags printed | 1: metadata invalid. 2: file missing. |
| `doctor` | derived files match | 1: drift, printed as `file / expected / found`. 2: yaml missing, not YAML, or metadata invalid. |
| `check` | both passed | the validate code, otherwise the doctor code. Never rewrites. |
| `deploy` | dry-run plan, or containers created | 2: bad metadata, unknown target, or no Dockerfile. Docker's own code if `--apply` fails. |
| `targets` | fleet printed | 2: the targets file is missing or invalid. |
| `targets discover` | this machine merged into `targets.yaml` | 2: the destination is not a valid registry. The file is left as it was. |
| `ui` | prints `Next: open http://127.0.0.1:<port>` and serves that page | 2: the port is already in use. |
| `doctor --target` | drift result, then the fit plan | 1: this target cannot start the job. 2: the name is not in the registry. Nothing is copied. |

`--dry-run` is the default. Passing both `--dry-run` and `--apply` exits 2.
`check` has no `--policy` flag. `init` and `validate` do. `check` still
enforces a policy discovered from the environment or a policy file, because
it runs `validate`.

After a change, run `goldenpath check <project>`. In this repo, run
`python3 -m unittest discover -s tests -q`.

## Metadata

Required keys: `name`, `owner`, `project`, `cost_center`, `environment`,
`template`. `description` is optional. `init` writes only those keys. Add any
other key by editing `config/project.yaml` afterward. `validate` leaves
unknown keys in place. `compute_target`, `needs` (`cuda` or
`model_endpoint`), `device_class`, `weights_gb`, and `data` are optional
and are checked when present. A `cpu` job cannot also need `cuda`.

- `name` and `project`: lowercase slug, 2–63 characters, `[a-z0-9][a-z0-9_-]*`.
- `owner`: handle or email, no spaces.
- `cost_center`: letters, digits, `.`, `_`, `-`, no spaces.
- `environment`: `sandbox`, `dev`, `test`, `staging`, or `prod`.
- `template`: `ml-pipeline`, `agent`, or `data-pipeline`, unless a discovered
  template adds a name.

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

Deploy puts every tag from that map on **both** `docker build` and
`docker run`. Image: `goldenpath-<project>:<environment>`. Container:
`goldenpath-<project>-<environment>`. An `agent` template is a detached
service. `ml-pipeline` and `data-pipeline` are `--rm` jobs.

## Policy

Optional. With no policy file, validation is the table above and nothing
more. Discovery order: `--policy`, then `GOLDENPATH_POLICY`, then
`./goldenpath-policy.yaml`, and for `validate` also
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
  deploy plan call `run` and `deploy`. The page's deploy action is a dry
  run: it does not build a container and it does not take a cloud target.
- **`targets discover` replaced the sample fleet.** A user file wins over
  `examples/targets.yaml`. Discover writes this machine only. Copy the
  example to `~/.config/goldenpath/targets.yaml` or `./targets.yaml` first
  if those other names should stay; discover then refreshes this machine
  and leaves the rest. It does not SSH.
- **`run` printed `hello world`.** The default agent found no MLflow and
  still finished. Install MLflow in that project to log the example run.
  `ml-pipeline` and `data-pipeline` import MLflow and fail until it is
  installed there, not in the goldenpath package.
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
- **`check` failed.** It prints both results and writes nothing. It also
  enforces a discovered policy even though it has no `--policy` flag. Look
  for `GOLDENPATH_POLICY` and for `goldenpath-policy.yaml` in the working
  directory and in the project. Fix metadata or drift, then re-run `check`.
- **`deploy` printed a plan and `dry-run: no resources will be created`.**
  That is success. Nothing was built. Re-run with `--apply` to build and
  start the container. Do not pass `--target aws`, `gcp`, or `azure`. This
  version only deploys `local-docker`, and any other target exits 2 before
  Docker is called.
- **`--apply` failed.** The plan is valid and Docker returned non-zero. A
  name already in use is the container `goldenpath-<project>-<environment>`.
  Remove that container, or pick another environment, and run `--apply`
  again. Do not store or ask for registry or cloud credentials. Auth is
  whatever the local `docker` CLI already has.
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
  `churn-model`.
- Do not add a cloud SDK. Deploy shells out to `docker`.
- Do not publish the package, open a PyPI account, or create a release
  unless the user explicitly says to.
- Do not treat `docs/control-plane-design.md` as behavior. It is a design
  note. The CLI does not phone home.
