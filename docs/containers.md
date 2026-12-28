# Containers

`deploy` builds one image and runs one container when `deploy_file` is absent and `resources.store` is not `postgres`. `store: postgres` prints `compose file: deploy/store.yaml` and two containers, the app and one Postgres service. `--apply` writes that file and runs `docker compose -f deploy/store.yaml up -d`. The image is `postgres:16`, auth is trust, and no host port or password is written. It does not run `psql`. When `deploy_file` names a Compose file inside the project, the plan is `docker compose -f <file> up -d`. Postgres cannot be combined with `deploy_file`. `deploy --target aws` with `store: postgres` still starts that local file.

`deploy --target aws` is one App Runner service, after `connect aws`. The connection stores a profile name or the word `env`. It does not copy a key into the project.

Every one of these is a dry-run unless `--apply`. A local Docker dry-run does not ask a service. GCP and Azure are not connected.
