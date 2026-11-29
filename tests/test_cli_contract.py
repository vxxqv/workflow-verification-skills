import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1] / "skills" / "check-cli-contract"
SCRIPT = SKILL / "scripts" / "cli_contract.py"
ASSETS = SKILL / "assets"


class CLIContractTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stderr_file = self.root / "stderr.txt"
        self.stderr_file.write_bytes(b"")

    def run_checker(self, stdout, exit_code=0, expectation=ASSETS / "expected.json"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(expectation), "--exit-code", str(exit_code),
             "--stdout", str(stdout), "--stderr", str(self.stderr_file)],
            text=True, capture_output=True,
        )

    def test_json_order_is_ignored_and_regression_reports_pointer(self):
        good = self.run_checker(ASSETS / "accepted.json")
        self.assertEqual(good.returncode, 0, good.stderr)
        bad = self.run_checker(ASSETS / "candidate.json")
        self.assertEqual(bad.returncode, 2, bad.stderr)
        self.assertEqual(json.loads(bad.stdout)["differences"],
                         [{"stream": "stdout", "kind": "value-changed", "pointer": "/totals/passed"}])

    def test_reports_exit_status_and_stderr_independently(self):
        self.stderr_file.write_bytes(b"unrecognized option\r\n")
        result = self.run_checker(ASSETS / "accepted.json", exit_code=1)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["differences"], [
            {"stream": "exit_code", "kind": "value-changed", "expected": 0, "actual": 1},
            {"stream": "stderr", "kind": "text-changed", "line": 1},
        ])

    def test_invalid_capture_and_invalid_expectation_have_different_statuses(self):
        broken = self.root / "truncated.json"
        broken.write_text('{"checked":', encoding="utf-8")
        result = self.run_checker(broken)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["differences"][0]["kind"], "invalid-json")
        result = self.run_checker(ASSETS / "accepted.json", expectation=broken)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_json_pointer_escaping_and_bool_type(self):
        reference = self.root / "expectation.json"
        example = {"exit_code": 0, "stdout": {"mode": "json", "value": {"a/~": [True]}},
                   "stderr": {"mode": "text", "value": ""}}
        reference.write_text(json.dumps(example), encoding="utf-8")
        stdout = self.root / "stdout.json"
        stdout.write_text('{"a/~": [1]}', encoding="utf-8")
        result = self.run_checker(stdout, expectation=reference)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["differences"],
                         [{"stream": "stdout", "kind": "type-changed", "pointer": "/a~1~0/0"}])
