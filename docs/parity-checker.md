# Per-role UI parity checker

Question it answers: *"After this UI change, can every role still do what it could do before?"*

Unit tests rarely answer that for a multi-role app. A new navigation shell can silently drop one
button for one role on one language at one screen width. `paritykit` checks it from the outside, as
each role would experience it.

## What is captured

For every role × language × viewport × page:

* **Visible controls.** Every `button`, `a[href]`, `select`, `summary`, and elements with
  `role=tab|button|menuitem`, with text in the active language, `aria-label`, `href`, all `data-*`
  attributes, and `disabled`. Only elements actually visible at that viewport are compared.
  On mobile, an optional "open navigation" control is clicked first so drawer contents count.
* **Callable APIs.** `METHOD action` for each request to the API path prefix made while the page loads.
* **Landing page.** The final path after redirects (a role that should land on its own home page still does).
* **Page errors.** Uncaught JavaScript errors.
* **Blocked writes.** See "Safety".

## Comparing

```
python -m paritykit capture --config config.json --out runs/baseline  --label baseline
python -m paritykit capture --config config.json --out runs/candidate --label candidate --base-url http://...
python -m paritykit compare runs/baseline runs/candidate --report parity.md
```

* A control present in the baseline but missing in the candidate is a **problem**.
* A control only in the candidate is a **warning** (`--fail-on-added` makes it a problem).
* A changed label, href, `data-*` value, or `disabled` flag shows up as one removal plus one addition.
* Exit code 1 if there are problems.

## Noise handling

Pages that redirect on load race: whether a background request leaves the browser before the
navigation happens varies from run to run. Treating that as a regression produces false alarms that
train people to ignore the checker.

Two mechanisms, because one is not enough:

1. **Repeats.** Each page is loaded `repeat` times (default 2) in the same session. API calls that appear in
   every load are *stable*; calls that appear in only some are *flaky*. Comparison uses stable sets only and
   lists flaky calls as noise.
2. **Redirecting pages.** With few repeats a racy call can look stable by chance (it escaped twice in a row on one
   side and never on the other). So on any page that redirects on load, API differences are reported as noise,
   not problems. Controls on the page the user lands on are still compared strictly, and so is the landing path,
   unless that was itself unstable across repeats.

The demo app contains a deliberate race so you can see both. (An earlier version of this checker used only
mechanism 1 and produced exactly this false alarm in its own demo.)

When in doubt, run baseline against baseline: any difference it reports is noise by definition.

## Safety

The checker is meant to run against live systems, so it is read-only by construction:

* Every non-GET request to the API prefix is **aborted** unless its action is on
  `read_only_post_allowlist` (login/logout by default). Aborted attempts are recorded, and the two
  runs must attempt the same ones.
* Pages are loaded, not clicked (except the mobile navigation toggle).
* Credentials come from environment variables named in the config. They are never written to the config,
  the captures, or the output.
* Use dedicated test accounts, one per role, with the least privilege that role needs.

## Testing a candidate before it is deployed

`--inject DIR` serves files from `DIR` in place of the backend's response for matching GET paths.
Capture the live site as baseline, capture it again with the candidate injected, and compare, with no
deploy needed. (Injection is unit-tested for path safety; the demo app uses separate server variants
instead, because its pages are rendered server-side.)

## Limits

It sees only what a page load exposes. Controls behind clicks, dialogs, and multi-step flows are not
explored; it complements functional tests and does not replace them.
