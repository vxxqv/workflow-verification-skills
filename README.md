# Workflow Verification Skills

[![Verification](https://github.com/vxxqv/workflow-verification-skills/actions/workflows/verify.yml/badge.svg)](https://github.com/vxxqv/workflow-verification-skills/actions/workflows/verify.yml)

Three skills for Claude Code and Codex. Check generated artifacts and command
output with local Python helpers, or interpret a cache restore from saved
evidence.

| Skill | When to use it | Result |
| --- | --- | --- |
| [Check Artifact Drift](skills/check-artifact-drift/SKILL.md) | Before sharing a generated figure, table, or report | Lists changed inputs and changed or missing outputs against a SHA-256 receipt |
| [Check CLI Contract](skills/check-cli-contract/SKILL.md) | When a command starts returning different output or a different exit code | Identifies the changed stream and its first differing line or JSON field |
| [Triage Cache Restore](skills/triage-cache-restore/SKILL.md) | When a GitHub Actions cache step reports a miss, a fallback, or a surprising hit | Explains the restore outcome and key match from one step's saved evidence |

## Try the examples

Clone the repository and run these commands from its root with Python 3.11 or newer.

```sh
git clone https://github.com/vxxqv/workflow-verification-skills.git
cd workflow-verification-skills
python skills/check-artifact-drift/scripts/artifact_drift.py verify --root skills/check-artifact-drift/assets/mini-study --receipt receipt.json
```

The artifact check reports `match` for a sample dataset, the script that
summarizes it, and the generated table. In a copy of the sample, change
`data.csv` and run the check again to see the input drift.

```sh
python skills/check-cli-contract/scripts/cli_contract.py skills/check-cli-contract/assets/expected.json --exit-code 0 --stdout skills/check-cli-contract/assets/candidate.json --stderr skills/check-cli-contract/assets/empty.stderr
```

The CLI check exits with status 2 and reports `/totals/passed`. Use
`accepted.json` as stdout to see the passing case.

Try the cache skill with a [synthetic restore-step excerpt](skills/triage-cache-restore/references/examples.md).
It works with pasted text on its own. A local Cache Receipt JSON report can
provide line-numbered evidence.

## Install a skill

With npm available, run this from your project folder to install the artifact check.

```sh
npx skills add vxxqv/workflow-verification-skills --skill check-artifact-drift
```

Use `--skill check-cli-contract` for the command output check or
`--skill triage-cache-restore` for cache triage.
Add `--agent codex` or `--agent claude-code` to select where it goes.
See the [Skills CLI installation options](https://www.skills.sh/docs/cli).

For manual installation, copy the complete folder from `skills/` into the
matching location in your project. Keep `SKILL.md` and any bundled files
together.

| Agent | Project location | Example invocation |
| --- | --- | --- |
| Claude Code | `.claude/skills/check-artifact-drift/` | `/check-artifact-drift` |
| Codex | `.agents/skills/check-artifact-drift/` | `$check-artifact-drift` |

Substitute `check-cli-contract` or `triage-cache-restore` for the other skills.
[Claude Code skills](https://code.claude.com/docs/en/skills) and
[Codex skills](https://learn.chatgpt.com/docs/build-skills) describe discovery
and user-level installation.

The scripts read local files. The artifact recorder creates a new receipt after
the requested run has completed, and the CLI checker reads captured results
without starting the command.

## Development

Run `python -m unittest discover -s tests -v`. See [Contributing](CONTRIBUTING.md)
for adding a reproducer and [Security](SECURITY.md) for private reporting.

[MIT License](LICENSE).
