# Live compressed JSONL integrity checks

Use this when a downstream joiner reads `.jsonl.gz` files produced by a live recorder.

- Treat scans of a file with an open gzip writer as provisional. EOF/trailer checks are incomplete while the writer is active; validate again after close or rotation.
- Parse each JSONL line structurally (`json.loads`), not with substring offsets into raw text. Malformed records must not abort the whole batch, but they must be counted and attributed to source file/line or time interval.
- Skipping malformed input is crash containment, not integrity recovery. Mark output quality degraded; do not mark affected windows valid if the missing record's timestamp cannot be trusted.
- Include malformed-record counts and a quality verdict in the output artifact. A successful process exit or non-empty output alone does not certify input completeness.
- Test both the malformed-line parser behavior and the integration-level quality status. Keep the raw source unchanged until its storage/recorder cause is understood.
