"""Hash helpers. Everything is sha256 over raw bytes."""

import hashlib
import json
import os


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def canonical_json(obj):
    """Stable serialisation so the same content always hashes the same."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_json(obj):
    return sha256_bytes(canonical_json(obj).encode("utf-8"))


def tree_manifest(root, ignore=()):
    """Return {relative/posix/path: sha256} for every regular file under root.

    Symlinks inside a release are refused: a pinned tree must be made of plain
    files only, otherwise a hash says nothing about what is served.
    """
    out = {}
    root = os.path.realpath(root)
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if any(_match(rel, pat) for pat in ignore):
                continue
            if os.path.islink(full):
                raise ValueError("symlink inside release tree: " + rel)
            out[rel] = sha256_file(full)
    return out


def _match(rel, pattern):
    import fnmatch

    return fnmatch.fnmatch(rel, pattern)
