import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1] / "skills" / "check-artifact-drift"
SCRIPT = SKILL / "scripts" / "artifact_drift.py"


class ArtifactDriftTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        (self.project / "source.txt").write_text("source\n", encoding="utf-8")
        (self.project / "output.txt").write_text("output\n", encoding="utf-8")

    def run_checker(self, operation, *arguments, project=None):
        return subprocess.run(
            [sys.executable, str(SCRIPT), operation, "--root", str(project or self.project),
             "--receipt", "receipt.json", *arguments],
            text=True, capture_output=True,
        )

    def test_records_files_and_explains_input_output_drift(self):
        args = ("--input", "source.txt", "--output", "output.txt")
        self.assertEqual(self.run_checker("record", *args).returncode, 0)
        self.assertEqual(self.run_checker("verify").returncode, 0)
        (self.project / "source.txt").write_text("new source\n", encoding="utf-8")
        (self.project / "output.txt").unlink()

        changed = self.run_checker("verify")
        self.assertEqual(changed.returncode, 2)
        differences = json.loads(changed.stdout)["differences"]
        self.assertEqual({item["role"]: item["status"] for item in differences},
                         {"input": "changed", "output": "missing"})

        (self.project / "output.txt").write_text("new output\n", encoding="utf-8")
        self.assertEqual(self.run_checker("record", *args).returncode, 1)
        self.assertEqual(self.run_checker("verify").returncode, 2)

    def test_rejects_invalid_paths_in_record_and_verify(self):
        result = self.run_checker("record", "--input", "../source.txt", "--output", "output.txt")
        self.assertEqual(result.returncode, 1)
        self.assertIn("relative project path", result.stderr)
        self.assertFalse((self.project / "receipt.json").exists())

        receipt = {"schema_version": 1, "files": [
            {"path": "../source.txt", "role": "input", "sha256": "a" * 64},
            {"path": "output.txt", "role": "output", "sha256": "b" * 64},
        ]}
        (self.project / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        result = self.run_checker("verify")
        self.assertEqual(result.returncode, 1)
        self.assertIn("relative project path", result.stderr)

    def test_bundled_receipt_verifies(self):
        result = self.run_checker("verify", project=SKILL / "assets" / "mini-study")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["checked"], 3)
