# Safe releases for a multi-role operations app, with AI agents in the loop

Two small, dependency-light tools and a working method, extracted from the day-to-day release process of
**a multi-role internal operations web app** (PHP + SQLite on shared hosting, a dozen roles, two UI
languages, used on phones and desktops). The app is private and is not part of this repository. Everything
here has been rewritten to be generic and runs against a fake demo app.

| Component | What it is | Needs |
|---|---|---|
| [`releasekit/`](releasekit) | Two-phase, hash-pinned release tool: plan (read-only) → apply (atomic switch, verified, no automatic rollback) | Python 3.9+ stdlib |
| [`paritykit/`](paritykit) | Per-role UI parity checker: logs in as each role in a headless browser and diffs what each role can see and call, release vs release | Python + Playwright |
| [`workflow/`](workflow), [`docs/workflow.md`](docs/workflow.md) | Method and prompt templates: a builder agent (Codex CLI) writes code and gives pinned verdicts; an orchestrator agent (Grok Bot) deploys, verifies live, and logs | Markdown |
| [`demo/`](demo) | A tiny fake app with three roles and two UI shells, plus the scripts that demonstrate everything | Python |

## The problem

Small teams now ship changes written by AI agents. That is fast, and it creates three failure modes
that code review alone does not catch:

1. **"The thing that was reviewed is not the thing that shipped."** A zip is rebuilt after approval, or someone
   fixes a typo by hand on the server.
2. **"It works for the role I tried."** In an app with many roles, a UI refactor can quietly drop one button
   for one role in one language at one screen width. Nobody notices until that user does.
3. **"The agent panicked and rolled back."** Automatic recovery on a system with live data is one more
   untested change, made under pressure.

## Approach

* **Pin hashes at every step.** The reviewer approves a *plan hash* that covers the zip, the baseline, and every
  file's before/after hash. Apply refuses anything else, including a live tree that drifted since review.
* **Atomic switch, then verify, then stop.** Releases are directories; `current` is a symlink swapped by rename.
  The tree is re-hashed after the switch. If that fails, the tool stops and reports. It never rolls back by itself.
* **Check every role from the outside.** A headless browser logs in with one least-privilege test account per
  role and captures visible controls, callable APIs, and landing pages for each language and viewport. Two runs are
  diffed. Timing-dependent differences are separated out as noise rather than shown as regressions.
* **Split the work between agents with a written contract.** The builder agent never sees credentials and
  cannot reach production. The orchestrator agent does the access and runs the checks. Verdicts are written
  files that pin hashes.

## Architecture

```mermaid
flowchart LR
    subgraph Sandbox["Builder sandbox (no credentials, no network)"]
        B[Builder agent<br/>Codex CLI]
        PKG[release.zip + CHANGES + REVIEW]
        B --> PKG
    end
    subgraph Orchestrator["Orchestrator agent (Grok Bot)"]
        P1[releasekit plan<br/>read-only]
        PC1[paritykit<br/>candidate vs live]
        P2[releasekit apply]
        PC2[paritykit<br/>live before vs after]
        LOG[(release log<br/>+ STATUS.md)]
    end
    subgraph Live["Live system"]
        CUR[current -> releases/id]
        PREV[(previous release<br/>kept on disk)]
    end
    PKG --> P1 --> PC1
    PC1 -->|raw output| V1{{Pre-deploy verdict<br/>pins plan hash}}
    V1 -->|PASS| P2
    P2 -->|atomic symlink swap| CUR
    CUR -. old release .-> PREV
    P2 --> PC2 -->|raw output| V2{{Post-deploy verdict}}
    V2 --> LOG
    P2 -. exit 3: stop and report .-> LOG
```

## Run the demo

```bash
git clone <this repo> && cd <this repo>
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium

python3 demo/run_demo.py release     # two-phase deploy, with the refusals (seconds)
python3 demo/run_demo.py parity      # 3 roles x 2 languages x 2 viewports x 4 pages, 3 app variants (about 2 minutes)
python3 -m unittest discover -b -s tests -v
```

`release` plans and applies a package on a throwaway directory, then shows apply refusing an unreviewed
plan hash and refusing a live tree that was edited by hand after review.

`parity` starts three copies of the fake app and captures all of them:

