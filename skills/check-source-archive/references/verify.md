# Source ZIP verification

Copy the entire `check-source-archive` folder to `.agents/skills/` in a Codex project or `.claude/skills/` in a Claude Code project. Invoke `$check-source-archive` in Codex or `/check-source-archive` in Claude Code. The script also runs directly and has no Python package dependencies.

## Reproduce the check

Run this from a small local Git repository with a commit and ordinary files. Substitute the script's actual path. Use a new output ZIP path.

```sh
git rev-parse --verify HEAD
git -c core.autocrlf=false -c core.eol=lf archive --format=zip --prefix=source/ --output=source.zip HEAD
python /path/to/check-source-archive/scripts/source_archive.py source.zip --commit <full-id-from-rev-parse> --prefix source/
```

Git's Windows defaults can convert LF to CRLF during checkout and during `git archive`. The command above sets LF behavior for this invocation. Review any `line-endings-only` findings and verify a replacement before publishing it. Git attributes such as `eol=crlf`, `export-ignore`, and `export-subst` can still change or omit archived content. For exact releases in those cases, build from the Git objects and verify the resulting ZIP before publication.

## Verify a released source ZIP

From the Workflow Verification Skills checkout, save `resultreview-v0.2.0-source.zip`
from the [ResultReview Zenodo record](https://doi.org/10.5281/zenodo.24665532).
The [GitHub release](https://github.com/vxxqv/resultreview/releases/tag/v0.2.0)
publishes the expected commit and ZIP checksum in `SOURCE_COMMIT.txt` and `SHA256SUMS.txt`.

```sh
git clone https://github.com/vxxqv/resultreview.git resultreview-release
```

Use the following command to print the ZIP checksum, then compare it to the
published value `08d2c857048f1904aa30f4a15667053c5741aadecf563c90af25e8f7d1b8f39f`.

```sh
python -c "import hashlib, pathlib; print(hashlib.sha256(pathlib.Path('resultreview-v0.2.0-source.zip').read_bytes()).hexdigest())"
python skills/check-source-archive/scripts/source_archive.py resultreview-v0.2.0-source.zip --repo resultreview-release --commit 51ff9952daa6a525fb6f54c44ec14ae9c005a887 --prefix resultreview-v0.2.0/
```

The report returns `exact` and counts 71 matched files. The ZIP checksum
identifies the downloaded archive. The second check verifies its paths and file
bytes against the local Git commit.

## What is compared

- Git's entire tracked file set for the specified commit and the byte contents of each corresponding ZIP member. Git SHA-1 and SHA-256 object formats are supported. Regular archive directories establish nesting and do not count as tracked files. A wrapper prefix must cover all file entries. Its explicit directory and ancestor entries are optional.
- The check compares file paths and bytes. ZIP timestamps, compression levels, entry order, and regular file permissions are outside the comparison. It does not authenticate the commit, ZIP, or hosting service.
- The ZIP must use stored or deflated entries and ordinary relative paths. Duplicate paths, path conflicts, encryption, known special ZIP entry modes, Git symlinks and submodules are unsupported. An archive with unsupported or unreadable content exits `2`.
- The limits are 128 MiB for the ZIP, 512 MiB declared uncompressed content, 20,000 entries per input, and 1,024 UTF-8 bytes per path. Text diagnostics examine up to 32 changed paths in sorted order. Both versions must be available locally and at most 256 KiB. The report includes up to 20 differences by default and at most 100. Omitted diagnostics do not affect exact byte verification.
