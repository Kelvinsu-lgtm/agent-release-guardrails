# Task: pre-deploy verdict for <change name>

Read, in this directory: `CHANGES.md`, `REVIEW.md`, `plan.json`, the files under `pkg/`, and the parity
report `parity-pre.md` (candidate vs live baseline).

Answer with a verdict file `PREDEPLOY_VERDICT.txt`:

```
VERDICT: PASS | FAIL
PLAN_SHA256: <the plan_sha256 you reviewed>
ZIP_SHA256: <the zip sha256 you reviewed>
```

then bullets for:
1. Does every changed file match the brief's Scope? List any that do not.
2. Does the diff do anything not described in CHANGES.md?
3. Parity: are all differences in `parity-pre.md` intentional per the brief? Quote any that are not.
4. Security and data risks (credentials, personal data, unsafe writes).
5. Anything the orchestrator must check right after deploy.
6. If you expect the package to be rebuilt before deploy, say exactly what will change and that the new
   hash is acceptable. Otherwise any rebuild invalidates this verdict.

Rules: be specific, cite file and line, and fail the verdict rather than hedge.
