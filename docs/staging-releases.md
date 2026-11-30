# Stage a release

Use the [Stage verified release assets workflow](../.github/workflows/stage-release.yml)
to package the commit at the selected ref. Choose the intended ref and enter the
version declared in `CITATION.cff` at that commit. Confirm that the workflow lists
the commit you intend to release.

The workflow checks the actual staged source ZIP against that commit before it
builds the standalone skill ZIPs. It also checks that the archived citation version
matches the requested version. Download `staged-release-<attempt>` from a
successful run. It contains the source ZIP, each licensed standalone skill ZIP,
`SOURCE_COMMIT.txt`, and `SHA256SUMS.txt`. Confirm the checksums before copying
the files to a release. Creating a tag, GitHub release, or Zenodo deposit is a
separate operation.

If source verification fails, the run retains `release-preflight-<attempt>` with
the comparison JSON or verification diagnostic. Examine the listed differences and
rerun from an inspected commit. Git attributes that change or omit files during
`git archive` can cause a file comparison failure. A version mismatch leaves the
comparison and citation diagnostic in the evidence artifact. The run log records errors that occur before verification.

## Stage locally

From the repository root, use Git and Python 3.11 or newer. Resolve the intended
commit ID and use a fresh output directory.

```sh
git rev-parse --verify HEAD
python scripts/stage_release.py --version 0.5.0 --commit FULL_COMMIT_ID --output staged-0.5.0
```

A successful run writes `assets/` and `preflight.json` under the output folder.
Exit `1` means the archive differs from the commit. Exit `2` means the input
or staging process needs attention. If verification or packaging fails, the
output folder does not contain release candidates under `assets/`.
