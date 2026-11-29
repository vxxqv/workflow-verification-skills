"""Write a deterministic example table from two fictional measurements."""

import csv
from decimal import Decimal
from pathlib import Path


ROOT = Path(__file__).resolve().parent
with (ROOT / "data.csv").open(encoding="utf-8", newline="") as stream:
    measurements = [Decimal(row["reading"]) for row in csv.DictReader(stream)]
average = sum(measurements) / len(measurements)
(ROOT / "summary.md").write_text(
    f"| Count | Mean |\n| ---: | ---: |\n| {len(measurements)} | {average} |\n",
    encoding="utf-8",
    newline="\n",
)
