"""Compare local inputs and generated artifacts with a recorded run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Sequence


SHA256 = re.compile(r"[0-9a-f]{64}")


def project_path(root: Path, value: str) -> tuple[str, Path]:
    name = PurePosixPath(value.replace("\\", "/"))
    if not name.parts or name.is_absolute() or ".." in name.parts or ":" in value:
        raise ValueError(f"expected a relative project path: {value!r}")
    target = (root / name).resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"path leaves the project root: {value!r}")
    return name.as_posix(), target


def digest(file: Path) -> str:
    with file.open("rb") as stream:
        before = os.fstat(stream.fileno())
        digest_value = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError(f"{file} changed during verification")
        return digest_value


def record(root: Path, receipt: Path, inputs: list[str], outputs: list[str]) -> dict:
    files = []
    seen = {receipt}
    for role, values in (("input", inputs), ("output", outputs)):
        for value in values:
            name, path = project_path(root, value)
            if path in seen:
                raise ValueError(f"repeated path or path is the receipt: {name}")
            if not path.is_file():
                raise ValueError(f"expected a regular file: {name}")
            seen.add(path)
            files.append({"path": name, "role": role, "sha256": digest(path)})
    payload = json.dumps(
        {"schema_version": 1, "files": sorted(files, key=lambda entry: entry["path"])},
        indent=2,
    )
    created = False
    try:
        with receipt.open("x", encoding="utf-8", newline="\n") as stream:
            created = True
            stream.write(payload + "\n")
    except OSError:
        if created:
            receipt.unlink(missing_ok=True)
        raise
    return {"status": "recorded", "files": len(files)}


def verify(root: Path, receipt: Path) -> dict:
    if not receipt.is_file():
        raise ValueError("expected a regular receipt file")
    data = json.loads(receipt.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
            or data["schema_version"] != 1 or not isinstance(data.get("files"), list)):
        raise ValueError("expected a version 1 artifact receipt with a files list")

    seen = {receipt}
    roles = set()
    differences = []
    for item in data["files"]:
        if (not isinstance(item, dict) or not isinstance(item.get("path"), str)
                or item.get("role") not in ("input", "output")
                or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"])):
            raise ValueError("each receipt entry needs path, role and a lowercase SHA-256")
        name, path = project_path(root, item["path"])
        if path in seen or item["path"] != name:
            raise ValueError(f"repeated or noncanonical receipt path: {item['path']}")
        seen.add(path)
        roles.add(item["role"])
        if path.is_file():
            try:
                current = digest(path)
            except FileNotFoundError:
                current, status = None, "missing"
            else:
                if current == item["sha256"]:
                    continue
                status = "changed"
        else:
            current = None
            status = "not-a-file" if path.exists() else "missing"
        differences.append({
            "path": name, "role": item["role"], "status": status,
            "expected_sha256": item["sha256"], "actual_sha256": current,
        })
    if roles != {"input", "output"}:
        raise ValueError("the receipt must contain input and output files")
    return {"status": "drift" if differences else "match",
            "checked": len(data["files"]), "differences": differences}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    capture = commands.add_parser("record", help="Create a new receipt from existing files.")
    capture.add_argument("--input", action="append", required=True, help="Relative path to a data, script or config file.")
    capture.add_argument("--output", action="append", required=True, help="Relative path to a generated artifact.")
    compare = commands.add_parser("verify", help="Compare the current project files to a receipt.")
    for command in (capture, compare):
        command.add_argument("--root", type=Path, default=Path.cwd(), help="Project root directory.")
        command.add_argument("--receipt", required=True, help="Receipt path relative to the project root.")
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return 1 if error.code == 2 else error.code

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("project root must be a directory")
        _, receipt = project_path(root, args.receipt)
        if args.operation == "record":
            report = record(root, receipt, args.input, args.output)
        else:
            report = verify(root, receipt)
    except (OSError, RuntimeError, ValueError) as error:
        print(f"artifact-drift: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 2 if report["status"] == "drift" else 0


if __name__ == "__main__":
    sys.exit(main())
