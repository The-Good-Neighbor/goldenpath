# Control plane

Design only. Nothing here is built. The paid tier in SPEC is a hosted view
across repos: a registry, policy enforcement, SSO, an audit log, template
drift, and a pointer at the cost tools the customer already runs. Build it
only after a team is already on the free CLI. Until then the experiment at
the end is the test, not this service.

The laptop never phones home. `init`, `validate`, `doctor`, `check`,
local-docker `deploy`, and a local policy file work with the service down,
slow, or unpaid.

## What stays free forever

Apache-2.0, no account:

- The CLI, the three built-in templates, and any directory under
  `templates/` or `~/.config/goldenpath/templates/`.
- Schema checks, tag printing, `doctor`, `check`, and local-docker deploy.
- An org policy file on `init` and `validate`, in the shape of
  `examples/org-policy.yaml`.
- Generated projects and their MLflow tags. MLflow stays a dependency of the
  project, not of goldenpath.

Paid is the cross-repo view: who owns what, whether the org policy is
actually failing CI, and whether a generated project still matches the
template the org blessed. Approval workflows can wait. They are not needed
to learn if anyone pays.

## Registry

The same `project` slug will appear in more than one repo. One row per
slug overwrites the other repo's owner. One row per path, keeping only the
latest push, erases the previous owner with no history.

Recommendation: append-only reports. The current view is the latest report
for `(org, repository, path)`. The payload is `config/project.yaml`. Columns,
because policy and cost group on them, are `name`, `project`, `owner`,
`cost_center`, `environment`, `template`, and `template_version` when the
file has it. Extra required fields (`team`, a second code) stay in a JSON
copy of the file so a new field is not a migration. Each report also stores
`git_commit`, the sender (`ci` or `deploy`), and the time.

The CLI is the only writer of `project.yaml`. The registry is a cache plus
history. Nobody re-types metadata into a form. A missing file is not a row.
`managed-by` is not stored. The CLI already stamps it as `goldenpath`.

## Policy

A second rule language will drift from the CLI in the first week someone
adds a field. Trusting only the CI exit code is not enough either: a job
that skips `goldenpath check` still looks registered.

Recommendation: the org stores one policy file, the YAML `init` and
`validate` already accept. CI keeps running `goldenpath check`. A paid step
uploads `project.yaml`. The service runs the same `enforce_policy` and
stores the errors, including the rule name (`required_fields`,
`environments`, `templates`, `cost_center_allow`, `project_allow`).

Two enforcement points. On a pull request the org chooses warn or fail, and
the default is fail, matching `check`. A later cloud `deploy --apply`
refuses when the latest report for that path violates policy. Local-docker
dry-run does not ask the service. The service does not edit `project.yaml`
and does not run `doctor --fix`.

## SSO and RBAC

Passwords mean a credential store, which is the thing the CLI refuses to
be. GitHub login alone dies at the company whose identity is not GitHub.

Recommendation: OIDC, with GitHub as the first issuer. Roles are not seats.

- **Viewer.** Read the registry and the audit log.
- **CI.** A token in the repo or org. It can submit a report and cannot
  edit policy.
- **Admin.** Edit the org policy, export or delete audit data, revoke CI
  tokens.

No per-seat price. A platform team does not pay for every person who can
see a cost center.

## Audit log

Append-only, written in the same transaction as the change. Each line has
who, when, the action (`policy.changed`, `project.reported`,
`deploy.blocked`, `deploy.allowed`), the object id, and a hash of the policy
or `project.yaml` before and after. Export is newline-delimited JSON.
Keep 13 months. The org can export and then delete. This is not a SIEM and
it does not ingest cloud trails.

## Template version and drift

`doctor` catches a Dockerfile, CI env, or README that no longer matches
`project.yaml`. It does not know the org has a newer `ml-pipeline`.

A declared `template_version` alone is not enough: a project can claim
`0.1.0` after editing every file. A hosted file-by-file diff means storing
customer source.

Recommendation: store the declared version (the manifest default is
`0.1.0`) and a hash of the template files the project was stamped from. The
org marks one hash as blessed. The view is a list: repo, template, version,
hash, blessed or not. Drift is a report. Nothing is rewritten.
`goldenpath upgrade` stays a separate ticket. `doctor --fix` stays local and
only rewrites derived tag files.

Org template packs are the same directories the CLI already loads. Hosting
them is distribution. The CLI does not call the network to find a template.
A team that wants them offline keeps using
`~/.config/goldenpath/templates/`.

## Cost dashboards

The integration is the tags the CLI already emits: `goldenpath:project`,
`owner`, `cost-center`, `environment`, `template`, `managed-by`. Docker
labels use dots. The bill stays in the customer's account.

Building a cost UI, or pricing off spend, means holding billing
credentials. That is the secret the CLI refuses to store.

Recommendation: publish a mapping, not a pull. First recipes are an AWS
Cost Explorer filter on `goldenpath:cost-center` and a CloudZero dimension
of the same key. The registry says who owns the project. It does not say
how many dollars that was. A later `connect` can be a read-only report the
customer runs in their own account. It is not required for the registry.

## Pricing

SPEC sketches a base fee plus per active project, or tiers by cloud spend.

**Per active project**, plus a base fee. Active means one path with a
successful report in the last 30 days. A platform lead can put it on a card
without a billing-export review, and it does not need cloud credentials.
Teams can game it by stuffing several workloads into one `project.yaml`.
That is acceptable here. The policy file can require one project per repo
if an org cares.

**A percent of cloud spend.** It scales with the buyer, which is what
FinOps tools do, and it needs read access to the bill, a definition of
"under management," and a longer sale. A homelab, or any team that has not
connected a cloud account, pays zero. Those are the teams most likely to
try the CLI first.

Recommendation: base fee plus per active project. Do not price off spend.
If a customer later asks us to read the bill, that is a separate contract,
not the default. A paid implementation (someone else writes the policy file
and the CI job) can be sold before the service exists. SPEC already calls
that the likely first revenue. It is not a reason to build the control
plane first.

## Top three risks

1. **Nobody is on the free CLI yet.** A registry of zero projects does not
   become a product by being designed.
2. **Two policy engines.** If the hosted check is not the CLI's
   `enforce_policy` on the same YAML, a rule will pass locally and fail in
   CI, and the team will turn CI off.
3. **Credentials.** Taking cloud keys to price off spend, or to draw a cost
   chart, recreates the problem the tags were meant to avoid.

## Cheapest experiment

Do not build the service to learn if anyone pays.

Find five teams who run `goldenpath check`, or who will. For one month,
charge a fixed price per active project. The deliverable is a weekly note:
projects seen, policy violations with the rule name, and template hashes
that are not the blessed one. Produce it by reading the repos. Ask for an
invoice or a card before the month starts.

If nobody pays for the list, they will not pay for the hosted product. A
survey that asks "what would you pay" is not a substitute. The experiment
is done when the money moves, or when it does not.
