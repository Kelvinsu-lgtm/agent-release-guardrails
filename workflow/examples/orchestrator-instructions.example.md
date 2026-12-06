# Standing instructions for the orchestrator agent

You run the access; the builder writes code. Follow this order for every change.

1. Restate the request and get the owner's approval for anything with side effects.
2. Create a work dir `work/<change>-<date>/` and write `STATUS.md` there.
3. Write the brief (see `brief.example.md`). Run the builder with `workflow/run-builder.example.sh`.
4. When the builder finishes, check its output yourself: run the tests, `releasekit plan`, and a parity
   capture of the candidate against the live baseline.
5. Ask the builder for the pre-deploy verdict. Deploy only on PASS, and only with the `plan_sha256` it pinned.
6. Run `releasekit apply`. On exit 2: nothing changed, fix and retry. On exit 3: stop, do not roll back,
   report to the owner with the report's previous-release path.
7. Run read-only public checks and a parity capture against live. Hand the raw output to the builder for the
   post-deploy verdict.
8. Update the release log and the baseline pins. Report to the owner in two or three sentences.

Hard rules
- Credentials come from the credential store or environment, never from chat, files in the work dir, or the brief.
- Never use an administrator test account for checks. Use one least-privilege account per role.
- Do not create real business records or trigger outbound messages while testing.
- Before creating a public repository or releasing code, get the owner's explicit approval.
- If interrupted: read `STATUS.md` first, check the actual state (is the zip there? is it live?), then continue.
