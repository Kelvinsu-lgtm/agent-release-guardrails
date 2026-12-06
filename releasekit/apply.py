"""Phase 2: apply a pinned plan.

Order of operations and the failure policy:

  1. take an exclusive lock (no concurrent deploys)
  2. re-run phase 1 and require the identical plan hash (nothing moved since review)
  3. build releases/<id> next to the live release (hardlinks + overlay), verify every
     file of the new tree against the expected manifest
  4. atomically repoint `current` (rename of a temp symlink over it)
  5. re-hash the tree through `current` and compare with the expected manifest
  6. only then promote the new manifest to be the pinned baseline

Failure before step 4: nothing live changed, exit 2.
Failure after step 4: STOP AND REPORT (exit 3). No automatic rollback. The previous
release directory is kept and named in the report so a human decides.
"""

import datetime
import json
import os
import shutil
import zipfile

from .hashing import sha256_bytes, tree_manifest
from .plan import PlanError, build_plan, current_release

EXIT_PRE_SWITCH = 2
EXIT_POST_SWITCH = 3


class Lock:
    def __init__(self, root):
        self.path = os.path.join(root, ".deploy.lock")
        self.fd = None

    def __enter__(self):
        try:
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise PlanError("another deploy holds the lock: " + self.path)
        os.write(self.fd, str(os.getpid()).encode())
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass


def _link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _atomic_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def apply_plan(zip_path, root, baseline_path, plan_path, expect_plan_sha,
               allow_prefixes=None, allow_extensions=None, ignore=(), report_path=None):
    """Returns (exit_code, report dict)."""
    report = {"started_utc": _now(), "steps": [], "ok": False}

    def step(msg):
        report["steps"].append(msg)

    try:
        with open(plan_path, encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError) as exc:
        return _finish(report, report_path, EXIT_PRE_SWITCH, "cannot read plan: %s" % exc)
    if saved.get("plan_sha256") != expect_plan_sha:
        return _finish(report, report_path, EXIT_PRE_SWITCH,
                       "plan file hash is not the pinned plan hash; refusing")

    try:
        with Lock(root):
            step("lock acquired")
            plan, problems, expected = build_plan(
                zip_path, root, baseline_path, saved["zip_sha256"],
                allow_prefixes, allow_extensions, ignore)
            if problems:
                return _finish(report, report_path, EXIT_PRE_SWITCH,
                               "re-validation failed: " + "; ".join(problems))
            if plan["plan_sha256"] != expect_plan_sha:
                return _finish(report, report_path, EXIT_PRE_SWITCH,
                               "recomputed plan differs from the pinned plan")
            step("re-validation matched pinned plan")

            prev = current_release(root)
            release_id = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S") \
                + "-" + expect_plan_sha[:8]
            new_dir = os.path.join(root, "releases", release_id)
            if os.path.exists(new_dir):
                return _finish(report, report_path, EXIT_PRE_SWITCH, "release dir already exists")

            # 3. stage
            try:
                _stage(prev, new_dir, zip_path, plan)
                staged = tree_manifest(new_dir, ignore)
                if staged != expected:
                    raise PlanError("staged tree does not match expected manifest")
            except Exception as exc:
                shutil.rmtree(new_dir, ignore_errors=True)
                return _finish(report, report_path, EXIT_PRE_SWITCH, "staging failed: %s" % exc)
            step("staged " + release_id + " and verified %d files" % len(staged))

            # 4. atomic switch
            link = os.path.join(root, "current")
            tmp_link = link + ".next"
            if os.path.lexists(tmp_link):
                os.unlink(tmp_link)
            os.symlink(os.path.join("releases", release_id), tmp_link)
            os.replace(tmp_link, link)
            step("switched current -> releases/" + release_id)
            report["previous_release"] = os.path.relpath(prev, root)
            report["new_release"] = os.path.join("releases", release_id)

            # 5. post-switch verification. From here on: stop and report, never roll back.
            try:
                live = tree_manifest(link, ignore)
            except Exception as exc:
                return _finish(report, report_path, EXIT_POST_SWITCH,
                               "POST-SWITCH hashing failed: %s. NOT rolled back." % exc)
            wrong = sorted(p for p in set(live) | set(expected) if live.get(p) != expected.get(p))
            if wrong:
                report["mismatched_files"] = wrong
                return _finish(report, report_path, EXIT_POST_SWITCH,
                               "POST-SWITCH mismatch on %d file(s). NOT rolled back; "
                               "previous release kept for a human decision." % len(wrong))
            step("post-switch verification passed")

            # 6. promote baseline
            new_baseline = {"files": expected, "release": release_id}
            _atomic_write(baseline_path, (json.dumps(new_baseline, indent=2, sort_keys=True) + "\n").encode())
            step("baseline pin updated")
    except PlanError as exc:
        return _finish(report, report_path, EXIT_PRE_SWITCH, str(exc))

    report["ok"] = True
    return _finish(report, report_path, 0, "deployed")


def _stage(prev_dir, new_dir, zip_path, plan):
    os.makedirs(new_dir)
    for base, dirs, files in os.walk(prev_dir):
        rel_base = os.path.relpath(base, prev_dir)
        for d in dirs:
            os.makedirs(os.path.join(new_dir, rel_base, d), exist_ok=True)
        for f in files:
            _link_or_copy(os.path.join(base, f), os.path.join(new_dir, rel_base, f))
    with zipfile.ZipFile(zip_path) as zf:
        for c in plan["changes"]:
            if c["action"] == "unchanged":
                continue
            data = zf.read(c["path"])
            if sha256_bytes(data) != c["after"]:
                raise PlanError("package member changed while staging: " + c["path"])
            _atomic_write(os.path.join(new_dir, c["path"]), data)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _finish(report, report_path, code, message):
    report["finished_utc"] = _now()
    report["message"] = message
    report["exit_code"] = code
    if report_path:
        _atomic_write(report_path, (json.dumps(report, indent=2) + "\n").encode())
    return code, report
