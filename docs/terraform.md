# Terraform pins

`goldenpath compose` checks `goldenpath.yaml` and writes nothing. `compose --write` writes `infra/main.tf` and, only when a selected module has capability `ci`, `.github/workflows/ci.yml`. It then prints `applied: no`.

The file says the root is thin and goldenpath does not apply it. Each module block is a source, a version pin, and `tags = local.tags`. There is no provider block and no resource block.

`upgrade` without `--check` exits 2. `upgrade --check` reports a newer pin and edits nothing. No command runs `terraform apply`. `compose` keeps that name. Container deploy is a different command.
