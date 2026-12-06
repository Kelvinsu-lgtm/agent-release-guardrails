#!/usr/bin/env python3
"""End-to-end demo. Usage: python demo/run_demo.py [parity|release|all]

parity : starts three copies of the fake app (v1 baseline, v2 redesign, v2-bad
         with two planted regressions), captures every role x language x viewport x
         page, and diffs them. Expect: v1 vs v2 passes, v1 vs v2-bad fails.
release: walks the two-phase deploy on a throwaway directory, including the
         refusals (hand-edited live tree, wrong plan pin).
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

ROLES = ["admin", "manager", "driver"]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def start_app(variant, users_file):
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
    raise SystemExit("demo app did not start")


def run_parity(workdir):
    from paritykit import config as cfgmod
    from paritykit.capture import capture
    from paritykit.compare import compare_dirs, render_report

    # Fresh random credentials for fake accounts on every run; nothing is stored in the repo.
    users = {}
    for r in ROLES:
        user, pw = "demo_" + r, os.urandom(8).hex()
        users[user] = {"password": pw, "role": r}
        os.environ["PARITY_%s_USER" % r.upper()] = user
        os.environ["PARITY_%s_PASSWORD" % r.upper()] = pw
    users_file = os.path.join(workdir, "users.json")
    with open(users_file, "w") as fh:
        json.dump(users, fh)

    cfg = cfgmod.load(os.path.join(ROOT, "config.example.json"))
    procs, ports = [], {}
    try:
        for v in ("v1", "v2", "v2-bad"):
            p, port = start_app(v, users_file)
            procs.append(p)
            ports[v] = port
        outs = {}
        for v in ports:
            cfg["base_url"] = "http://127.0.0.1:%d" % ports[v]
            outs[v] = os.path.join(workdir, "captures", v)
            n = capture(cfg, outs[v], v, log=lambda m: None)
            print("captured %-6s : %d files" % (v, n))

        print("\n== baseline (v1 sidebar) vs candidate (v2 top bar + drawer) ==")
        s, probs, warns, noise = compare_dirs(outs["v1"], outs["v2"])
        print("pairs compared: %(pairs_compared)d | problems: %(problems)d | warnings: %(warnings)d | noise: %(noise)d" % s)
        for n in noise[:4]:
            print("  noise  ", n)
        ok1 = not probs

        print("\n== baseline (v1) vs candidate with planted regressions (v2-bad) ==")
        s2, probs2, _, _ = compare_dirs(outs["v1"], outs["v2-bad"])
        print("pairs compared: %(pairs_compared)d | problems: %(problems)d | warnings: %(warnings)d | noise: %(noise)d" % s2)
        for p in probs2:
            print("  PROBLEM", p)
        with open(os.path.join(workdir, "parity-report.md"), "w") as fh:
            fh.write(render_report(s2, probs2, [], []))
        expected_bad = any("Export CSV" in p for p in probs2) and any("Add user" in p for p in probs2)
        ok = ok1 and expected_bad and s["pairs_compared"] == 48
        print("\nRESULT:", "PASS (v2 clean, v2-bad caught)" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        for p in procs:
            p.terminate()


def run_release(workdir):
    py = [sys.executable, "-m", "releasekit"]
    env = dict(os.environ, PYTHONPATH=ROOT)

    def rk(*args, expect=0):
        r = subprocess.run(py + list(args), cwd=ROOT, env=env, capture_output=True, text=True)
        out = (r.stdout + r.stderr).rstrip()
        print("$ releasekit " + " ".join(os.path.basename(a) if os.sep in a else a for a in args))
        print("\n".join("    " + line for line in out.splitlines()))
        assert r.returncode == expect, "expected exit %d, got %d" % (expect, r.returncode)
        return r.stdout

    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)

    src, pkg = os.path.join(workdir, "src"), os.path.join(workdir, "pkg")
    live, base = os.path.join(workdir, "live"), os.path.join(workdir, "baseline.json")
    zp, plan, rep = (os.path.join(workdir, n) for n in ("release.zip", "plan.json", "report.json"))
    write(src + "/index.html", "<h1>v1</h1>")
    write(src + "/app.js", "console.log('v1')")
    write(pkg + "/index.html", "<h1>v2</h1>")
    write(pkg + "/extra.css", "body{margin:0}")

    print("--- setup: live root with one release, pinned baseline")
    rk("init", "--root", live, "--source", src)
    rk("pin", "--root", live, "--out", base)
    print("\n--- build the package")
    out = rk("pack", "--source", pkg, "--out", zp)
    zip_sha = out.split("zip sha256:")[1].split()[0]
    print("\n--- phase 1: plan (read-only). The reviewer pins the plan hash.")
    out = rk("plan", "--zip", zp, "--root", live, "--baseline", base, "--out", plan, "--expect-zip-sha", zip_sha)
    plan_sha = out.split("plan sha256:")[1].split()[0]
    print("\n--- refusal 1: apply with a plan hash nobody reviewed")
    rk("apply", "--zip", zp, "--root", live, "--baseline", base, "--plan", plan,
       "--expect-plan-sha", "0" * 64, "--report", rep, expect=2)
    print("\n--- refusal 2: somebody hand-edits the live tree after review")
    cur = os.path.realpath(os.path.join(live, "current"))
    os.unlink(os.path.join(cur, "app.js"))
    write(os.path.join(cur, "app.js"), "console.log('hand edit')")
    rk("apply", "--zip", zp, "--root", live, "--baseline", base, "--plan", plan,
       "--expect-plan-sha", plan_sha, "--report", rep, expect=2)
    print("\n--- restore the pinned state and apply for real")
    os.unlink(os.path.join(cur, "app.js"))
    write(os.path.join(cur, "app.js"), "console.log('v1')")
    rk("apply", "--zip", zp, "--root", live, "--baseline", base, "--plan", plan,
       "--expect-plan-sha", plan_sha, "--report", rep)
    print("\n--- audit: live tree equals the new pinned baseline")
    rk("verify", "--root", live, "--baseline", base)
    print("\nRESULT: PASS")
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    rc = 0
    with tempfile.TemporaryDirectory() as wd:
        if mode in ("release", "all"):
            rc |= run_release(os.path.join(wd, "release"))
            print()
        if mode in ("parity", "all"):
            os.makedirs(os.path.join(wd, "parity"))
            rc |= run_parity(os.path.join(wd, "parity"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
