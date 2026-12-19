# Competitor research (2026-12-19)

## Closest: platform orchestrators / IDPs
- **Humanitec** — closest conceptually: Score workload spec resolved against
  platform-team Terraform/Crossplane modules, env templates, policy.
  $2,199/mo Teams (5 users), $5,499/mo Pro (50). Assumes a platform team
  exists to author modules; proprietary orchestrator. No ML/agent recipes,
  no homelab, no cost-metadata-first design.
- **Kratix (Syntasso)** — OSS Apache-2.0 platform framework on Kubernetes;
  "Promises" = packaged capabilities. K8s-heavy, framework not product.
- **Cycloid** — portal + Blueprints packaging Terraform/OpenTofu/Ansible/Helm
  into golden paths, governed forms. From ~€39/user/mo. Enterprise IDP.
- **Backstage / Port / Cortex / OpsLevel** — catalogs, scorecards, templates;
  provisioning is someone else's job. Port $30/seat/mo.
- **Facets** — resource-instance pricing, $799/mo base.
- **Qovery / Encore** — turnkey deploy into your cloud; app-centric, not
  metadata/governance or ML pipelines.

## Terraform automation (state/registry/policy) — integrate, don't fight
- **HCP Terraform** $0.10–0.99/resource/mo; private registry, policy, Waypoint
  templates. **Spacelift** from $399/mo. **env0** self-service envs, quote.
  **Scalr** $0.99/run. These run Terraform; none scaffold ML/agent projects
  with owner/cost-center metadata or homelab targets.

## ML/agent adjacent
- ZenML/MLflow (pipelines/tracking), Kedro/Cookiecutter (structure),
  Modal/BentoML (serving). None do governed launch + tagging + deploy.

## The gap that remains
Lightweight, opinionated launcher for ML/agent/data projects: metadata
(owner/project/cost center) forced at creation and propagated to cloud tags,
MLflow, Docker, CI; curated recipes/modules (Terraform-first); any compute
target incl. homelab; minutes-to-running; no platform team required;
open-core. Incumbents are enterprise IDPs priced $2k+/mo assuming platform
teams, or TAC tools that assume modules already exist.

## Risks
- Humanitec/Cycloid could add ML recipes; distribution beats features.
- "Golden path" is their vocabulary — name/positioning must differentiate
  (ML/agent + cost governance + any-compute), not generic IDP.
- Don't build state/registry/policy head-on vs HCP/Spacelift; integrate.
