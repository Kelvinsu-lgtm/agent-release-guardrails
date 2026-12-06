"""Capture what each role can see and call. Read-only by construction.

Safety rails:
  * every non-GET request to the API prefix is aborted unless its action is on
    the read-only allowlist (login/logout by default); blocked actions are logged
  * credentials are read from environment variables and never printed or stored
  * pages are only loaded, never clicked (except the optional mobile nav toggle)
"""

import json
import mimetypes
import os
from urllib.parse import urlparse

from . import config as cfgmod

ENUM_JS = r"""
([ignoreSel, memberAttr, lang]) => {
  const sel = 'button, a[href], [role="tab"], [role="button"], [role="menuitem"], select, input[type="submit"], summary';
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (ignoreSel && el.closest(ignoreSel)) continue;
    const data = {};
    for (const a of el.attributes) if (a.name.startsWith('data-')) data[a.name] = a.value;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    const visible = r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !el.closest('[hidden]');
    const c = el.cloneNode(true);
    if (memberAttr) c.querySelectorAll('[' + memberAttr + ']:not([' + memberAttr + '="' + lang + '"])').forEach(n => n.remove());
    c.querySelectorAll('script, style, [hidden]').forEach(n => n.remove());
    out.push({tag: el.tagName.toLowerCase(), text: norm(c.textContent).slice(0, 80),
      aria: el.getAttribute('aria-label') || '', href: el.getAttribute('href') || '', data,
      disabled: !!el.disabled, visible});
  }
  return out;
}
"""


def element_key(e):
    data = json.dumps(e["data"], sort_keys=True, ensure_ascii=False)
    return "%s|%s|%s|%s|%s|dis=%s" % (e["tag"], e["text"], e["aria"], e["href"], data, e["disabled"])


def inject_lookup(inject_dir):
    """Map a request path to a local file, so a candidate can be tested against
    a live backend without deploying it. Returns a function path -> file or None."""
    root = os.path.realpath(inject_dir) if inject_dir else None

    def find(url_path):
        if not root:
            return None
        rel = url_path.lstrip("/")
        if not rel or ".." in rel.split("/"):
            return None
        full = os.path.realpath(os.path.join(root, rel))
        if full.startswith(root + os.sep) and os.path.isfile(full):
            return full
        return None

    return find


class Recorder:
    def __init__(self, prefix):
        self.prefix = prefix
        self.api = []
        self.blocked = []
        self.errors = []

    def action(self, url):
        path = urlparse(url).path
        i = path.find(self.prefix)
        return path[i + len(self.prefix):] if i >= 0 else None


def _install_routes(ctx, rec, allow, find_inject):
    def handler(route):
        req = route.request
        act = rec.action(req.url)
        if act is not None and req.method != "GET" and act not in allow:
            rec.blocked.append(req.method + " " + act)
            return route.abort()
        if req.method == "GET" and find_inject:
            f = find_inject(urlparse(req.url).path)
            if f:
                ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
                with open(f, "rb") as fh:
                    return route.fulfill(status=200, body=fh.read(), headers={"Content-Type": ctype})
        return route.fallback()

    ctx.route("**/*", handler)


def _login(ctx, cfg, user, pw):
    lg = cfg["login"]
    base = cfg["base_url"].rstrip("/")
    headers = {"Content-Type": "application/json", "Origin": base}
    if lg["csrf_session_key"]:
        sess = ctx.request.get(base + lg["session_path"]).json()
        headers[lg["csrf_header"]] = (sess.get("data") or sess).get(lg["csrf_session_key"], "")
    resp = ctx.request.post(base + lg["path"], data=json.dumps({lg["username_field"]: user, lg["password_field"]: pw}),
                            headers=headers)
    return resp.status


