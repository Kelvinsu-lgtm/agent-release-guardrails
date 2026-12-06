#!/usr/bin/env python3
"""Render docs/img/*.png from the FAKE demo app only (never from a real system)."""

import json
import os
import sys
import tempfile

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(__file__))

from run_demo import start_app  # noqa: E402


def main():
    from playwright.sync_api import sync_playwright

    out = os.path.join(ROOT, "docs", "img")
    os.makedirs(out, exist_ok=True)
    pw_ = os.urandom(6).hex()
    with tempfile.TemporaryDirectory() as wd:
        uf = os.path.join(wd, "u.json")
        with open(uf, "w") as fh:
            json.dump({"demo_manager": {"password": pw_, "role": "manager"}}, fh)
        procs = []
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                for variant in ("v1", "v2"):
                    proc, port = start_app(variant, uf)
                    procs.append(proc)
                    base = "http://127.0.0.1:%d" % port
                    for name, vp in (("mobile", {"width": 390, "height": 560}), ("desktop", {"width": 1000, "height": 420})):
                        ctx = browser.new_context(viewport=vp)
                        ctx.request.post(base + "/api/login", data=json.dumps(
                            {"username": "demo_manager", "password": pw_}), headers={"Content-Type": "application/json"})
                        page = ctx.new_page()
                        page.goto(base + "/orders")
                        page.wait_for_timeout(500)
                        if name == "mobile" and variant == "v2":
                            page.click("[data-shell-toggle]")
                            page.wait_for_timeout(200)
                        page.screenshot(path=os.path.join(out, "%s-%s.png" % (variant, name)))
                        ctx.close()
                browser.close()
        finally:
            for p in procs:
                p.terminate()
    print("wrote screenshots to", out)


if __name__ == "__main__":
    main()
