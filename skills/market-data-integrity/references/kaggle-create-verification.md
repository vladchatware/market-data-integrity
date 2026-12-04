# Kaggle create verification

For large dataset offloads, a successful byte-transfer message is not proof that Kaggle registered the dataset. The Kaggle CLI implementation's `dataset_create_new_cli` prints an API-level creation error but does not necessarily set a nonzero process exit code. Therefore, inspect the full command output and specifically distinguish `Dataset creation error` from `Your private Dataset is being created`; do not use return code alone.

Acceptance requires all of:
1. Exact `owner/slug` appears in `kaggle datasets list --mine`.
2. Remote file enumeration contains every manifest-listed shard file.
3. Remote file metadata/content hashes match the staged source.

Keep transfer, registration, and verification as separate statuses. If a create command finishes but the dataset is absent from the listing, do not retransmit the same multi-GB payload automatically. Preserve the complete CLI output, query the exact slug/status/files, and diagnose the API response first. During reporting, answer directly: say whether the bytes transferred, whether the dataset is registered, and whether content verification passed.
