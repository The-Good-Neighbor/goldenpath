# Project

`init` writes `config/project.yaml`. The required fields are name, owner, project, cost center, environment, and template. `init` also writes `template_stamp`, a sha256 of the template files it copied. That hash is not a hash of files someone edits later, and it is not uploaded. `init` writes `resources.store: none` and `resources.trigger: manual`. A file that omits `resources` is still valid. `store: directory` makes a local `deploy` print one named volume and the file `/data`. `store: sqlite` uses that same volume and the file `/data/store.sqlite`. `--apply` creates the volume, mounts it on the one container, and for sqlite writes an empty `data/store.sqlite`. Directory and sqlite do not start a database server. `store: postgres` prints `compose file: deploy/store.yaml`, the app container, and one postgres container. `--apply` writes that file and runs `docker compose -f deploy/store.yaml up -d`. The file has exactly those two services. The postgres image is `postgres:16`, with trust auth, no host port, and no password. It does not run `psql` or a migration, and it cannot be set together with `deploy_file`. `deploy --target aws` with this store still starts that local file and does not create a hosted database. `run` does not read the block.

`check` runs `validate` and `doctor`. It does not rewrite files. `doctor --fix` rewrites the Dockerfile labels, the CI env block, and the README header. It does not rewrite `main.py`.

`run` starts the project entry on this machine. `status` reads the local run record. Neither command looks for other projects.

`init --template eval` writes a scorer. `run` compares `evals/answers.yaml` with `evals/golden.yaml` and prints a pass or fail line per case. It does not call a model. `evals/judge.txt` is the prompt. The example-org pack does not allow `eval`.

`init --template compare` writes line fixtures. `run` prints `data_id`, `metric`, `value`, and `count`. A mismatch still exits 0. `fixtures/prompt.txt` is not read. The example-org pack does not allow `compare`.

`init --template train` writes `fixtures/sample-v1.yaml`. `run` fits those rows, writes `artifacts/fit.txt`, and prints `dataset_id`, `device_class`, `metric`, and `value`. `value` is the residual. When `device_class` is omitted the line is `cpu`. It does not look at a GPU and it does not call a remote model. `tracking.log_fit` can log the intercept, slope, and residual when the project has MLflow. goldenpath does not call that hook. The example-org pack does not allow `train`.

An optional policy file can restrict fields. With no policy file, those extra rules do not apply. `examples/packs/example-org/` holds two policy files an org can copy. `prod-only.yaml` allows the environment `prod` only.
