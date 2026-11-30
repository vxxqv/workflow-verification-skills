# Changelog

## 0.4.0 · 2026-11-30

- Added **Check Source Archive** for Codex and Claude Code. It compares a local source ZIP with every tracked file of an exact Git commit and reports missing, extra, and changed files. It can identify CRLF/LF differences while still failing the exact byte check.
- Added a worked verification of the published ResultReview 0.2.0 Zenodo ZIP, covering all 71 committed files.
- Added a source ZIP verification step to the Windows and Linux test matrix. Synthetic tests cover SHA-1 and SHA-256, prefix handling, checkout line endings, and invalid inputs.

[Earlier releases](https://github.com/vxxqv/workflow-verification-skills/releases).
