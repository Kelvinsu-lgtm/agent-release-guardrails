"""Diff two capture directories. Returns (summary dict, problems, warnings, noise)."""

import json
import os
from collections import Counter


def _load(d):
    out = {}
    for name in sorted(os.listdir(d)):
        if name.endswith(".json"):
            with open(os.path.join(d, name), encoding="utf-8") as fh:
                out[name] = json.load(fh)
    return out


def _visible_multiset(cell):
    return Counter(e["key"] for e in cell["elements"] if e["visible"])


def compare_dirs(base_dir, cand_dir, fail_on_added=False):
    base, cand = _load(base_dir), _load(cand_dir)
    problems, warnings, noise = [], [], []
    pairs = 0

    for name in sorted(set(base) | set(cand)):
        if name not in base or name not in cand:
            problems.append("%s: capture exists on one side only" % name)
            continue
        b, c = base[name], cand[name]
        if b["blocked_writes"] != c["blocked_writes"]:
            problems.append("%s: blocked write attempts differ %s vs %s" % (name, b["blocked_writes"], c["blocked_writes"]))
        for page in sorted(set(b["cells"]) | set(c["cells"])):
            if page not in b["cells"] or page not in c["cells"]:
                problems.append("%s %s: page captured on one side only" % (name, page))
                continue
            pairs += 1
            bc, cc = b["cells"][page], c["cells"][page]
            where = "%s %s" % (name[:-5], page)

            # landing page / redirect target
            if bc["final_path"] != cc["final_path"]:
                if bc["landing_flaky"] or cc["landing_flaky"]:
                    noise.append("%s: landing differs but is unstable across repeats" % where)
                else:
                    problems.append("%s: landing %s -> %s" % (where, bc["final_path"], cc["final_path"]))

            # visible buttons / links / menus
            bm, cm = _visible_multiset(bc), _visible_multiset(cc)
            for k in sorted((bm - cm).elements()):
                problems.append("%s: REMOVED %s" % (where, k))
            for k in sorted((cm - bm).elements()):
                (problems if fail_on_added else warnings).append("%s: ADDED %s" % (where, k))

            # callable APIs. Two kinds of noise are separated from real differences:
            #  * calls seen in only some of the repeated loads (flaky) on either side
            #  * any difference on a page that redirects on load: whether a background
            #    request escapes before the navigation is a coin flip, so a call can look
            #    "stable" in a couple of repeats by chance
            flaky = set(bc["api_flaky"]) | set(cc["api_flaky"])
            bs, cs = set(bc["api_stable"]) - flaky, set(cc["api_stable"]) - flaky
            redirects = bc["final_path"] != page or cc["final_path"] != page
            for a in sorted(bs - cs):
                if redirects:
                    noise.append("%s: API call differs on a redirecting page, ignored: %s" % (where, a))
                else:
                    problems.append("%s: API call no longer made: %s" % (where, a))
            for a in sorted(cs - bs):
                if redirects:
                    noise.append("%s: API call differs on a redirecting page, ignored: %s" % (where, a))
                else:
                    problems.append("%s: new API call: %s" % (where, a))
            for a in sorted(flaky):
                noise.append("%s: timing-dependent API call ignored: %s" % (where, a))

            # page errors that only the candidate has
            for e in sorted(set(cc["errors"]) - set(bc["errors"])):
                problems.append("%s: new page error: %s" % (where, e))

    summary = {"pairs_compared": pairs, "problems": len(problems), "warnings": len(warnings), "noise": len(noise)}
    return summary, problems, warnings, noise


def render_report(summary, problems, warnings, noise):
    lines = ["# Parity report", "",
             "- pairs compared: %d" % summary["pairs_compared"],
             "- problems: %d" % summary["problems"],
             "- warnings (additions): %d" % summary["warnings"],
             "- noise (ignored, timing-dependent): %d" % summary["noise"], ""]
    for title, items in (("Problems", problems), ("Warnings", warnings), ("Noise", noise)):
        if items:
            lines += ["## " + title, ""] + ["- " + i for i in items] + [""]
    return "\n".join(lines)
