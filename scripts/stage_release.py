"""Stage verified Workflow Verification Skills ZIPs from an exact Git commit."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "skills/check-source-archive/scripts/source_archive.py"
PROJECT = "workflow-verification-skills"


def git(repo: Path, *arguments: str) -> bytes:
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    return subprocess.run(
        ["git", "--no-pager", "--no-replace-objects", "-C", str(repo), *arguments],
        env=env, capture_output=True, check=True, timeout=60,
    ).stdout



def check_citation_version(source: Path, prefix: str, expected: str) -> None:
    with ZipFile(source) as archive:
        try:
            contents = archive.read(prefix + "CITATION.cff").decode("utf-8-sig")
        except KeyError:
            raise ValueError("Add a CITATION.cff file at the root of the staged commit.") from None

    versions = re.findall(r"^version:[ \t]*([^\r\n]*)", contents, re.MULTILINE)
    escaped = re.escape(expected)
    declared = rf"""(?:{escaped}|"{escaped}"|'{escaped}')(?:[ \t]+#.*)?[ \t]*"""
    if len(versions) != 1 or not re.fullmatch(declared, versions[0]):
        raise ValueError(f"CITATION.cff must declare release version {expected} at the root.")


def build_skill_bundles(source: Path, prefix: str) -> None:
    with ZipFile(source) as original:
        license_entry = original.getinfo(prefix + "LICENSE")
        skills: dict[str, dict[str, ZipInfo]] = {}
        tree = prefix + "skills/"
        for entry in original.infolist():
            if not entry.is_dir() and entry.filename.startswith(tree):
                name = entry.filename.removeprefix(tree)
                skill, slash, relative = name.partition("/")
                if not slash or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill):
                    raise ValueError(f"Expected a file inside a named skill folder: {ascii(name)}.")
                skills.setdefault(skill, {})[relative] = entry
        if not skills:
            raise ValueError("The commit contains no skill folders.")

        license_bytes = original.read(license_entry)
        for skill, entries in sorted(skills.items()):
            if "SKILL.md" not in entries:
                raise ValueError(f"Missing SKILL.md for {skill}.")
            if "LICENSE" in entries and original.read(entries["LICENSE"]) != license_bytes:
                raise ValueError(f"The license for {skill} differs from the repository license.")
            entries["LICENSE"] = license_entry
            with ZipFile(source.parent / f"{skill}.zip", "w") as bundle:
                for name, entry in sorted(entries.items()):
                    item = ZipInfo(f"{skill}/{name}")
                    item.compress_type = ZIP_DEFLATED
                    item.file_size = entry.file_size
                    with original.open(entry) as incoming, bundle.open(item, "w") as outgoing:
                        shutil.copyfileobj(incoming, outgoing)


def write_manifest(assets: Path, commit: str) -> None:
    source_commit = assets / "SOURCE_COMMIT.txt"
    source_commit.write_text(commit + "\n", encoding="ascii", newline="\n")
    records = []
    for path in sorted([source_commit, *assets.glob("*.zip")]):
        with path.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        records.append(f"{checksum}  {path.name}\n")
    (assets / "SHA256SUMS.txt").write_text("".join(records), encoding="ascii", newline="\n")


def stage(repo: Path, commit: str, version: str, output: Path) -> int:
    if len(version) > 64 or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Use a release version such as 0.5.0.")
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit):
        raise ValueError("Pass the full hexadecimal commit ID.")
    resolved = git(repo, "rev-parse", "--verify", "--end-of-options", f"{commit}^{{commit}}")
    if resolved.strip() != commit.encode("ascii"):
        raise ValueError("The supplied ID is not the exact commit ID.")

    output.mkdir()
    stem = f"{PROJECT}-v{version}"
    prefix = stem + "/"
    with tempfile.TemporaryDirectory(dir=output) as temporary:
        assets = Path(temporary) / "assets"
        assets.mkdir()
        source = assets / f"{stem}-source.zip"
        git(
            repo, "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive", "--format=zip",
            f"--prefix={prefix}", f"--output={source}", commit,
        )
        verdict = subprocess.run(
            [sys.executable, "-B", str(VERIFIER), str(source), "--repo", str(repo),
             "--commit", commit, "--prefix", prefix],
            capture_output=True, timeout=180,
        )
        if verdict.stdout:
            (output / "preflight.json").write_bytes(verdict.stdout)
        if verdict.stderr:
            (output / "preflight.stderr.txt").write_bytes(verdict.stderr)
        if verdict.returncode:
            print(f"Release source preflight failed. See {output} for verification evidence.", file=sys.stderr)
            return 1 if verdict.returncode == 1 else 2

        try:
            check_citation_version(source, prefix, version)
        except ValueError as error:
            message = f"stage-release: {error}"
            (output / "preflight.stderr.txt").write_text(message + "\n", encoding="utf-8")
            print(message, file=sys.stderr)
            return 2

        build_skill_bundles(source, prefix)
        write_manifest(assets, commit)
        assets.rename(output / "assets")
    print(f"Staged verified release assets for {commit} at {output / 'assets'}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Local Git repository.")
    parser.add_argument("--commit", required=True, help="Full Git commit ID.")
    parser.add_argument("--version", required=True, help="Release version, for example 0.5.0.")
    parser.add_argument("--output", type=Path, required=True, help="New output directory.")
    args = parser.parse_args()
    try:
        return stage(args.repo.resolve(), args.commit.lower(), args.version, args.output.resolve())
    except FileExistsError:
        print("stage-release: The output directory already exists. Choose a new path.", file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"stage-release: Git could not resolve or archive the commit (exit {error.returncode}).", file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("stage-release: Git or the source preflight timed out.", file=sys.stderr)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        print(f"stage-release: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
