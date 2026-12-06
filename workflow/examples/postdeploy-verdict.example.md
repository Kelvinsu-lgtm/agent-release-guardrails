# Task: post-deploy verdict for <change name>

The orchestrator deployed with the pinned plan and ran live checks. Review the raw output in this directory:

- `apply-report.json` (steps, hashes verified, exit code)
- `public-check-output.txt` (read-only requests against the live site)
- `parity-post.md` (live-before vs live-after, same accounts, same settings)

Write `POSTDEPLOY_VERDICT.txt`:

```
VERDICT: PASS | FAIL
LIVE_TREE_SHA256: <expected_tree_sha256 from the plan, and whether apply-report confirms it>
```

then bullets:
1. Did post-switch verification confirm every file hash?
2. Does each public check show what the brief promised? Quote the lines.
3. Parity: any difference that is not in the brief's "Intentional differences"? Timing noise is listed
   separately and is not a failure; say if you disagree with any noise classification.
4. Anything that needs the owner's attention.

Note: you cannot reach the live site. You are judging the output you were given. If it is incomplete,
say what is missing instead of guessing.
