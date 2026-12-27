# Catalog

`goldenpath catalog` prints a Backstage Component. `apiVersion` is `backstage.io/v1alpha1`. `metadata.name` is the project name. `spec.type` is the template. `spec.lifecycle` is the environment. `spec.owner` is the owner. Labels come from the same tags as `cost`, with the same key spelling. Values are not rewritten.

`--write` saves `catalog-info.yaml` and does not edit `config/project.yaml`. The command does not call Backstage.
