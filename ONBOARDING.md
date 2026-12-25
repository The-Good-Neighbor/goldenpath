# Compute-environment onboarding UX (2026-12-19)

Principle: **detect first, describe second, confirm always.**
An LLM is an optional parser, never the source of truth, never touches
credentials.

## Shipped
`goldenpath targets onboard [--file PATH] [--describe TEXT] [--yes]`.

Detection runs first: this machine, Docker, loopback model ports, SSH
aliases, and cloud profile names. `--describe` adds machines the detector
missed. A model already listening on 127.0.0.1 may suggest extra names.
The keyword parser wins when they disagree. Without `--yes` the command
prints the table and writes nothing. It does not prompt, and `init` does
not call it. A failed probe is saved as `verified: false` and does not
block `init`. Keys, account ids, and addresses are not written.

## Not in this version
The flow below is the design. This version does not prompt, does not call a
model, and does not open a form. `--describe` is parsed by the keyword
parser. `goldenpath ui` lists targets. It does not run this flow. There is
no `goldenpath targets add`.

## Flow (`goldenpath init` / `goldenpath targets add`)
1. **Auto-detect** (deterministic, instant, offline): OS/arch/RAM/GPU,
   Docker, Ollama/model endpoints on localhost, SSH config hosts,
   cloud CLIs already configured (aws/gcloud/az profiles — names only).
   Show a table: "Found: this laptop (M-series, 64GB), Docker, Ollama
   qwen endpoint, 3 SSH hosts, AWS profile 'dev'."
2. **Describe** (optional): "Anything else? Describe it in plain English,
   or paste a list." e.g. "DGX Spark in the closet running vLLM, a Windows
   box with a 4070 at 192.168.1.50, two Pis, prod is AWS us-east-1."
   - Parse to structured target entries via, in order of preference:
     a. a local model if one is already running (Ollama/llama.cpp endpoint
        detected in step 1 — zero download),
     b. user's own API key / cloud model if they opt in,
     c. deterministic keyword parser fallback (IPs, hostnames, GPU names).
   - Do NOT bundle/download an LLM by default: multi-GB download on first
     run kills minutes-to-running. Offer it as an explicit opt-in.
3. **Confirm**: show parsed targets as an editable table/diff; user
   accepts/edits per row. LLM output is a draft until confirmed.
4. **Verify**: cheap probes per target — SSH reachable, Docker responds,
   model endpoint /health, cloud profile identity (whoami). Mark each
   target verified/unverified; never block init on a failed probe.
5. **Save**: `targets.yaml` (names, types, capabilities, labels).
   Secrets stay in OS keychain / existing cloud config, referenced by name.

## Why this shape
- Most users' environment is 80% detectable; description covers the rest.
- Plain-English input is the differentiator vs YAML-first tools, but
  confirmation + probes keep it trustworthy.
- Works fully offline with no LLM; gets smarter if one is present.
- The design wanted the same table in the CLI and on the page. This version
  prints the table and writes it with `--yes`. It does not prompt.
