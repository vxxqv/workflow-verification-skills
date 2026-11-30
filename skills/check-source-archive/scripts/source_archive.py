"""Verify a local source ZIP against the path set and blobs of a full Git commit."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path


MAX_ARCHIVE_BYTES = 128 << 20
MAX_CONTENT_BYTES = 512 << 20
MAX_MEMBERS = 20_000
MAX_PATH_BYTES = 1024
MAX_TEXT_BYTES = 256 << 10
MAX_TEXT_CHECKS = 32
MAX_DETAILS = 100


class InvalidInput(ValueError):
    """The Git commit or ZIP could not be verified."""


def git(repo: Path, *arguments: str) -> bytes:
    # Explicitly select this repository and local, unreplaced objects.
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    try:
        return subprocess.run(
            ["git", "--no-pager", "--no-replace-objects", "-C", str(repo), *arguments],
            env=env, capture_output=True, check=True, timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise InvalidInput(f"git {arguments[0]} failed. Check that the repository and commit are available locally.") from error


def relative_path(name: str) -> str:
    if (
        not name or len(name.encode("utf-8")) > MAX_PATH_BYTES
        or "\0" in name or "\\" in name or re.match(r"^[A-Za-z]:", name)
        or any(part in ("", ".", "..") for part in name.split("/"))
    ):
        raise InvalidInput("Expected a relative UTF-8 path with ordinary slash-separated components.")
    return name


def committed_blobs(repo: Path, commit: str) -> tuple[str, dict[str, str]]:
    algorithm = git(repo, "rev-parse", "--show-object-format").decode("ascii").strip()
    length = {"sha1": 40, "sha256": 64}.get(algorithm)
    if length is None or not re.fullmatch(f"[0-9a-f]{{{length}}}", commit):
        raise InvalidInput("Supply the full hexadecimal commit ID for this repository.")
    resolved = git(repo, "rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}")
    if resolved.strip() != commit.encode("ascii"):
        raise InvalidInput("The supplied object is not a Git commit.")
    raw = git(repo, "ls-tree", "-r", "--full-tree", "-z", commit)
    if raw.count(b"\0") > MAX_MEMBERS:
        raise InvalidInput(f"Commit contains more than {MAX_MEMBERS} tracked entries.")

    blobs = {}
    for record in raw.rstrip(b"\0").split(b"\0") if raw else ():
        fields, name = record.split(b"\t", 1)
        mode, kind, oid = fields.split(b" ")
        path = relative_path(name.decode("utf-8"))
        if mode == b"160000":
            raise InvalidInput(f"Git submodules are unsupported: {ascii(path)}.")
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise InvalidInput(f"Git symlinks and other nonregular entries are unsupported: {ascii(path)}.")
        if path in blobs:
            raise InvalidInput(f"Duplicate path in commit: {ascii(path)}.")
        blobs[path] = oid.decode("ascii")
    return algorithm, blobs


def archive_members(archive: zipfile.ZipFile, prefix: str) -> dict[str, zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > MAX_MEMBERS:
        raise InvalidInput(f"ZIP contains more than {MAX_MEMBERS} entries.")
    if sum(info.file_size for info in infos) > MAX_CONTENT_BYTES:
        raise InvalidInput("ZIP exceeds the limit for total uncompressed bytes.")

    entries = {}
    files = {}
    for info in infos:
        name = info.orig_filename
        directory = name.endswith("/")
        path = relative_path(name.removesuffix("/") if directory else name)
        if path in entries:
            raise InvalidInput(f"Duplicate ZIP path: {ascii(path)}.")
        entries[path] = directory
        if info.flag_bits & 0x41:
            raise InvalidInput(f"Encrypted ZIP member: {ascii(path)}.")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise InvalidInput(f"Unsupported ZIP compression for {ascii(path)}.")
        kind = stat.S_IFMT(info.external_attr >> 16)
        if kind not in (0, stat.S_IFDIR if directory else stat.S_IFREG):
            raise InvalidInput(f"ZIP symlinks and other nonregular entries are unsupported: {ascii(path)}.")
        if directory:
            if info.file_size or info.CRC:
                raise InvalidInput(f"ZIP directory contains file data: {ascii(path)}.")
            archive.open(info).close()
        if prefix:
            if directory and (path == prefix or prefix.startswith(path + "/")):
                continue
            if not path.startswith(prefix + "/"):
                raise InvalidInput(f"ZIP member outside the requested prefix: {ascii(path)}.")
            path = path[len(prefix) + 1:]
        if not directory:
            files[path] = info

    for path in entries:
        parts = path.split("/")
        for index in range(1, len(parts)):
            if entries.get("/".join(parts[:index])) is False:
                raise InvalidInput(f"ZIP file is also used as a directory: {ascii(path)}.")
    return files


def hash_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, algorithm: str) -> tuple[str, bytes | None]:
    digest = hashlib.new(algorithm, usedforsecurity=False)
    digest.update(f"blob {info.file_size}\0".encode("ascii"))
    with archive.open(info) as member:
        if info.file_size <= MAX_TEXT_BYTES:
            contents = member.read()
            if len(contents) != info.file_size:
                raise InvalidInput(f"ZIP member size differs from its directory entry: {ascii(info.filename)}.")
            digest.update(contents)
            return digest.hexdigest(), contents
        consumed = 0
        while chunk := member.read(128 << 10):
            digest.update(chunk)
            consumed += len(chunk)
        if consumed != info.file_size:
            raise InvalidInput(f"ZIP member size differs from its directory entry: {ascii(info.filename)}.")
    return digest.hexdigest(), None


def line_endings_only(candidate: bytes, original: bytes) -> bool:
    if b"\0" in candidate or b"\0" in original:
        return False
    try:
        candidate.decode("utf-8")
        original.decode("utf-8")
    except UnicodeError:
        return False
    return candidate.replace(b"\r\n", b"\n") == original.replace(b"\r\n", b"\n")


def small_blob(repo: Path, oid: str) -> bytes | None:
    try:
        if int(git(repo, "cat-file", "-s", oid)) <= MAX_TEXT_BYTES:
            return git(repo, "cat-file", "blob", oid)
    except InvalidInput:
        # The committed object ID still establishes a byte difference.
        pass
    return None


def compare(repo: Path, commit: str, archive_path: Path, prefix: str, limit: int) -> dict:
    if not archive_path.is_file() or archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise InvalidInput("Expected a local ZIP at most 128 MiB in size.")
    algorithm, blobs = committed_blobs(repo, commit)
    counts = dict(matched=0, missing=0, extra=0, changed=0, line_endings_only=0, line_ending_checks_skipped=0)
    details = []
    checked = 0
    with zipfile.ZipFile(archive_path) as archive:
        members = archive_members(archive, prefix)
        for path in sorted(blobs.keys() | members.keys()):
            kind = "missing"
            if path in members:
                digest, sample = hash_member(archive, members[path], algorithm)
                oid = blobs.get(path)
                if oid is None:
                    kind = "extra"
                elif oid == digest:
                    counts["matched"] += 1
                    continue
                else:
                    kind = "changed"
                    if sample is None or checked >= MAX_TEXT_CHECKS:
                        counts["line_ending_checks_skipped"] += 1
                    else:
                        checked += 1
                        original = small_blob(repo, oid)
                        if original is None:
                            counts["line_ending_checks_skipped"] += 1
                        elif line_endings_only(sample, original):
                            kind = "line-endings-only"
                            counts["line_endings_only"] += 1
            counts["changed" if kind == "line-endings-only" else kind] += 1
            if len(details) < limit:
                details.append({"path": path, "kind": kind})

    differences = counts["missing"] + counts["extra"] + counts["changed"]
    return {
        "version": 1,
        "status": "different" if differences else "exact",
        "commit": commit,
        "object_format": algorithm,
        "prefix": prefix,
        "counts": {"tracked": len(blobs), "archive": len(members), **counts},
        "details": details,
        "details_truncated": differences > len(details),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Path to a local ZIP.")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Local Git repository.")
    parser.add_argument("--commit", required=True, help="Full Git commit ID, not a branch or tag.")
    parser.add_argument("--prefix", help="Exact ZIP wrapper directory, with an optional trailing slash.")
    parser.add_argument("--max-details", type=int, default=20, help=f"Maximum listed paths, between 0 and {MAX_DETAILS}.")
    args = parser.parse_args()
    if not 0 <= args.max_details <= MAX_DETAILS:
        parser.error(f"--max-details must be between 0 and {MAX_DETAILS}.")
    try:
        prefix = relative_path(args.prefix.removesuffix("/")) if args.prefix is not None else ""
        report = compare(args.repo, args.commit.lower(), args.archive, prefix, args.max_details)
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error) as error:
        print(f"source-archive: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(report["status"] == "different")


if __name__ == "__main__":
    sys.exit(main())
