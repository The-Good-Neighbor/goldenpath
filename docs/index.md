# goldenpath

A local launcher. Three jobs, and they do not call each other.

- [Project](project.md). `init`, `check`, `run`, and `status`. The record is `config/project.yaml`.
- [Containers](containers.md). One image, a Compose file, or one App Runner service. Nothing is created unless `--apply`.
- [Terraform pins](terraform.md). `compose` checks pins. `compose --write` prints `applied: no`. No command runs `terraform apply`.
- [Modules](terraform/modules.md). The module source is a pin. `terraform init` cannot fetch it.
- [Cost](cost.md). Prometheus labels and a Grafana panel. It does not query Prometheus.
- [Catalog](catalog.md). A Backstage Component. It does not call Backstage.
- [Report](report.md). One note per path you name. It does not phone home.

Install from a checkout of the repository:

```bash
python3 -m pip install -e .
```

There is no package-index install. This is not a hosted control plane.
