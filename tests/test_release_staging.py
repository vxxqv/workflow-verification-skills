import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/stage_release.py"
VERSION = "0.8.3"
SOURCE = f"workflow-verification-skills-v{VERSION}-source.zip"
PREFIX = f"workflow-verification-skills-v{VERSION}/"


class ReleaseStagingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.files = {
            "LICENSE": b"The synthetic license\n",
            "CITATION.cff": f'version: "{VERSION}"\n'.encode("ascii"),
            "README.md": b"Committed text\nWith two lines\n",
            "skills/example-one/SKILL.md": b"# Example One\n",
            "skills/example-one/scripts/example.py": b"print('example')\n",
            "skills/example-two/SKILL.md": b"# Example Two\n",
        }
        for name, content in self.files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.commit_fixture()

    def git(self, *arguments):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
             *arguments], stderr=subprocess.PIPE, timeout=20,
        )

    def commit_fixture(self):
        self.git("add", ".")
        self.git("commit", "-qm", "Source staging test fixture")
        self.commit = self.git("rev-parse", "HEAD").decode("ascii").strip()

    def stage(self, output, *, commit=None, version=VERSION):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--repo", str(self.repo),
             "--commit", self.commit if commit is None else commit,
             "--version", version, "--output", str(output)],
            capture_output=True, encoding="utf-8", timeout=45,
        )

    def test_exact_assets_are_repeatable_under_windows_line_settings(self):
        self.git("config", "core.autocrlf", "true")
        self.git("config", "core.eol", "crlf")
        (self.repo / "README.md").write_bytes(b"Edited after commit\r\n")
        first = self.root / "first output"
        second = self.root / "second output"
        for output in (first, second):
            result = self.stage(output)
            self.assertEqual(result.returncode, 0, result.stderr)
        assets = first / "assets"
        report = json.loads((first / "preflight.json").read_bytes())
        self.assertEqual(report["status"], "exact")
        self.assertEqual(report["counts"]["matched"], len(self.files))
        self.assertEqual(report["commit"], self.commit)
        with ZipFile(assets / SOURCE) as source:
            archived = {item.filename: source.read(item) for item in source.infolist() if not item.is_dir()}
        self.assertEqual(archived, {PREFIX + path: content for path, content in self.files.items()})
        for skill in ("example-one", "example-two"):
            with ZipFile(assets / f"{skill}.zip") as bundle:
                files = {item.filename: bundle.read(item) for item in bundle.infolist()}
            expected = {
                name.removeprefix("skills/"): content for name, content in self.files.items()
                if name.startswith(f"skills/{skill}/")
            }
            expected[f"{skill}/LICENSE"] = self.files["LICENSE"]
            self.assertEqual(files, expected)
        self.assertEqual((assets / "SOURCE_COMMIT.txt").read_text(encoding="ascii").strip(), self.commit)
        listed = {}
        for row in (assets / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines():
            digest, name = row.split("  ", 1)
            listed[name] = digest
        self.assertEqual(set(listed), {SOURCE, "example-one.zip", "example-two.zip", "SOURCE_COMMIT.txt"})
        for path in assets.iterdir():
            self.assertEqual(path.read_bytes(), (second / "assets" / path.name).read_bytes())
            if path.name in listed:
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), listed[path.name])

    def test_failed_zip_preflight_retains_the_receipt_and_withholds_candidates(self):
        (self.repo / ".gitattributes").write_bytes(b"README.md export-ignore\n")
        self.commit_fixture()
        output = self.root / "failed"
        result = self.stage(output)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual([path.name for path in output.iterdir()], ["preflight.json"])
        receipt = json.loads((output / "preflight.json").read_bytes())
        self.assertEqual(receipt["status"], "different")
        self.assertEqual(receipt["details"], [{"path": "README.md", "kind": "missing"}])

    def test_staging_refuses_a_citation_version_mismatch(self):
        output = self.root / "mismatched-citation"
        result = self.stage(output, version="0.9.0")
        self.assertEqual(result.returncode, 2)
        self.assertIn("CITATION.cff must declare release version 0.9.0", result.stderr)
        self.assertFalse((output / "assets").exists())
        self.assertEqual(json.loads((output / "preflight.json").read_bytes())["status"], "exact")
        self.assertEqual((output / "preflight.stderr.txt").read_text(encoding="utf-8"), result.stderr)

    def test_invalid_arguments_and_existing_output_preserve_the_destination(self):
        output = self.root / "stage"
        for options in ({"version": "v0.8.3"}, {"commit": self.commit[:12]}, {"commit": "f" * 40}):
            with self.subTest(options=options):
                self.assertEqual(self.stage(output, **options).returncode, 2)
                self.assertFalse(output.exists())
        output.mkdir()
        (output / "preserve").write_bytes(b"untouched")
        self.assertEqual(self.stage(output).returncode, 2)
        self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()}, {"preserve": b"untouched"})

    def test_invalid_skill_layout_does_not_leave_partial_packages(self):
        wrong = self.repo / "skills/example-two"
        (wrong / "SKILL.md").rename(wrong / "guide.md")
        self.commit_fixture()
        output = self.root / "invalid"
        result = self.stage(output)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Missing SKILL.md", result.stderr)
        self.assertEqual([path.name for path in output.iterdir()], ["preflight.json"])
