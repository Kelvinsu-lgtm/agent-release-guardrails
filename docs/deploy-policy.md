# Deploy policy: two phases, pinned hashes, no automatic rollback

The rules `releasekit` enforces, and why each exists.

## Phase 1: plan (read-only)

Inputs: the release zip, the live root, the pinned baseline (`baseline.json`), and optionally the
zip hash the reviewer approved.

The plan step:

1. validates the zip without extracting it (no absolute paths, no `..`, no symlinks, no duplicates,
   allowed prefixes and extensions only, size limits);
2. hashes every file in the package and every file in the live tree;
3. requires the live tree to equal the pinned baseline exactly. A hand edit on the server after
   review is reported as *baseline drift*;
4. classifies each package file as `add`, `modify`, or `unchanged`;
5. writes `plan.json` and prints `plan_sha256`, a hash over the whole plan (zip hash, baseline hash,
   every file's before/after hash, expected final tree hash).

The reviewer (a person, or a second model) reads the plan and states a verdict that includes the
`plan_sha256` it reviewed. That string is the only thing phase 2 will accept.

## Phase 2: apply

```
lock → re-run phase 1 → require identical plan hash → stage → verify staged tree
     → atomic switch → verify live tree → promote new baseline
```

* **Lock.** One deploy at a time (`.deploy.lock`, created with `O_EXCL`).
* **Re-validation.** Phase 1 runs again at apply time. If the zip, the baseline, or the live tree moved
  since review, the recomputed plan hash differs and apply refuses.
* **Staging.** A new directory `releases/<id>` is built from the current release (hard links) plus the
  changed files, each written to a temp file and renamed. Every file of the staged tree is hashed
  against the expected manifest before anything is switched.
* **Atomic switch.** `current` is a symlink. A temp symlink is created and renamed over it, so a request
  sees the old release or the new one, never a mixture.
* **Post-switch verification.** The tree is hashed again through `current`.
* **Baseline promotion.** Only after verification passes is the new manifest written (atomically) as the
  pinned baseline for the next release.

## Failure policy

| Where it fails | State | Exit code | What happens |
|---|---|---|---|
| Before the switch | Live is untouched. Partial staging is deleted | 2 | Fix the cause and re-plan |
| After the switch | Live is the new release | 3 | **Stop and report.** No automatic rollback |

Why no automatic rollback: on a system with live data, an automatic "undo" is a second, untested change
made under pressure, and it can destroy the evidence of what went wrong. The report names the previous
release directory (kept on disk) so a human can decide to repoint `current`, patch forward, or keep going.

## What the pins protect against

* the reviewed zip being rebuilt or swapped after the verdict (zip hash and plan hash differ);
* someone editing the live tree by hand between review and deploy (baseline drift);
* a partially written or corrupted upload (staged-tree hash check);
* two deploys at once (lock);
* a package that writes outside its remit (prefix and extension allowlists, path checks).

## What it does not do

No database migrations, no deletions (a package can add and modify files only), no remote transport.
`releasekit` operates on a directory; on a real server you run it there, or put an SSH/SFTP transport in
front of it. Runtime state (uploads, databases, logs) must live outside the release tree, or be excluded
with `ignore_globs`.
