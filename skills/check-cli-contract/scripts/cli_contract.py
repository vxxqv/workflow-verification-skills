"""Compare saved stdout, stderr, and exit status with a CLI contract."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, DecimalException
from itertools import zip_longest
from pathlib import Path
from typing import Sequence


def invalid_constant(value: str):
    raise ValueError(f"invalid JSON constant: {value}")


def parse_json(text: str):
    return json.loads(text, parse_float=Decimal, parse_constant=invalid_constant)


def read_capture(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"expected a regular file: {path}")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return stream.read()


def pointer_at(parent: str, key: str | int) -> str:
    token = str(key).replace("~", "~0").replace("/", "~1")
    return parent + "/" + token


def first_json_difference(expected, actual, pointer: str = "") -> dict | None:
    if type(expected) is not type(actual):
        return {"kind": "type-changed", "pointer": pointer}
    if isinstance(expected, dict):
        for key in sorted(expected.keys() | actual.keys()):
            position = pointer_at(pointer, key)
            if key not in expected:
                return {"kind": "unexpected-key", "pointer": position}
            if key not in actual:
                return {"kind": "missing-key", "pointer": position}
            difference = first_json_difference(expected[key], actual[key], position)
            if difference is not None:
                return difference
    elif isinstance(expected, list):
        for index, (left, right) in enumerate(zip(expected, actual)):
            difference = first_json_difference(left, right, pointer_at(pointer, index))
            if difference is not None:
                return difference
        if len(expected) != len(actual):
            return {"kind": "array-length", "pointer": pointer}
    elif expected != actual:
        return {"kind": "value-changed", "pointer": pointer}
    return None


def compare_stream(expected: dict, captured: str) -> dict | None:
    if expected["mode"] == "json":
        try:
            actual = parse_json(captured)
        except json.JSONDecodeError as error:
            return {"kind": "invalid-json", "line": error.lineno, "column": error.colno}
        except (DecimalException, ValueError, RecursionError):
            return {"kind": "invalid-json"}
        return first_json_difference(expected["value"], actual)

    before = expected["value"].replace("\r\n", "\n").splitlines(keepends=True)
    after = captured.replace("\r\n", "\n").splitlines(keepends=True)
    for line, (left, right) in enumerate(zip_longest(before, after), start=1):
        if left != right:
            return {"kind": "text-changed", "line": line}
    return None


def check(expectation: dict, exit_code: int, stdout: str, stderr: str) -> dict:
    if not isinstance(expectation, dict) or type(expectation.get("exit_code")) is not int:
        raise ValueError("the expectation must specify an integer exit_code")
    differences = []
    if expectation["exit_code"] != exit_code:
        differences.append({
            "stream": "exit_code", "kind": "value-changed",
            "expected": expectation["exit_code"], "actual": exit_code,
        })

    for stream, captured in (("stdout", stdout), ("stderr", stderr)):
        spec = expectation.get(stream)
        if not isinstance(spec, dict) or spec.get("mode") not in ("text", "json") or "value" not in spec:
            raise ValueError(f"expectation for {stream} needs mode (text or json) and value")
        if spec["mode"] == "text" and not isinstance(spec["value"], str):
            raise ValueError(f"text expectation for {stream} must be a string")
        difference = compare_stream(spec, captured)
        if difference is not None:
            differences.append({"stream": stream, **difference})
    return {"status": "mismatch" if differences else "match", "differences": differences}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expectation", type=Path, help="JSON file with the expected command behavior.")
    parser.add_argument("--exit-code", type=int, required=True, help="Observed process exit status.")
    parser.add_argument("--stdout", type=Path, required=True, help="Captured stdout file in UTF-8.")
    parser.add_argument("--stderr", type=Path, required=True, help="Captured stderr file in UTF-8.")
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return 1 if error.code == 2 else error.code

    try:
        expectation = parse_json(read_capture(args.expectation))
        report = check(expectation, args.exit_code, read_capture(args.stdout), read_capture(args.stderr))
    except (OSError, DecimalException, ValueError, RecursionError) as error:
        print(f"cli-contract: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 2 if report["status"] == "mismatch" else 0


if __name__ == "__main__":
    sys.exit(main())
