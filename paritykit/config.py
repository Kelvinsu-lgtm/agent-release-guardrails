import json
import os

DEFAULTS = {
    "api_path_prefix": "/api/",
    "read_only_post_allowlist": ["login", "logout"],
    "ignore_selectors": [],
    "mobile_open_nav_selector": "",
    "settle_ms": 400,
    "repeat": 2,
    "login": {
        "path": "/api/login",
        "session_path": "/api/session",
        "username_field": "username",
        "password_field": "password",
        "csrf_session_key": "",
        "csrf_header": "X-CSRF-Token",
    },
    "language": {"storage_key": "lang", "languages": ["en"], "member_attr": ""},
    "viewports": {"mobile": {"width": 390, "height": 844}, "desktop": {"width": 1440, "height": 900}},
}


class ConfigError(Exception):
    pass


def load(path):
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    cfg = json.loads(json.dumps(DEFAULTS))
    for k, v in raw.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    for need in ("base_url", "pages", "roles"):
        if not cfg.get(need):
            raise ConfigError("config is missing '%s'" % need)
    return cfg


def credentials(role):
    """Credentials come from the environment only, never from the config file."""
    user = os.environ.get(role["username_env"], "")
    pw = os.environ.get(role["password_env"], "")
    if not user or not pw:
        raise ConfigError("environment variables %s / %s are not set" % (role["username_env"], role["password_env"]))
    return user, pw
