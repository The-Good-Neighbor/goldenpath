# Onboarding prompt series (no LLM assumed) — 2026-12-19

Rules: every question skippable (Enter = default/skip), detected values
pre-filled, progress shown (step n of ~6), resumable, same flow in web UI.
Never ask for raw cloud credentials: use SSO/browser login or existing
CLI profiles; store only profile/account references.

## Step 0 — Detected (no questions)
"This machine: Mac Studio M1, 64GB, Docker ✓, SSH hosts: pi-1, dgx.
 Cloud profiles found: aws/dev, aws/prod. Correct? [Y/edit]"

## Step 1 — Other machines (loop)
"Add another machine? [home server / GPU box / Raspberry Pi / other / done]"
Per machine: name (suggest from hostname), how to reach it
(SSH host/IP — test now?), GPU? (model/VRAM if known, else probe),
always-on? (yes/no), what it's for (labels: inference/training/workflows).
Probe over SSH if reachable: fill arch/RAM/GPU/Docker automatically;
user only confirms. Unreachable = save unverified, don't block.

## Step 2 — Model endpoints
"Do you run local models anywhere? [endpoint URL / on a machine above / no]"
Per endpoint: URL, model name(s) (probe /v1/models), purpose label.
Also: "External model APIs? [OpenAI/Anthropic/other/none]" — record
provider + key *reference* (env var/keychain name), never the key.

## Step 3 — Cloud accounts
"Connect a cloud? [AWS/GCP/Azure/none for now]"
- Login via SSO/browser or existing profile (no typed secrets).
- Enumerate accounts/projects/subscriptions in the org automatically.
- For each: "Account 1234 (dev-sandbox) — what is this for?
  [dev/UAT/prod/shared-services/ignore]" -> environment profile mapping.
- Region default per profile (suggest nearest / existing usage).
- Networking: "Use existing VPC/subnets or create standard ones?"
  (detect existing; default: create standard, tagged).
- Guardrails: monthly budget alert threshold? (optional, sets cost alarm)

## Step 4 — Defaults & metadata
Owner name/email (from git config), default project, cost center
(optional, remember for next time), default target for new projects,
where MLflow/tracking lives (this machine / always-on box / cloud / none).

## Step 5 — Review & verify
Table of all targets + profiles with verified ✓/unverified.
"Save?" -> targets.yaml + profiles. Print next command:
`goldenpath init my-agent` — first project in under a minute from here.

## Coverage check (information we need, and where we get it)
- Placement/capabilities: detect + probe + Step 1.
- Identity/secrets: SSO/profile references only, Steps 2-3.
- Env profiles (dev/UAT/prod): Step 3 mapping.
- Networking/security defaults: Step 3 existing-vs-standard.
- Cost governance: budget alert Step 3, cost center Step 4.
- Tracking/observability home: Step 4.
- Defaults so init asks ~nothing: Step 4.
