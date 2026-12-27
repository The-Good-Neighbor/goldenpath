# Modules

A shipped module is a `module.yaml`. It is not a Terraform resource. `compose --write` points at it with:

```hcl
source  = "goldenpath://modules/container-service"
version = "0.1.0"
```

`terraform init` cannot fetch `goldenpath://`. The comment at the top of `infra/main.tf` says goldenpath does not apply the root. Nothing in the CLI rewrites that source into a registry Terraform can fetch.
