"""Command line: python -m releasekit <command> ..."""

import argparse
import json
import os
import shutil
import sys

from .apply import apply_plan
from .hashing import sha256_file, tree_manifest
from .package import pack_directory
from .plan import PlanError, build_plan, current_release, load_baseline


def _load_cfg(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _opts(args):
    cfg = _load_cfg(getattr(args, "config", None))
    return dict(
        allow_prefixes=cfg.get("allow_prefixes") or None,
        allow_extensions=[e.lower() for e in cfg.get("allow_extensions", [])] or None,
        ignore=tuple(cfg.get("ignore_globs", [])),
    )


def cmd_init(args):
    """Create <root>/releases/initial from a directory and point current at it."""
    rel = os.path.join(args.root, "releases", "initial")
    os.makedirs(os.path.dirname(rel), exist_ok=True)
    shutil.copytree(args.source, rel)
    link = os.path.join(args.root, "current")
    os.symlink(os.path.join("releases", "initial"), link)
    print("initialised", args.root)


def cmd_pin(args):
    """Record the live tree as the pinned baseline."""
    o = _opts(args)
    files = tree_manifest(current_release(args.root), o["ignore"])
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"files": files}, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("pinned %d files -> %s" % (len(files), args.out))


def cmd_pack(args):
    names = pack_directory(args.source, args.out)
    print("packed %d files -> %s" % (len(names), args.out))
    print("zip sha256:", sha256_file(args.out))


def cmd_plan(args):
    o = _opts(args)
    plan, problems, _ = build_plan(args.zip, args.root, args.baseline, args.expect_zip_sha, **o)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2, sort_keys=True)
        fh.write("\n")
    for c in plan["changes"]:
        print("  %-9s %s" % (c["action"], c["path"]))
    print("plan sha256:", plan["plan_sha256"])
    if problems:
        print("PLAN HAS PROBLEMS (do not apply):")
        for p in problems:
            print("  -", p)
        return 1
    print("plan ok")
    return 0


def cmd_apply(args):
    o = _opts(args)
    code, report = apply_plan(args.zip, args.root, args.baseline, args.plan,
                              args.expect_plan_sha, report_path=args.report, **o)
    for s in report["steps"]:
        print("  ·", s)
    print(("DEPLOYED: " if code == 0 else "STOPPED: ") + report["message"])
    return code


def cmd_verify(args):
    o = _opts(args)
    live = tree_manifest(current_release(args.root), o["ignore"])
    base = load_baseline(args.baseline)
    bad = sorted(p for p in set(live) | set(base) if live.get(p) != base.get(p))
    for p in bad:
        print("  differs:", p)
    print("verify:", "OK, live == pinned baseline" if not bad else "%d file(s) differ" % len(bad))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="releasekit", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init"); p.add_argument("--root", required=True); p.add_argument("--source", required=True)
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("pin"); p.add_argument("--root", required=True); p.add_argument("--out", required=True)
    p.add_argument("--config"); p.set_defaults(fn=cmd_pin)

    p = sub.add_parser("pack"); p.add_argument("--source", required=True); p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_pack)

    p = sub.add_parser("plan", help="phase 1, read-only")
    p.add_argument("--zip", required=True); p.add_argument("--root", required=True)
    p.add_argument("--baseline", required=True); p.add_argument("--out", required=True)
    p.add_argument("--expect-zip-sha"); p.add_argument("--config"); p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("apply", help="phase 2, needs the pinned plan hash")
    p.add_argument("--zip", required=True); p.add_argument("--root", required=True)
    p.add_argument("--baseline", required=True); p.add_argument("--plan", required=True)
    p.add_argument("--expect-plan-sha", required=True); p.add_argument("--report")
    p.add_argument("--config"); p.set_defaults(fn=cmd_apply)

    p = sub.add_parser("verify", help="compare live tree with the pinned baseline")
    p.add_argument("--root", required=True); p.add_argument("--baseline", required=True)
    p.add_argument("--config"); p.set_defaults(fn=cmd_verify)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except PlanError as exc:
        print("error:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
