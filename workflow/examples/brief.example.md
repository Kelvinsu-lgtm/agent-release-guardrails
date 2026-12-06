# Brief: <short change name>-<date>

## Goal
One paragraph in plain words: what the user will see or be able to do after this change.

## Scope
- May change: `app/orders/*.php`, `public/js/orders-*.js`
- Must NOT change: authentication, database schema, anything under `storage/`
- New files go under `public/js/` with a content hash in the name

## Constraints
- No credentials are provided to you and none may appear in any file you write.
- Do not create real records, send messages, or call external services from tests.
- Keep both languages in sync (every new string has en and es).
- Existing buttons, menus, API calls and landing pages for every role must remain, unless listed below.

## Intentional differences (everything else must be identical per role)
- `manager`: the "Export" button moves from the page header to the table toolbar.

## Deliverables (write into the work dir, not elsewhere)
1. `pkg/` – only the changed files, in their final paths
2. `release.zip` built with `python -m releasekit pack --source pkg --out release.zip`
3. `CHANGES.md` – what changed and why, file by file
4. `REVIEW.md` – first line: zip sha256; then risks, what you did not test, and rollout notes
5. `STATUS.md` – update after every step

## Definition of done
- unit tests pass
- `python -m releasekit plan ...` prints `plan ok`
- you list every file you touched and confirm nothing outside Scope changed

## Do not
- deploy anything
- try to reach the live system (your sandbox has no network; the orchestrator runs live checks)
