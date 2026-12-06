import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from releasekit import cli  # noqa: E402
from releasekit.hashing import sha256_file, tree_manifest  # noqa: E402
from releasekit.package import PackageError, read_package  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


class Env:
    """A throwaway live root, baseline and package workspace."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.src = os.path.join(t, "src")
        write(os.path.join(self.src, "index.html"), "v1")
        write(os.path.join(self.src, "app/main.js"), "console.log(1)")
        self.root = os.path.join(t, "live")
        self.baseline = os.path.join(t, "baseline.json")
        self.pkg_dir = os.path.join(t, "pkg")
        self.zip = os.path.join(t, "pkg.zip")
        self.plan = os.path.join(t, "plan.json")
        self.report = os.path.join(t, "report.json")
        assert cli.main(["init", "--root", self.root, "--source", self.src]) in (0, None)
        assert cli.main(["pin", "--root", self.root, "--out", self.baseline]) in (0, None)

    def make_package(self, files):
        for rel, text in files.items():
            write(os.path.join(self.pkg_dir, rel), text)
        cli.main(["pack", "--source", self.pkg_dir, "--out", self.zip])

    def plan_sha(self):
        with open(self.plan) as fh:
            return json.load(fh)["plan_sha256"]

    def run_plan(self, **kw):
        args = ["plan", "--zip", self.zip, "--root", self.root, "--baseline", self.baseline, "--out", self.plan]
        if kw.get("expect_zip_sha"):
            args += ["--expect-zip-sha", kw["expect_zip_sha"]]
        return cli.main(args)

    def run_apply(self, plan_sha=None):
        return cli.main(["apply", "--zip", self.zip, "--root", self.root, "--baseline", self.baseline,
                         "--plan", self.plan, "--expect-plan-sha", plan_sha or self.plan_sha(),
                         "--report", self.report])

    def live_text(self, rel):
        with open(os.path.join(self.root, "current", rel)) as fh:
            return fh.read()


class ReleaseKitTests(unittest.TestCase):
    def setUp(self):
        self.env = Env()

    def tearDown(self):
        self.env.tmp.cleanup()

    def test_happy_path_swaps_and_repins(self):
        e = self.env
        e.make_package({"index.html": "v2", "new.txt": "hello"})
        self.assertEqual(e.run_plan(), 0)
        before_release = os.path.realpath(os.path.join(e.root, "current"))
        self.assertEqual(e.run_apply(), 0)
        self.assertEqual(e.live_text("index.html"), "v2")
        self.assertEqual(e.live_text("app/main.js"), "console.log(1)")  # untouched file kept
        # previous release is still on disk and unchanged
        with open(os.path.join(before_release, "index.html")) as fh:
            self.assertEqual(fh.read(), "v1")
        # baseline was promoted: verify passes against the new live tree
        self.assertEqual(cli.main(["verify", "--root", e.root, "--baseline", e.baseline]), 0)

    def test_wrong_zip_pin_is_a_problem(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        self.assertEqual(e.run_plan(expect_zip_sha="0" * 64), 1)

    def test_baseline_drift_blocks_plan_and_apply(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        self.assertEqual(e.run_plan(), 0)
        sha = e.plan_sha()
        # somebody edits the live tree by hand after review
        cur = os.path.realpath(os.path.join(e.root, "current"))
        os.unlink(os.path.join(cur, "app/main.js"))
        write(os.path.join(cur, "app/main.js"), "hand edit")
        self.assertEqual(e.run_plan(), 1)
        self.assertEqual(e.run_apply(plan_sha=sha), 2)
        self.assertEqual(e.live_text("index.html"), "v1")  # nothing changed

    def test_apply_needs_the_pinned_plan_hash(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        e.run_plan()
        self.assertEqual(e.run_apply(plan_sha="f" * 64), 2)
        self.assertEqual(e.live_text("index.html"), "v1")

    def test_zip_swapped_after_review_is_refused(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        e.run_plan()
        sha = e.plan_sha()
        with zipfile.ZipFile(e.zip, "w") as zf:
            zf.writestr("index.html", "evil")
        self.assertEqual(e.run_apply(plan_sha=sha), 2)
        self.assertEqual(e.live_text("index.html"), "v1")

    def test_lock_blocks_concurrent_deploy(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        e.run_plan()
        write(os.path.join(e.root, ".deploy.lock"), "123")
        self.assertEqual(e.run_apply(), 2)

    def test_post_switch_failure_stops_and_does_not_roll_back(self):
        e = self.env
        e.make_package({"index.html": "v2"})
        e.run_plan()
        from releasekit import apply as apply_mod

        real = apply_mod.tree_manifest
        calls = {"n": 0}

        def flaky(root, ignore=()):
            calls["n"] += 1
            out = real(root, ignore)
            if calls["n"] == 2:  # first call verifies staging, second is the post-switch read
                out["index.html"] = "0" * 64
            return out

        apply_mod.tree_manifest = flaky
        try:
            code = e.run_apply()
        finally:
            apply_mod.tree_manifest = real
        self.assertEqual(code, 3)
        with open(e.report) as fh:
            rep = json.load(fh)
        self.assertIn("NOT rolled back", rep["message"])
        self.assertIn("previous_release", rep)
        self.assertEqual(e.live_text("index.html"), "v2")  # still switched: no automatic rollback

    def test_unsafe_zip_paths_rejected(self):
        e = self.env
        for bad in ("../escape.txt", "/abs.txt", "a/../../b.txt"):
            with zipfile.ZipFile(e.zip, "w") as zf:
                zf.writestr(bad, "x")
            with self.assertRaises(PackageError):
                read_package(e.zip)

    def test_prefix_allowlist(self):
        e = self.env
        with zipfile.ZipFile(e.zip, "w") as zf:
            zf.writestr("config/private-ish.txt", "x")
        with self.assertRaises(PackageError):
            read_package(e.zip, allow_prefixes=["app/"])

    def test_pack_is_reproducible(self):
        e = self.env
        write(os.path.join(e.pkg_dir, "a.txt"), "a")
        cli.main(["pack", "--source", e.pkg_dir, "--out", e.zip])
        first = sha256_file(e.zip)
        cli.main(["pack", "--source", e.pkg_dir, "--out", e.zip])
        self.assertEqual(first, sha256_file(e.zip))

    def test_tree_manifest_refuses_symlinks(self):
        e = self.env
        os.symlink("index.html", os.path.join(e.src, "link"))
        with self.assertRaises(ValueError):
            tree_manifest(e.src)


if __name__ == "__main__":
    unittest.main()
