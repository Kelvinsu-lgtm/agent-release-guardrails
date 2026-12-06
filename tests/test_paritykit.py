import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

from paritykit.capture import element_key, inject_lookup  # noqa: E402
from paritykit.compare import compare_dirs  # noqa: E402

try:
    import playwright.sync_api  # noqa: F401
    HAVE_PLAYWRIGHT = True
except ImportError:
    HAVE_PLAYWRIGHT = False


def el(text, visible=True, **kw):
    e = {"tag": "button", "text": text, "aria": "", "href": "", "data": {}, "disabled": False, "visible": visible}
    e.update(kw)
    e["key"] = element_key(e)
    return e


def cell(elements, final="/", stable=("GET session",), flaky=(), landing_flaky=False, errors=()):
    return {"final_path": final, "landing_flaky": landing_flaky, "api_stable": list(stable),
            "api_flaky": list(flaky), "errors": list(errors), "nav_opened": False, "elements": elements}


def write_capture(directory, cells, blocked=()):
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "admin__en__desktop.json"), "w") as fh:
        json.dump({"role": "admin", "lang": "en", "viewport": "desktop",
                   "blocked_writes": list(blocked), "cells": cells}, fh)


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = os.path.join(self.tmp.name, "a")
        self.b = os.path.join(self.tmp.name, "b")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmp(self, base_cells, cand_cells, **kw):
        write_capture(self.a, {"/": base_cells})
        write_capture(self.b, {"/": cand_cells})
        return compare_dirs(self.a, self.b, **kw)

    def test_identical_is_clean(self):
        s, p, w, n = self.run_cmp(cell([el("Save")]), cell([el("Save")]))
        self.assertEqual((s["pairs_compared"], p, w, n), (1, [], [], []))

    def test_removed_button_is_a_problem(self):
        _, p, _, _ = self.run_cmp(cell([el("Save"), el("Export")]), cell([el("Save")]))
        self.assertEqual(len(p), 1)
        self.assertIn("REMOVED", p[0])

    def test_added_button_is_warning_unless_strict(self):
        _, p, w, _ = self.run_cmp(cell([el("Save")]), cell([el("Save"), el("New")]))
        self.assertEqual((len(p), len(w)), (0, 1))
        _, p, _, _ = self.run_cmp(cell([el("Save")]), cell([el("Save"), el("New")]), fail_on_added=True)
        self.assertEqual(len(p), 1)

    def test_hidden_elements_are_not_compared(self):
        _, p, _, _ = self.run_cmp(cell([el("Save")]), cell([el("Save"), el("Drawer copy", visible=False)]))
        self.assertEqual(p, [])

    def test_disabled_flag_counts_as_a_change(self):
        _, p, _, _ = self.run_cmp(cell([el("Save")]), cell([el("Save", disabled=True)]))
        self.assertTrue(p)

    def test_flaky_api_call_is_noise_not_a_problem(self):
        base = cell([el("Save")], stable=("GET session",), flaky=("GET notices",))
        cand = cell([el("Save")], stable=("GET session", "GET notices"))
        _, p, _, n = self.run_cmp(base, cand)
        self.assertEqual(p, [])
        self.assertEqual(len(n), 1)

    def test_stable_api_difference_is_a_problem(self):
        _, p, _, _ = self.run_cmp(cell([], stable=("GET session", "GET orders")), cell([], stable=("GET session",)))
        self.assertEqual(len(p), 1)

    def test_api_difference_on_a_redirecting_page_is_noise(self):
        base = cell([], final="/orders", stable=("GET session", "GET notices"))
        cand = cell([], final="/orders", stable=("GET session",))
        _, p, _, n = self.run_cmp(base, cand)  # page key is "/", it landed on /orders
        self.assertEqual(p, [])
        self.assertEqual(len(n), 1)

    def test_landing_change_is_a_problem_unless_unstable(self):
        _, p, _, _ = self.run_cmp(cell([], final="/a"), cell([], final="/b"))
        self.assertEqual(len(p), 1)
        _, p, _, n = self.run_cmp(cell([], final="/a", landing_flaky=True), cell([], final="/b"))
        self.assertEqual((len(p), len(n)), (0, 1))

    def test_new_page_error_is_a_problem(self):
        _, p, _, _ = self.run_cmp(cell([]), cell([], errors=["pageerror: boom"]))
        self.assertEqual(len(p), 1)

    def test_missing_capture_is_a_problem(self):
        write_capture(self.a, {"/": cell([])})
        os.makedirs(self.b)
        _, p, _, _ = compare_dirs(self.a, self.b)
        self.assertEqual(len(p), 1)


class InjectTests(unittest.TestCase):
    def test_lookup_stays_inside_the_directory(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "app.js"), "w") as fh:
                fh.write("x")
            find = inject_lookup(d)
            self.assertTrue(find("/app.js").endswith("app.js"))
            self.assertIsNone(find("/../app.js"))
            self.assertIsNone(find("/missing.js"))
            self.assertIsNone(inject_lookup(None)("/app.js"))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start(variant, users_file):
    port = free_port()
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "demo/app/server.py"), "--variant", variant,
                             "--port", str(port), "--users", users_file], stdout=subprocess.DEVNULL)
    for _ in range(50):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/login" % port, timeout=1)
            return proc, port
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("app did not start")


class BrowserIntegration(unittest.TestCase):
    """Real browser against the fake app: redesign passes, planted regression is caught."""

    def test_v2_passes_and_v2_bad_fails(self):
        from paritykit import config as cfgmod
        from paritykit.capture import capture

        with tempfile.TemporaryDirectory() as wd:
            users = {"t_mgr": {"password": os.urandom(6).hex(), "role": "manager"}}
            os.environ["PARITY_MANAGER_USER"] = "t_mgr"
            os.environ["PARITY_MANAGER_PASSWORD"] = users["t_mgr"]["password"]
            uf = os.path.join(wd, "u.json")
            with open(uf, "w") as fh:
                json.dump(users, fh)
            cfg = cfgmod.load(os.path.join(ROOT, "config.example.json"))
            cfg["roles"] = [r for r in cfg["roles"] if r["name"] == "manager"]
            cfg["pages"] = ["/", "/reports"]
            procs, outs = [], {}
            try:
                for v in ("v1", "v2", "v2-bad"):
                    p, port = start(v, uf)
                    procs.append(p)
                    cfg["base_url"] = "http://127.0.0.1:%d" % port
                    outs[v] = os.path.join(wd, v)
                    self.assertEqual(capture(cfg, outs[v], v, log=lambda m: None), 4)
            finally:
                for p in procs:
                    p.terminate()
            s, probs, _, _ = compare_dirs(outs["v1"], outs["v2"])
            self.assertEqual((s["pairs_compared"], probs), (8, []))
            s, probs, _, _ = compare_dirs(outs["v1"], outs["v2-bad"])
            self.assertEqual(len(probs), 4)  # Export CSV missing x 2 languages x 2 viewports
            self.assertTrue(all("Export" in p for p in probs))


BrowserIntegration = unittest.skipUnless(HAVE_PLAYWRIGHT, "playwright (and its Chromium) not installed")(
    BrowserIntegration)


if __name__ == "__main__":
    unittest.main()
