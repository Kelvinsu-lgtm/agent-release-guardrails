"""Phase 1: read-only planning. Nothing under the live root is touched."""

import json
import os

from .hashing import sha256_file, sha256_json, tree_manifest
from .package import read_package


class PlanError(Exception):
    pass


def current_release(root):
    link = os.path.join(root, "current")
    if not os.path.islink(link):
        raise PlanError("<root>/current must be a symlink to a release directory (run `init` first)")
    return os.path.realpath(link)


def load_baseline(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if "files" not in data:
        raise PlanError("baseline file has no 'files' key")
    return data["files"]


def build_plan(zip_path, root, baseline_path, expect_zip_sha=None,
               allow_prefixes=None, allow_extensions=None, ignore=()):
    """Compute what a deploy would do and check every pin we can check now.

    Returns (plan, problems). A plan with problems must not be applied.
    """
    problems = []
    zip_sha = sha256_file(zip_path)
    if expect_zip_sha and zip_sha != expect_zip_sha:
        problems.append("zip sha256 does not match the pinned value")

    pkg = read_package(zip_path, allow_prefixes, allow_extensions)
    baseline = load_baseline(baseline_path)
    live_dir = current_release(root)
    live = tree_manifest(live_dir, ignore)

    # 1. The live tree must still be exactly the pinned baseline. If somebody
    #    changed it by hand, the reviewed diff no longer describes reality.
    for path in sorted(set(baseline) | set(live)):
        if baseline.get(path) != live.get(path):
            kind = "missing from live" if path not in live else (
                "unexpected in live" if path not in baseline else "differs from pinned baseline")
            problems.append("baseline drift: %s (%s)" % (path, kind))

    # 2. Classify package contents against the pinned baseline.
    changes = []
    for path in sorted(pkg):
        old = baseline.get(path)
        new = pkg[path]
        if old is None:
            changes.append({"path": path, "action": "add", "before": None, "after": new})
        elif old != new:
            changes.append({"path": path, "action": "modify", "before": old, "after": new})
        else:
            changes.append({"path": path, "action": "unchanged", "before": old, "after": new})
    if not any(c["action"] != "unchanged" for c in changes):
        problems.append("package changes nothing")

    expected = dict(baseline)
    for c in changes:
        expected[c["path"]] = c["after"]

    plan = {
        "zip_sha256": zip_sha,
        "baseline_sha256": sha256_json(baseline),
        "changes": changes,
        "expected_tree_sha256": sha256_json(expected),
        "expected_file_count": len(expected),
    }
    plan["plan_sha256"] = sha256_json({k: v for k, v in plan.items() if k != "plan_sha256"})
    return plan, problems, expected