* `v1`: sidebar navigation (the "live" baseline)
* `v2`: a redesign with a top bar and a mobile drawer, same behavior. **Expected: 48 page pairs, 0 problems.**
* `v2-bad`: the redesign with two planted regressions: a missing *Export CSV* for the manager role and a disabled
  *Add user* for the admin role. **Expected: both caught, in both languages and both viewports (8 problems).**

Real output from a run:

```
== baseline (v1 sidebar) vs candidate (v2 top bar + drawer) ==
pairs compared: 48 | problems: 0 | warnings: 0 | noise: 3

== baseline (v1) vs candidate with planted regressions (v2-bad) ==
pairs compared: 48 | problems: 8 | warnings: 4 | noise: 3
  PROBLEM manager__en__mobile /reports: REMOVED button|Export CSV|||{"data-action": "export"}|dis=False
  PROBLEM admin__en__desktop /settings: REMOVED button|Add user|||{"data-action": "add-user"}|dis=False
  ...
```

The noise figure comes from a deliberate race in the demo app (a background request that sometimes escapes
before a redirect). The noise count varies from run to run (it was 3 and 4 in two consecutive runs); the problem count does not. That is the point of the noise handling.

| v1 (live baseline), phone | v2 (candidate), phone, drawer open |
|---|---|
| ![v1 mobile](docs/img/v1-mobile.png) | ![v2 mobile](docs/img/v2-mobile.png) |

(Screenshots are generated from the fake demo app by `demo/make_screenshots.py`.)

### Use it on your own app

* **Deploys.** `python -m releasekit --help`. Copy `deploy.config.example.json` for path and extension allowlists.
* **Parity.** Copy `config.example.json`; list your pages, roles, and the environment variable names holding each
  test account's credentials. Use `--inject DIR` to test a candidate's static files against a live backend before
  deploying.

## Numbers (from the system this was extracted from)

* The navigation-shell redesign release was checked as **13 roles × 7 pages × 2 languages × 2 viewports =
  364 page pairs**, before and after deploy. Both runs passed with identical buttons, menus, links, and landing pages.
* Releases during roughly three weeks of agent-assisted work followed the plan → verdict → apply → verify
  sequence described here. The tools in this repo are cleaned-up rewrites for demonstration; they are not the
  production scripts.

## Lessons learned

* **A hash in a verdict beats a sentence in a verdict.** "Looks good" cannot be replayed; "PASS for plan hash X"
  can be checked by code. A rebuild after approval must either be anticipated in the verdict or re-reviewed.
* **Parity needs to be per role, per language, per viewport.** Most regressions we saw would not have
  appeared in a single-role smoke test.
* **Noise must be modeled, not ignored.** Redirecting pages race. Loading each page more than once and ignoring
  what is unstable removed the false alarms without hiding stable regressions.
* **Make the checker physically unable to write.** Aborting every non-GET API request (except login/logout) lets
  you run it against production without worrying.
* **No automatic rollback.** Keeping the previous release on disk and handing the decision to a human was safer than
  any script that guessed.
* **Agents get interrupted; files should not.** A `STATUS.md` per task, plus "check the real state first" on resume,
  prevented duplicate and half-finished deploys.
* **Do not give the builder credentials.** Its sandbox had no network anyway; having the orchestrator run live checks and
  return raw output kept the roles clean.

## Roadmap (planned, not built)

None of the following exists in this repository or in the system described above. It is the direction
for the underlying multi-role operations platform.

* **Face-recognition access control at gates**: identity checks at site entrances tied to the platform's
  people and permissions records, with a manual-override path and privacy controls designed in from the start.
* **Vehicle GPS tracking integrated with dispatch**: live vehicle positions feeding the dispatch workflow, so
  assignments, estimated arrival, and trip records come from real movement instead of manual updates.
* **Production and manufacturing data integration**: output counts and line status brought into the platform as
  dashboards, alongside the operational data it already holds.

## Repository layout

```
releasekit/        two-phase deploy library + CLI
paritykit/         parity capture, compare, CLI
demo/              fake app, demo runner, screenshot generator
tests/             unit + browser integration tests
workflow/          builder/orchestrator prompt templates and wrapper script
docs/              deploy policy, parity checker, workflow, images
config.example.json, deploy.config.example.json
```

## Limitations

`releasekit` works on a directory, adds and modifies files only, and has no remote transport or migrations.
`paritykit` observes page loads, not multi-step flows. See the docs for details.

## License

MIT. See [LICENSE](LICENSE).
