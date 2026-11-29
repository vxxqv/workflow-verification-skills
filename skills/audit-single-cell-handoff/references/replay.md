# Replay a handoff

Use [CellMeta Receipt 0.2.1](https://github.com/vxxqv/cellmeta-receipt/releases/tag/v0.2.1) and [Counts Matrix Receipt 0.4.0](https://github.com/vxxqv/counts-matrix-receipt/releases/tag/v0.4.0) to reproduce the bundled example. Verify release downloads using their checksum manifests. The portfolio has a [walkthrough for verifying the Python wheel](https://vxxqv.github.io/guides/release-verification/#example).

The metadata input is a typed CellMeta snapshot. Export it with your format's documented adapter. A counts bundle describes the matrix orientation and points to a Matrix Market file and its feature and observation sidecars. Preserve the original identifiers in every export. [CellMeta formats](https://github.com/vxxqv/cellmeta-receipt/tree/v0.2.1#export-native-metadata) · [Counts bundle format](https://github.com/vxxqv/counts-matrix-receipt/blob/v0.4.0/docs/receipt-format.md)

## Synthetic example

Run from the installed skill folder. Use a fresh working directory or fresh output names. A comparison with a finding writes JSON and exits `1`, so capture each exit code before starting the next command. Run commands individually when the shell stops on nonzero exits.

```sh
cellmeta-receipt check assets/synthetic/baseline/metadata.json assets/synthetic/candidate/metadata.json --policy assets/synthetic/allow-row-reorder.json --counts-only
counts-matrix-receipt compare --baseline assets/synthetic/baseline/bundle.json --candidate assets/synthetic/candidate/bundle.json --counts-only
cellmeta-receipt check-axis assets/synthetic/baseline/metadata.json assets/synthetic/candidate/observations.tsv --binding keyed --counts-only
cellmeta-receipt check-axis assets/synthetic/baseline/metadata.json assets/synthetic/candidate/observations.tsv --binding positional --counts-only
```

| Check | Exit | Finding |
| --- | ---: | --- |
| Metadata with reorder allowed | 0 | Same typed values by literal ID |
| Labelled counts | 1 | Four changed entries with the same row totals, column totals, and nonzero count |
| Keyed binding | 0 | Every original ID appears exactly once |
| Positional binding | 1 | All three row positions have different observation IDs |

The IDs `001`, `01`, and `1` are distinct. The source snapshot in each folder has the same ordering as its own matrix sidecar. The example allows metadata reorder to demonstrate the independent count check. Omit the reorder policy if it was never authorized. The binding example combines the **baseline metadata** with the **candidate sidecar**. Its aggregate report records one reorder finding. Compare the ordered IDs locally to see the three changed positions.

## Adapt it to the supplied exports

- Use the typed snapshots and manifests from the same named baseline and candidate export stages. For binding, use the pair actually consumed together.
- Omit `--policy` when no changes have been authorized. For a keyed subset, add `--expected-observations ROSTER.tsv` using the planned exact membership. Keep individual receipts and their exit codes.
- Add `> name.json` to save stdout using a shell that preserves UTF-8, or capture the process bytes with a small script. Save stderr separately if you need local debugging.
- Use detailed output in local review when the responsible user needs exact witnesses. Counts-only CellMeta receipts can retain source fingerprints. Counts-only matrix receipts omit source digests and row or column witnesses, but still include dimensions and totals.