def _load_once(ctx, cfg, url, lang, mobile, ignore_sel, find_inject):
    rec = Recorder(cfg["api_path_prefix"])
    page = ctx.new_page()
    page.on("request", lambda r: rec.api.append(r.method + " " + rec.action(r.url))
            if rec.action(r.url) is not None else None)
    page.on("pageerror", lambda e: rec.errors.append("pageerror: " + str(e)[:120]))
    try:
        page.goto(url, wait_until="load", timeout=20000)
    except Exception as exc:  # navigation interrupted by a redirect is normal
        if "interrupted" not in str(exc).lower():
            rec.errors.append("goto: " + str(exc)[:120])
    page.wait_for_timeout(cfg["settle_ms"])
    final = urlparse(page.url).path
    opened = False
    sel = cfg["mobile_open_nav_selector"]
    if mobile and sel:
        try:
            tgt = page.locator(sel).first
            if tgt.count() and tgt.is_visible():
                tgt.click(timeout=2000)
                page.wait_for_timeout(150)
                opened = True
        except Exception as exc:
            rec.errors.append("nav-open: " + str(exc)[:80])
    elements = []
    try:
        elements = page.evaluate(ENUM_JS, [ignore_sel, cfg["language"]["member_attr"], lang])
    except Exception as exc:
        rec.errors.append("enumerate: " + str(exc)[:80])
    page.close()
    return {"final_path": final, "api": rec.api, "errors": rec.errors, "nav_opened": opened,
            "elements": elements}, rec


def capture(cfg, out_dir, label, only_roles=None, inject_dir=None, log=print):
    from playwright.sync_api import sync_playwright

    os.makedirs(out_dir, exist_ok=True)
    allow = set(cfg["read_only_post_allowlist"])
    ignore_sel = ", ".join(cfg["ignore_selectors"])
    find_inject = inject_lookup(inject_dir) if inject_dir else None
    written = 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for role in cfg["roles"]:
                if only_roles and role["name"] not in only_roles:
                    continue
                user, pwd = cfgmod.credentials(role)
                for lang in cfg["language"]["languages"]:
                    for vp_name, vp in cfg["viewports"].items():
                        ctx = browser.new_context(viewport=vp)
                        ctx.add_init_script("try{localStorage.setItem(%s,%s)}catch(e){}" % (
                            json.dumps(cfg["language"]["storage_key"]), json.dumps(lang)))
                        blocked_all = []
                        rec0 = Recorder(cfg["api_path_prefix"])
                        _install_routes(ctx, rec0, allow, find_inject)
                        status = _login(ctx, cfg, user, pwd)
                        if status != 200:
                            raise SystemExit("login failed for role %s (HTTP %s)" % (role["name"], status))
                        cells = {}
                        for page_path in cfg["pages"]:
                            url = cfg["base_url"].rstrip("/") + page_path
                            runs = []
                            for _ in range(max(1, cfg["repeat"])):
                                run, _rec = _load_once(ctx, cfg, url, lang, vp_name == "mobile", ignore_sel, find_inject)
                                runs.append(run)
                            first = runs[0]
                            api_sets = [set(r["api"]) for r in runs]
                            stable = set.intersection(*api_sets)
                            flaky = set.union(*api_sets) - stable
                            landing_flaky = len({r["final_path"] for r in runs}) > 1
                            cells[page_path] = {
                                "final_path": first["final_path"], "landing_flaky": landing_flaky,
                                "api_stable": sorted(stable), "api_flaky": sorted(flaky),
                                "errors": sorted({e for r in runs for e in r["errors"]}),
                                "nav_opened": first["nav_opened"],
                                "elements": [dict(e, key=element_key(e)) for e in first["elements"]],
                            }
                        blocked_all = sorted(set(rec0.blocked))
                        ctx.close()
                        fname = "%s__%s__%s.json" % (role["name"], lang, vp_name)
                        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as fh:
                            json.dump({"label": label, "role": role["name"], "lang": lang, "viewport": vp_name,
                                       "blocked_writes": blocked_all, "cells": cells}, fh, indent=1, sort_keys=True)
                        written += 1
                        log("captured %s" % fname)
        finally:
            browser.close()
    return written
