"""python -m paritykit capture|compare ..."""

import argparse
import sys

from . import config as cfgmod
from .compare import compare_dirs, render_report


def cmd_capture(a):
    from .capture import capture

    cfg = cfgmod.load(a.config)
    if a.base_url:
        cfg["base_url"] = a.base_url
    n = capture(cfg, a.out, a.label, set(a.roles.split(",")) if a.roles else None, a.inject)
    print("%d capture file(s) written to %s" % (n, a.out))
    return 0


def cmd_compare(a):
    summary, problems, warnings, noise = compare_dirs(a.baseline, a.candidate, a.fail_on_added)
    text = render_report(summary, problems, warnings, noise)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print("pairs compared: %(pairs_compared)d | problems: %(problems)d | warnings: %(warnings)d | noise: %(noise)d" % summary)
    for p in problems[:40]:
        print("  PROBLEM", p)
    if len(problems) > 40:
        print("  ... %d more (see --report)" % (len(problems) - 40))
    for w in warnings[:10]:
        print("  warning", w)
    return 1 if problems else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="paritykit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("capture")
    p.add_argument("--config", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--label", default="run")
    p.add_argument("--base-url", help="override base_url from the config")
    p.add_argument("--roles", help="comma separated subset of roles")
    p.add_argument("--inject", help="directory of candidate static files served in place of the backend's")
    p.set_defaults(fn=cmd_capture)
    p = sub.add_parser("compare")
    p.add_argument("baseline")
    p.add_argument("candidate")
    p.add_argument("--report")
    p.add_argument("--fail-on-added", action="store_true")
    p.set_defaults(fn=cmd_compare)
    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except cfgmod.ConfigError as exc:
        print("config error:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
