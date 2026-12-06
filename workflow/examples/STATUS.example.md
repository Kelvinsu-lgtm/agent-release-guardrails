# STATUS: <change>-<date>

Updated: 2026-01-01 12:00 (local, say which zone)

## Done
- [x] brief written, builder started
- [x] builder finished, tests pass
- [x] plan ok, plan_sha256 starts 1a2b3c4d
- [x] pre-deploy verdict: PASS (pinned plan hash matches)

## In progress
- [ ] apply (not started; lock not held)

## Next
1. `python -m releasekit apply ...` with the pinned hash
2. public checks, parity capture, post-deploy verdict
3. release log entry

## Facts a resumed agent should verify before acting
- Is `release.zip` still the reviewed one? Compare its sha256 with the verdict.
- Does `releasekit verify` say live == baseline? If not, someone changed live: stop and report.
