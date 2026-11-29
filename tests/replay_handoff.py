"""Replay the documented synthetic handoff with the two released programs."""

import argparse
from collections import Counter
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


SKILL = Path(__file__).resolve().parents[1] / "skills/audit-single-cell-handoff"


def execute(command, directory, expected):
    result = subprocess.run(command, cwd=directory, capture_output=True, timeout=30, check=False)
    if result.returncode != expected:
        raise ValueError(f"{command[0]} returned {result.returncode}, expected {expected}: {result.stderr!r}")
    return result


def matrix_coordinates(folder):
    observations = (folder / "observations.tsv").read_text().splitlines()
    features = (folder / "features.tsv").read_text().splitlines()
    lines = (folder / "matrix.mtx").read_text().splitlines()
    rows, columns, entries = map(int, lines[1].split())
    if (rows, columns, entries) != (len(features), len(observations), len(lines) - 2):
        raise ValueError("matrix header does not agree with the independent fixture parser")
    counts = Counter()
    for line in lines[2:]:
        row, column, value = map(int, line.split())
        counts[features[row - 1], observations[column - 1]] += value
    return counts


def sums(values, dimension):
    result = Counter()
    for coordinate, count in values.items():
        result[coordinate[dimension]] += count
    return result


def test_replay(root, executables):
    guide = (root / "references/replay.md").read_text(encoding="utf-8")
    code = guide.split("\n```sh\n", 1)[1].split("\n```", 1)[0]
    commands = [shlex.split(line) for line in code.splitlines()]
    expected_tools = ("cellmeta-receipt", "counts-matrix-receipt", "cellmeta-receipt", "cellmeta-receipt")
    if tuple(command[0] for command in commands) != expected_tools:
        raise ValueError("the documented example changed its set of CLI invocations")
    commands = [[*executables[command[0]], *command[1:]] for command in commands]
    metadata, counts, keyed, positional = [
        json.loads(execute(command, root, expected).stdout)
        for command, expected in zip(commands, (0, 1, 0, 1), strict=True)
    ]

    fixtures = root / "assets/synthetic"
    baseline, candidate = (matrix_coordinates(fixtures / name) for name in ("baseline", "candidate"))
    assert len(baseline) == len(candidate) == 5
    assert all(sums(baseline, axis) == sums(candidate, axis) for axis in (0, 1))
    assert counts["changedCount"] == sum(baseline[key] != candidate[key] for key in baseline.keys() | candidate.keys()) == 4
    assert counts["state"] == "different"
    assert metadata["compatible"] is True and metadata["counts"]["unexpected"] == 0
    assert keyed["binding"] == "keyed" and keyed["compatible"] is True
    assert positional["binding"] == "positional" and positional["compatible"] is False
    assert all("details" not in report for report in (metadata, keyed, positional))
    assert "sourceSHA256" not in counts and "differences" not in counts

    (fixtures / "candidate/matrix.mtx").unlink()
    failed = execute(commands[1], root, 2)
    assert not failed.stdout
    unaffected = execute(commands[0], root, 0)
    assert json.loads(unaffected.stdout) == metadata


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("counts", type=Path, help="absolute path to the verified Counts Matrix Receipt executable")
    parser.add_argument("--cellmeta-python", type=Path, default=Path(sys.executable))
    options = parser.parse_args()
    cellmeta = [str(options.cellmeta_python.resolve()), "-m", "cellmeta_receipt"]
    counts = [str(options.counts.resolve())]
    with TemporaryDirectory(prefix="handoff-skill-") as directory:
        extracted = Path(directory) / "skill installed separately"
        shutil.copytree(SKILL, extracted)
        assert execute([*cellmeta, "--version"], extracted, 0).stdout.strip() == b"cellmeta-receipt 0.2.1"
        assert execute([*counts, "--version"], extracted, 0).stdout.strip() == b"v0.4.0"
        test_replay(extracted, {"cellmeta-receipt": cellmeta, "counts-matrix-receipt": counts})
    print("Standalone skill replayed four evidence checks and one held-out input failure.")


if __name__ == "__main__":
    main()
