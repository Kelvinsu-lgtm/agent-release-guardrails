"""Release package (zip) validation and packing."""

import os
import stat
import zipfile

from .hashing import sha256_bytes

MAX_FILES = 5000
MAX_TOTAL_BYTES = 200 * 1024 * 1024


class PackageError(Exception):
    pass


def _check_name(name):
    if name.startswith("/") or name.startswith("\\") or ":" in name.split("/")[0]:
        raise PackageError("absolute path in package: " + name)
    parts = name.split("/")
    if any(p in ("..", "") for p in parts[:-1]) or parts[-1] in ("", ".", ".."):
        raise PackageError("unsafe path in package: " + name)
    if "\\" in name:
        raise PackageError("backslash in package path: " + name)


def read_package(zip_path, allow_prefixes=None, allow_extensions=None):
    """Validate a package and return {path: bytes-sha256}, never extracting.

    Rejects: absolute paths, '..', duplicates, symlinks, files outside the
    allowed prefixes/extensions, and zip bombs (count and size limits).
    """
    files = {}
    total = 0
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad:
            raise PackageError("corrupt member: " + bad)
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise PackageError("too many files")
        for info in infos:
            name = info.filename
            _check_name(name)
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode and stat.S_ISLNK(mode):
                raise PackageError("symlink in package: " + name)
            if name in files:
                raise PackageError("duplicate entry: " + name)
            if allow_prefixes and not any(name.startswith(p) for p in allow_prefixes):
                raise PackageError("path outside allowed prefixes: " + name)
            if allow_extensions and os.path.splitext(name)[1].lower() not in allow_extensions:
                raise PackageError("extension not allowed: " + name)
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise PackageError("package too large when extracted")
            files[name] = sha256_bytes(zf.read(name))
    if not files:
        raise PackageError("package is empty")
    return files


def read_member(zip_path, name):
    with zipfile.ZipFile(zip_path) as zf:
        return zf.read(name)


def pack_directory(src_dir, zip_path):
    """Zip a directory with fixed timestamps so the zip is reproducible."""
    src_dir = os.path.realpath(src_dir)
    names = []
    for base, dirs, files in os.walk(src_dir):
        dirs.sort()
        for f in sorted(files):
            full = os.path.join(base, f)
            if os.path.islink(full):
                raise PackageError("refusing to pack symlink: " + full)
            names.append(os.path.relpath(full, src_dir).replace(os.sep, "/"))
    names.sort()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o644 & 0xFFFF) << 16
            with open(os.path.join(src_dir, name), "rb") as fh:
                zf.writestr(info, fh.read())
    return names
