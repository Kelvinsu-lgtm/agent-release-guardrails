#!/usr/bin/env python3
"""A tiny FAKE multi-role web app used to demonstrate the parity checker.

Roles: admin, manager, driver. Pages: /, /orders, /reports, /settings.
Two UI shells share identical behaviour:
  --variant v1       sidebar navigation (the "live" baseline)
  --variant v2       top bar + drawer navigation (the "candidate" redesign)
  --variant v2-bad   like v2 but with two deliberate regressions the checker must catch
Standard library only. Data is made up.
"""

import argparse
import json
import os
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROLE_PAGES = {
    "admin": ["/", "/orders", "/reports", "/settings"],
    "manager": ["/", "/orders", "/reports"],
    "driver": ["/", "/orders"],
}
ROLE_LANDING = {"admin": "/", "manager": "/", "driver": "/orders"}

STR = {
    "nav_home": ("Home", "Inicio"),
    "nav_orders": ("Orders", "Pedidos"),
    "nav_reports": ("Reports", "Informes"),
    "nav_settings": ("Settings", "Ajustes"),
    "nav_logout": ("Log out", "Salir"),
    "refresh": ("Refresh", "Actualizar"),
    "quick_add": ("Quick add", "Alta rápida"),
    "new_order": ("New order", "Nuevo pedido"),
    "cancel_order": ("Cancel order", "Cancelar pedido"),
    "mark_done": ("Mark delivered", "Marcar entregado"),
    "export": ("Export CSV", "Exportar CSV"),
    "print": ("Print", "Imprimir"),
    "save": ("Save", "Guardar"),
    "add_user": ("Add user", "Añadir usuario"),
    "menu": ("Menu", "Menú"),
}


def t(key):
    en, es = STR[key]
    return '<span data-lang="en">%s</span><span data-lang="es">%s</span>' % (en, es)


def aria(key):
    return STR[key][0]


BASE_CSS = """
*{box-sizing:border-box}body{margin:0;font:15px system-ui,sans-serif;color:#1d2433;background:#f5f6f8}
html[lang=en] [data-lang=es],html[lang=es] [data-lang=en]{display:none}
button,select{font:inherit;padding:8px 14px;border-radius:6px;border:1px solid #c5cad6;background:#fff;cursor:pointer}
button.primary{background:#2457d6;color:#fff;border-color:#2457d6}
main{padding:20px}h1{margin:0 0 14px;font-size:22px}
table{border-collapse:collapse;width:100%;background:#fff}td,th{padding:8px 10px;border-bottom:1px solid #e3e6ee;text-align:left}
.row{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}
a.nav{display:block;padding:10px 14px;color:inherit;text-decoration:none;border-radius:6px}
"""
V1_CSS = """
.shell{display:flex;min-height:100vh}.side{width:200px;background:#fff;border-right:1px solid #dde1ea;padding:12px}
.content{flex:1}
"""
V1_CSS_SMALL = ".shell{display:block}.side{width:auto;border-right:0;border-bottom:1px solid #dde1ea}"
V2_CSS = """
.top{display:flex;align-items:center;gap:10px;background:#fff;border-bottom:1px solid #dde1ea;padding:10px 16px}
.top nav.inline{display:flex;gap:4px;margin-left:12px}.top [data-shell-toggle]{display:none}
.drawer{display:none}
"""
V2_CSS_SMALL = (".top nav.inline{display:none}.top [data-shell-toggle]{display:inline-block}"
                ".drawer.open{display:block;background:#fff;border-bottom:1px solid #dde1ea;padding:8px 12px}")

PAGE_JS = """
const KEY='demo-lang';
document.documentElement.lang=localStorage.getItem(KEY)||'en';
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function api(p,o){const r=await fetch('/api/'+p,o);return r.ok?r.json():null}
function wireShell(){
  const tg=document.querySelector('[data-shell-toggle]'),dr=document.querySelector('.drawer');
  if(tg&&dr)tg.addEventListener('click',()=>dr.classList.toggle('open'));
  const lo=document.querySelector('[data-action=logout]');
  if(lo)lo.addEventListener('click',async()=>{await api('logout',{method:'POST'});location.href='/login'});
}
async function boot(){
  wireShell();
  const s=await api('session');
  if(!s||!s.user){location.href='/login';return}
  const pages=s.pages,here=location.pathname;
  if(!pages.includes(here)){location.replace(s.landing);return}
  if(here==='/'&&s.landing!=='/'){
    // Deliberate race: the notice fetch and the redirect timer compete, so some
    // runs record the extra API call and some do not. Real apps have these too.
    setTimeout(()=>api('notices'),Math.random()*80);
    await sleep(40);location.replace(s.landing);return;
  }
  const feeds={'/':['orders'],'/orders':['orders'],'/reports':['reports'],'/settings':['settings']}[here]||[];
  for(const f of feeds){const d=await api(f);const el=document.querySelector('[data-feed]');
    if(el&&d)el.textContent=JSON.stringify(d.rows||d.items||[]).length+' bytes of fake data'}
}
boot();
"""


def nav_items(role):
    labels = {"/": "nav_home", "/orders": "nav_orders", "/reports": "nav_reports", "/settings": "nav_settings"}
    return [(p, labels[p]) for p in ROLE_PAGES[role]]


