---
name: check-artifact-drift
description: Check whether generated research figures, tables, and reports still match the recorded data and scripts. Use during reproducibility reviews or before releasing derived results.
---

# Check Artifact Drift

Use the local verifier to compare declared research inputs and outputs to a receipt
from a known run. Resolve the helper relative to this skill directory. It requires
Python 3.11 or newer.

1. Determine the project root and locate the existing receipt. Ask for the
   intended inputs and outputs only when the project fails to identify them.
2. Run `python <skill-dir>/scripts/artifact_drift.py verify --root <project> --receipt <receipt.json>`.
   Read the role and status of each changed file. Status 2 means bytes changed,
   a file disappeared, or a path stopped being a regular file. Status 1 means
   the receipt or command needs attention.
3. If inputs changed, identify the documented generation step and offer to rerun
   it within the user's requested scope. If only an output changed, inspect the
   output change and reproduce it before accepting it.
4. Record a receipt after a known run with `record`, one `--input` per data,
   script, or configuration file, and one `--output` per generated artifact.
   Use relative paths under the project root. Record to a new receipt path so the
   prior comparison remains available for review.

The report establishes byte identity with the recorded run. Include the generator
command and its outcome when reporting reproducibility. Use
[the sample receipt](assets/mini-study/receipt.json) to try the verifier without
touching project data.
