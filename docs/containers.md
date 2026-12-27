# Containers

`deploy` builds one image and runs one container when `deploy_file` is absent. When `deploy_file` names a Compose file inside the project, the plan is `docker compose -f <file> up -d`.

`deploy --target aws` is one App Runner service, after `connect aws`. The connection stores a profile name or the word `env`. It does not copy a key into the project.

Every one of these is a dry-run unless `--apply`. A local Docker dry-run does not ask a service. GCP and Azure are not connected.
