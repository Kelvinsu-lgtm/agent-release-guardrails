# Workflow: a builder agent, an orchestrator agent, and pinned verdicts

Roles

* **Owner**: a person who approves changes and anything public.
* **Builder**: Codex CLI. Writes code in a sandbox, packages it, and gives a written **verdict** before and
  after deploy. Never receives credentials.
* **Orchestrator**: Grok Bot. Holds the access (a shell, the credential store, the deploy path), runs
  tools, deploys when the builder's pre-deploy verdict passes, runs live checks, and keeps the log.

## Loop

```mermaid
sequenceDiagram
    participant O as Owner
    participant G as Orchestrator (Grok Bot)
    participant C as Builder (Codex CLI)
    participant L as Live system
    O->>G: change request
    G->>C: brief (scope, constraints, files, how to package)
    C->>G: code + package + pinned hashes + CHANGES.md
    G->>C: ask for pre-deploy verdict (REVIEW.md, plan, parity run)
    C->>G: verdict (PASS / FAIL, pins the plan hash)
    G->>L: phase 2 apply (plan hash must match)
    G->>L: live checks (read-only), parity capture
    G->>C: post-deploy output for review
    C->>G: post-deploy verdict
    G->>O: report + log entry
```

## Rules that made it reliable

1. **The brief states the boundaries.** Which files may change, which must not, what "done" means, and how the
   package is named and hashed. See `workflow/examples/brief.example.md`.
2. **Verdicts are pinned.** A verdict names the plan hash it reviewed. If the package is rebuilt, the verdict
   no longer applies. One exception is allowed only when the verdict said in advance which rebuild it expected.
3. **The builder's sandbox may have no network.** It cannot reach the live site, so the orchestrator runs live
   checks and hands the raw output back for review. The builder judges; it does not fetch.
4. **No credentials to the builder.** Not in the brief, not in files it can read, not in logs. Test accounts are
   referenced by environment variable name only.
5. **Per-role parity for UI work.** A change that touches shared UI ships only with a clean parity diff before
   and after deploy.
6. **No rollback script.** If the post-switch check fails the orchestrator stops and reports. See
   `docs/deploy-policy.md`.
7. **Never act outside the request.** The orchestrator does not create real business records or trigger
   outbound messages while testing; checks are read-only.
8. **Write state down.** Agents get interrupted. Each task directory has a `STATUS.md` with the last completed
   step and the next one, and a resumed agent reads it first. See `workflow/examples/STATUS.example.md`.
9. **Log every release.** One line per release: date, package name, plan hash prefix, parity result, verdicts.

## Files

| File | Purpose |
|---|---|
| `workflow/examples/brief.example.md` | Task brief the orchestrator gives the builder |
| `workflow/examples/predeploy-verdict.example.md` | Prompt asking for the pre-deploy verdict |
| `workflow/examples/postdeploy-verdict.example.md` | Prompt asking for the post-deploy verdict |
| `workflow/examples/orchestrator-instructions.example.md` | Standing instructions for the orchestrator |
| `workflow/examples/STATUS.example.md` | Resume-safe status file |
| `workflow/run-builder.example.sh` | Wrapper that runs the builder non-interactively and writes done/started markers |
