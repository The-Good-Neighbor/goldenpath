# The tinygrad playbook, applied (2026-12-19)

## What tinygrad is vs PyTorch
- PyTorch: millions of lines, thousands of hand-written kernels, huge ecosystem.
- tinygrad: ~10k lines core, PyTorch-like Tensor API, everything decomposes
  into ~25 low-level ops (UOps IR), lazy graph -> scheduler -> kernel fusion
  -> codegen per backend (CUDA/Metal/AMD/Intel/...). Adding an accelerator
  needs only those ~25 ops. MIT licensed.
- Thesis (Hotz): most software lines are workarounds for other parts of the
  codebase; express the fundamental problem minimally and let search/fusion
  beat hand-tuning.

## How Hotz developed it
1. Toy first (Oct 2020), self-imposed line limit forcing economy.
2. Dogfooding with real stakes: comma.ai openpilot driving model runs on it.
3. Deletion culture: refactors that remove lines are celebrated; whole stack
   readable in a weekend.
4. Built in public: livestreams, bounties, hiring via PR quality.
5. Monetize adjacent, not the framework: tinygrad free/MIT; tiny corp sells
   tinybox hardware ("commoditize the petaflop"). $5.1M seed 2023.
6. Long game: 5+ years before approaching 1.0; still not a PyTorch
   replacement ecosystem-wise — it wins where simplicity/portability matter.

## Mapping to this project
- **Our UOps**: a tiny set of primitives everything decomposes into —
  project metadata, module, recipe, target, environment profile, run.
  If a feature can't be expressed with these, question the feature.
- **Our backends**: compute targets (laptop, homelab fleet, Fargate, cloud).
  Adding a target should need a small, fixed interface — like tinygrad's
  ~25 ops. Any-compute is our portability story.
- **Lazy/plan**: composition file is the graph; `plan` shows the whole
  deployment before `apply` realizes it (Terraform already gives this).
- **Line budget**: core CLI under ~5k lines, readable in a weekend.
  New feature = find lines to delete. No enterprise fluff.
- **Familiar surface**: PyTorch-like API won adoption; ours is
  init/run/deploy + Terraform/Docker conventions people already know.
- **Dogfood with stakes**: run his own fleet/projects on it daily
  (Grok/Hermes workloads, Pi workflows, DGX inference) before selling.
- **Build in public + bounties** later; PRs as hiring funnel if it grows.
- **Monetize adjacent**: framework free; paid = hosted control plane /
  private registry / managed state — or even a homelab appliance later
  (the tinybox move), not charging for the CLI.
- **Honest caveats**: Hotz had fame/distribution and 5 years; tinygrad
  still trails PyTorch's ecosystem. Simplicity is the wedge, not parity.