def page_body(role, path):
    b = []
    if path == "/":
        b.append("<h1>%s</h1>" % t("nav_home"))
        b.append('<div class="row"><button class="primary" data-action="refresh">%s</button>'
                 '<button data-action="quick-add">%s</button></div>' % (t("refresh"), t("quick_add")))
    elif path == "/orders":
        b.append("<h1>%s</h1>" % t("nav_orders"))
        b.append('<div class="row"><select aria-label="Status filter"><option>All</option><option>Open</option></select>')
        if role in ("admin", "manager"):
            b.append('<button class="primary" data-action="new-order">%s</button>' % t("new_order"))
        if role == "admin":
            b.append('<button data-action="cancel-order">%s</button>' % t("cancel_order"))
        if role == "driver":
            b.append('<button class="primary" data-action="mark-done">%s</button>' % t("mark_done"))
        b.append("</div>")
    elif path == "/reports":
        b.append("<h1>%s</h1>" % t("nav_reports"))
        b.append('<div class="row"><button data-action="export">%s</button><button data-action="print">%s</button></div>'
                 % (t("export"), t("print")))
    elif path == "/settings":
        b.append("<h1>%s</h1>" % t("nav_settings"))
        b.append('<div class="row"><button class="primary" data-action="save">%s</button>'
                 '<button data-action="add-user">%s</button></div>' % (t("save"), t("add_user")))
    b.append('<p data-feed="1"></p>')
    return "".join(b)


def render(variant, role, path):
    items = nav_items(role)
    body = page_body(role, path)
    if variant == "v2-bad" and role == "manager" and path == "/reports":
        # Regression 1: managers lose the Export button on reports.
        body = body.replace('<button data-action="export">%s</button>' % t("export"), "")
    if variant == "v2-bad" and role == "admin" and path == "/settings":
        # Regression 2: "Add user" ships disabled for admins.
        body = body.replace('<button data-action="add-user">', '<button data-action="add-user" disabled>')
    links = "".join('<a class="nav" href="%s">%s</a>' % (p, t(k)) for p, k in items)
    logout = '<button data-action="logout">%s</button>' % t("nav_logout")
    if variant == "v1":
        shell = ('<div class="shell"><aside class="side" data-shell="side">%s%s</aside>'
                 '<div class="content"><main>%s</main></div></div>' % (links, logout, body))
        css, small = BASE_CSS + V1_CSS, V1_CSS_SMALL
    else:
        toggle = '<button data-shell-toggle aria-label="%s">☰</button>' % aria("menu")
        shell = ('<header class="top" data-shell="top">%s<nav class="inline">%s</nav>%s</header>'
                 '<div class="drawer" data-shell="drawer">%s</div><main>%s</main>'
                 % (toggle, links, logout, links, body))
        css, small = BASE_CSS + V2_CSS, V2_CSS_SMALL
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Demo ops app</title><style>%s</style><style media="(max-width:700px)">%s</style></head>'
            '<body>%s<script>%s</script></body></html>' % (css, small, shell, PAGE_JS))


LOGIN_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Sign in</title></head><body>
<main><h1>Sign in</h1><p>Demo only. Fake accounts.</p></main></body></html>"""


class App:
    def __init__(self, variant, users):
        self.variant = variant
        self.users = users  # {username: {"password":..., "role":...}}
        self.sessions = {}


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _user(self):
            c = SimpleCookie(self.headers.get("Cookie", ""))
            sid = c.get("sid")
            return app.sessions.get(sid.value) if sid else None

        def _send(self, code, body, ctype="application/json", extra=None):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            u = self._user()
            if path.startswith("/api/"):
                return self._api_get(path[5:], u)
            if path == "/login":
                return self._send(200, LOGIN_HTML, "text/html")
            if path in ("/", "/orders", "/reports", "/settings"):
                if not u:
                    return self._send(302, "", "text/plain", {"Location": "/login"})
                return self._send(200, render(app.variant, u["role"], path), "text/html")
            self._send(404, "not found", "text/plain")

        def _api_get(self, name, u):
            if name == "session":
                if not u:
                    return self._send(200, json.dumps({"user": None}))
                return self._send(200, json.dumps({
                    "user": u["name"], "role": u["role"], "pages": ROLE_PAGES[u["role"]],
                    "landing": ROLE_LANDING[u["role"]]}))
            if not u:
                return self._send(401, "{}")
            need = {"orders": ("admin", "manager", "driver"), "reports": ("admin", "manager"),
                    "settings": ("admin",), "notices": ("admin", "manager", "driver")}
            if name not in need or u["role"] not in need[name]:
                return self._send(403, "{}")
            return self._send(200, json.dumps({"rows": [{"id": i, "note": "fake"} for i in range(5)]}))

        def do_POST(self):
            name = urlparse(self.path).path[5:]
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            if name == "login":
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._send(400, "{}")
                user = app.users.get(body.get("username"))
                if not user or user["password"] != body.get("password"):
                    return self._send(401, json.dumps({"ok": False}))
                sid = os.urandom(16).hex()
                app.sessions[sid] = {"name": body["username"], "role": user["role"]}
                return self._send(200, json.dumps({"ok": True}), extra={"Set-Cookie": "sid=%s; Path=/; HttpOnly" % sid})
            if name == "logout":
                return self._send(200, "{}", extra={"Set-Cookie": "sid=; Path=/; Max-Age=0"})
            self._send(404, "{}")

    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["v1", "v2", "v2-bad"], default="v1")
    ap.add_argument("--port", type=int, default=8101)
    ap.add_argument("--users", required=True, help="JSON file: {username: {password, role}}")
    a = ap.parse_args()
    with open(a.users, encoding="utf-8") as fh:
        users = json.load(fh)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(App(a.variant, users)))
    print("demo app %s on http://127.0.0.1:%d" % (a.variant, a.port), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
