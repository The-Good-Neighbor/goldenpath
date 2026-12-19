# Workflow commonalities -> primitives -> recipes (2026-12-19)

## Every production workflow (agent / data / ML) is the same skeleton
1. **Trigger** — schedule, HTTP request, event/message, file arrival, manual.
2. **Identity & secrets** — who it runs as; scoped credentials, never in repo.
3. **Inputs** — source data / prompt / payload, with a schema.
4. **Compute step(s)** — transform, model call, agent loop, training job.
   May fan out, retry, time out, checkpoint.
5. **State** — checkpoints, memory, vector store, feature store, run history.
6. **Outputs** — sink table, API response, file, notification, next trigger.
7. **Guardrails/evals** — validation, quality checks, cost ceiling, kill switch.
8. **Observability** — logs, traces, metrics, run record tagged with
   owner/project/cost center (MLflow run for ML/agent steps).
9. **Placement** — target (laptop/homelab/cloud), resources, scaling, network.
10. **Lifecycle** — version, deploy, rollback, retire; metadata throughout.

Differences between workflow types are just settings of these primitives:
- Batch ETL: schedule trigger, table in/out, idempotent retries.
- Agent service: HTTP/event trigger, model+tools step, memory state,
  eval guardrails, cost ceiling per run.
- Training: manual/schedule trigger, dataset in, GPU placement, MLflow out.
- Inference endpoint: HTTP trigger, model step, autoscale placement.
- RAG ingestion: file/event trigger, chunk/embed step, vector-store state.
- Daily automation: schedule trigger, API inputs, notification output.

## First recipes (curated, in order)
1. **agent-service** — container service + model endpoint + secrets +
   observability + cost ceiling. (His Fargate-style pattern, generalized.)
2. **data-pipeline** — scheduled batch, source->transform->sink, retries,
   data-quality checks.
3. **ml-training** — GPU target, dataset input, MLflow tracking, artifact out.
4. **daily-workflow** — cron/systemd on any target (Pi-friendly), notify out.
5. **rag-ingestion** — event trigger, embed, vector store, eval hooks.

Each recipe = modules + defaults for the 10 primitives; users override
settings, not structure. New workflow type = new recipe, not new core code.
