import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills/check-source-archive/scripts/source_archive.py"
FILES = {
    "README.md": b"First line\nSecond line\n",
    "notes/lesson.txt": b"Optional extra context\n",
    "notes/\N{LATIN SMALL LETTER E WITH ACUTE}tude.txt": "Résumé\n".encode("utf-8"),
    "payload.bin": b"\x00data\r\n\x80",
}


class SourceArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.zip = self.root / "archive.zip"
        self.make_repo("sha1")

    def git(self, *arguments, data=None):
        return subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
             *arguments], input=data, check=True, capture_output=True, timeout=15,
        ).stdout

    def make_repo(self, algorithm):
        self.repo = self.root / algorithm
        self.repo.mkdir()
        self.git("init", "-q", f"--object-format={algorithm}")
        self.git("config", "core.autocrlf", "false")
        for name, data in FILES.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.git("add", ".")
        self.git("commit", "-qm", "Synthetic source")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()

    def run_verifier(self, *arguments, commit=None, env=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.zip), "--repo", str(self.repo),
             "--commit", self.commit if commit is None else commit, *arguments],
            env=env, capture_output=True, text=True, encoding="utf-8", timeout=20,
        )

    def write_zip(self, entries):
        with zipfile.ZipFile(self.zip, "w", zipfile.ZIP_DEFLATED) as target:
            for name, data in entries:
                target.writestr(name, data)

    def valid_report(self, outcome, exit_code):
        self.assertEqual(outcome.returncode, exit_code, outcome.stderr)
        self.assertEqual(outcome.stderr, "")
        return json.loads(outcome.stdout)

    def test_real_git_archive_uses_committed_bytes_and_explicit_nested_prefix(self):
        self.git("archive", "--format=zip", "--prefix=sources/v1/", f"--output={self.zip}", self.commit)
        (self.repo / "README.md").write_bytes(b"Different working file\n")
        (self.repo / "untracked.txt").write_text("Untracked!", encoding="utf-8")

        env = {**os.environ, "GIT_DIR": str(self.root / "wrong-git-dir")}
        report = self.valid_report(self.run_verifier("--prefix", "sources/v1/", env=env), 0)
        self.assertEqual(report["status"], "exact")
        self.assertEqual(report["commit"], self.commit)
        self.assertEqual(report["prefix"], "sources/v1")
        self.assertEqual(report["counts"]["matched"], len(FILES))
        self.assertEqual(report["details"], [])

        wrong = self.run_verifier("--prefix", "sources/v2/")
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("outside the requested prefix", wrong.stderr)
        self.assertEqual(wrong.stdout, "")

    def test_git_sha256_archive_matches_binary_and_unicode_members(self):
        self.make_repo("sha256")
        self.write_zip(reversed(tuple(FILES.items())))
        report = self.valid_report(self.run_verifier(), 0)
        self.assertEqual(len(report["commit"]), 64)
        self.assertEqual(report["object_format"], "sha256")
        self.assertEqual(report["counts"]["matched"], len(FILES))

    def test_git_archive_export_ignore_still_counts_as_a_missing_tracked_file(self):
        (self.repo / ".gitattributes").write_bytes(b"notes/lesson.txt export-ignore\n")
        self.git("add", ".gitattributes")
        self.git("commit", "-qm", "Add archive attribute")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        self.git("archive", "--format=zip", f"--output={self.zip}", self.commit)
        report = self.valid_report(self.run_verifier(), 1)
        self.assertEqual(report["counts"]["missing"], 1)
        self.assertEqual(report["details"], [{"path": "notes/lesson.txt", "kind": "missing"}])

    def test_archive_inline_settings_override_checkout_crlf_configuration(self):
        self.git("config", "core.autocrlf", "true")
        self.git("config", "core.eol", "crlf")
        archive = ("archive", "--format=zip", f"--output={self.zip}", self.commit)
        self.git(*archive)
        drift = self.valid_report(self.run_verifier(), 1)
        self.assertEqual(drift["counts"]["line_endings_only"], 3)

        self.git("-c", "core.autocrlf=false", "-c", "core.eol=lf", *archive)
        exact = self.valid_report(self.run_verifier(), 0)
        self.assertEqual(exact["counts"]["matched"], len(FILES))

    def test_checkout_crlf_diagnostic_still_fails_exact_check(self):
        checkout = self.root / "converted"
        checkout.mkdir()
        self.git("-c", "core.autocrlf=true", "checkout-index", "--all", f"--prefix={checkout.as_posix()}/")
        self.assertEqual((checkout / "README.md").read_bytes(), b"First line\r\nSecond line\r\n")
        self.write_zip((path, (checkout / path).read_bytes()) for path in FILES)

        report = self.valid_report(self.run_verifier(), 1)
        self.assertEqual(report["status"], "different")
        self.assertEqual(report["counts"]["changed"], 3)
        self.assertEqual(report["counts"]["line_endings_only"], 3)
        self.assertEqual(report["counts"]["matched"], 1)
        self.assertEqual(
            report["details"],
            [{"path": path, "kind": "line-endings-only"} for path in sorted(set(FILES) - {"payload.bin"})],
        )

    def test_differences_are_sorted_capped_and_preserve_counts(self):
        entries = {
            "z-extra.txt": b"Extra\n", "a-extra.txt": b"Extra\n",
            "README.md": b"A substantive change\r\n",
            "notes/lesson.txt": FILES["notes/lesson.txt"], "payload.bin": b"changed\x00data",
        }
        self.write_zip(entries.items())
        report = self.valid_report(self.run_verifier("--max-details", "2"), 1)
        self.assertEqual(
            report["counts"],
            {"tracked": 4, "archive": 5, "matched": 1, "missing": 1, "extra": 2, "changed": 2,
             "line_endings_only": 0, "line_ending_checks_skipped": 0},
        )
        self.assertEqual(report["details"], [{"path": "README.md", "kind": "changed"}, {"path": "a-extra.txt", "kind": "extra"}])
        self.assertTrue(report["details_truncated"])
        self.write_zip(reversed(tuple(entries.items())))
        self.assertEqual(self.valid_report(self.run_verifier("--max-details", "2"), 1), report)

    def test_rejects_duplicate_or_invalid_archive_paths(self):
        for entries, diagnostic in (
            ([("README.md", b"1"), ("README.md", b"2")], "Duplicate ZIP path"),
            ([("folder//README.md", b"1")], "relative UTF-8 path"),
            ([("notes", b"file"), ("notes/lesson.txt", b"data")], "also used as a directory"),
        ):
            with self.subTest(diagnostic=diagnostic), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.write_zip(entries)
                invalid = self.run_verifier()
                self.assertEqual(invalid.returncode, 2)
                self.assertIn(diagnostic, invalid.stderr)
                self.assertEqual(invalid.stdout, "")

    def test_unreadable_member_returns_invalid_even_for_an_extra_file(self):
        original = b"Synthetic additional content"
        with zipfile.ZipFile(self.zip, "w", zipfile.ZIP_STORED) as target:
            target.writestr("extras.txt", original)
        self.zip.write_bytes(self.zip.read_bytes().replace(original, original.lower()))
        invalid = self.run_verifier()
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("CRC", invalid.stderr)
        self.assertEqual(invalid.stdout, "")

    def test_special_archive_types_and_commit_entries_are_unsupported(self):
        link = zipfile.ZipInfo("link.txt")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.write_zip([(link, b"README.md")])
        invalid = self.run_verifier()
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("ZIP symlinks", invalid.stderr)
        self.assertEqual(invalid.stdout, "")

        old = self.commit
        oid = self.git("hash-object", "-w", "--stdin", data=b"README.md").decode("ascii").strip()
        for mode, object_id, diagnostic in (("120000", oid, "Git symlinks"), ("160000", old, "Git submodules")):
            with self.subTest(mode=mode):
                self.git("update-index", "--add", "--cacheinfo", f"{mode},{object_id},special")
                self.git("commit", "-qm", "Synthetic unsupported tree entry")
                self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
                invalid = self.run_verifier()
                self.assertEqual(invalid.returncode, 2)
                self.assertIn(diagnostic, invalid.stderr)
                self.assertEqual(invalid.stdout, "")

    def test_rejects_branch_abbreviation_tag_and_blob_in_place_of_commit(self):
        self.write_zip(FILES.items())
        self.git("-c", "tag.gpgSign=false", "tag", "-am", "Synthetic tag", "v1")
        tag = self.git("rev-parse", "v1").decode("ascii").strip()
        blob = self.git("rev-parse", "HEAD:README.md").decode("ascii").strip()
        for reference in ("HEAD", self.commit[:10], tag, blob):
            with self.subTest(reference=reference):
                invalid = self.run_verifier(commit=reference)
                self.assertEqual(invalid.returncode, 2)
                self.assertEqual(invalid.stdout, "")

    def test_text_diagnostics_are_bounded_independently_of_exact_comparison(self):
        large = b"words\n" * 50_000
        path = self.repo / "large.txt"
        path.write_bytes(large)
        self.git("add", "large.txt")
        self.git("commit", "-qm", "Add larger synthetic file")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()
        self.write_zip([*FILES.items(), ("large.txt", large.replace(b"\n", b"\r\n"))])
        report = self.valid_report(self.run_verifier(), 1)
        self.assertEqual(report["counts"]["changed"], 1)
        self.assertEqual(report["counts"]["line_ending_checks_skipped"], 1)
        self.assertEqual(report["details"], [{"path": "large.txt", "kind": "changed"}])
