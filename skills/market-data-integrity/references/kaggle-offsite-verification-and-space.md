# Kaggle offsite verification: decompressed files and disk-space gate

For Kaggle datasets created from ZIP inputs, Kaggle may decompress at ingest and retain the archive's top-level directory. The file identifier can therefore be `<zip-stem>/<inner-file>` rather than the original `.zip` name. Inspect the live inventory with `kaggle datasets files -d <owner>/<slug>` and use its exact `name` when requesting a single file; do not infer object names from upload inputs or trust zero-size dataset-list summaries.

Before download-back hashing, compare the actual remote object size with available scratch space. A single CSV can be tens of GB; an oversized local verification download can exhaust the volume. Keep scratch scoped to the current verification and remove only known partials on failure. Do not mark an asset verified until its content hash is checked.

The streaming-hash alternative for files larger than available scratch has not yet been validated. Do not resume an oversized local download on a volume that cannot hold it.

## HTTP 403 means "absent or not yours" — never "not ready yet" (2026-10-31)

An access-token request for a dataset the account cannot see returns **403 Forbidden** on
every per-dataset endpoint (`GetDatasetStatus`, `ListDatasetFiles`, `DownloadDataset`).
Proof: the fake slug `vldchatware/definitely-not-a-real-slug-xyz123` returns byte-identical
text to a missing real dataset. So 403 is an EXISTENCE result. Never poll it as a readiness
signal, never retry it, and never report it as an auth or rate-limit problem.

Existence is confirmed only by `kaggle datasets list --mine` (or the API `dataset_list`) containing the ref.

## "Absent" is only true at the instant you looked (correction, 2026-10-31)

Post-ingest propagation for multi-GB datasets is **minutes to hours**, not seconds, and it scales
with payload. Measured on the same day: 7 files / 9.4 GB -> ~3 min; 31 files / 68 GB -> ~19 min;
single 68 GB CSV -> still invisible after a full hour of polling, fully present hours later.
Both quota probes below were likewise read as "rejected, never listed" after 6 minutes and both
existed on a re-check. So no fixed timeout is a rejection verdict: record the intent, re-check
later, and never re-upload on an absence verdict — that is how 3 x 50-minute transfers were burned.

`list --mine` transport errors (SSL `UNEXPECTED_EOF_WHILE_READING` against api.kaggle.com,
common under upload saturation) return **unknown**, not absent. Treating unknown as absent is
the same defect one layer down.

## `dataset_list_files` is PAGINATED at 20 — never sum a single page

`kaggle datasets files` / `dataset_list_files` returns only the first 20 entries by default.
Summing one page silently understates a dataset (31 daily files reported as 20 files / 39.85 GB
instead of 68.27 GB). Loop `next_page_token` with `page_size=100`
(`kaggle_sdk`: `ApiListDatasetFilesRequest(owner_slug=..., dataset_slug=..., page_size=100,
page_token=...)`) before quoting sizes or counts. Verification per file is unaffected — it
queries objects one at a time.

## Uploading starvation starves other outbound TLS (2026-11-01)

A multi-GB Kaggle upload saturates the uplink and breaks unrelated HTTPS clients on the same
host: TCP connects in ~0.05 s, then the TLS handshake stalls past 10 s on most CloudFront edge
IPs. `fapi.binance.com` (all four `fapi*` hosts, `api.binance.com`, `data.binance.vision`) timed
out 4/4 during transfer and returned HTTP 200 in 0.3 s the moment the upload stopped. Before
blaming the API, the DNS, or the client: stop the transfer and re-probe. Readers that keep their
cursors on failure (KZ forward-test watcher) lose nothing and backfill once the link clears;
adding retries does not help, the handshake has no latency budget left.

**Fix in place: `~/.hermes/throttle/sitecustomize.py`** — a token-bucket that paces
`socket.send`/`sendall`, activated only when `THROTTLE_BPS` is set and imported automatically via
`PYTHONPATH=~/.hermes/throttle`. Verified 1.04 MB/s against a 1 MB/s setting; loopback and unix
sockets are exempt (`THROTTLE_INCLUDE_LOCAL=1` overrides for testing). Wire it as

    export THROTTLE_BPS="${THROTTLE_BPS:-1048576}"
    export PYTHONPATH="$HOME/.hermes/throttle${PYTHONPATH:+:$PYTHONPATH}"

in front of any python uploader. 1 MB/s against this link's ~2.3 MB/s measured ceiling leaves
roughly half the uplink for handshakes. It is now set in the three monthly archive scripts
(binance-md, hl-md, duka-klines). Verify with `bash -n` and by checking that
`socket.socket.sendall.__module__` mentions sitecustomize only when the env var is set.

## Kaggle enforces a WEEKLY upload allowance — bulk backfills starve the routine jobs (2026-11-01)

Pushing ~150 GB of daily splits in one session exhausted the account's weekly upload allowance:
every subsequent Kaggle call from the monthly archive watchdogs returned
`HTTP 429: Weekly/Monthly Limit Exhausted. Your limit will reset at <timestamp>`. Four scheduled
jobs (binance-md archive, recorder daily, event-label feed, and the HL/duka archives) failed on
exactly that error — the backfill silently blocked the operator's own month-end archival.

So a bulk offload is not free even when datasets are public: the limit is per account, not per
dataset. Before starting a multi-day corpus upload, check the reset timestamp, run the routine
monthly jobs FIRST, and expect them to be unavailable until the allowance resets. Public vs
private does not exempt the bytes.

## Measured payload envelope (2026-10-31)

| payload | upload | decompressed | files | result |
|---|---|---|---|---|
| single CSV | 8 B | 8 B | 1 | OK |
| 1 UTC day bookTicker | 164 MB | 1.13 GB | 1 | OK, GCS MD5 verified |
| 7 days bookTicker (daily split) | 1.45 GB | 9.39 GB | 7 | OK, all 7 MD5 verified |
| 1 month bookTicker, daily split | 8.7 GB | 68.27 GB | 31 | OK, all 31 MD5 verified (~19 min to materialize) |
| 1 month bookTicker, single 68 GB CSV | 6.95 GB | 68.27 GB | 1 | OK — visible only hours later (see below) |
| synthetic | 136 MB | 40 GB | 1 | OK (materialized late) |
| synthetic | 136 MB | 40 GB | 1 | OK (materialized late) |
| 2 months bookTicker | 15.2 GB | 157 GB | 2 | never materialized in hours |
| 4 months bookTicker | 17.2 GB | ~130 GB | 4 | never materialized in hours |

The two failures below share one property the successes lacked at the time: **individual
decompressed member files of 68-89 GB** and a dataset total of 130-157 GB. That reading was
later disproved for 68 GB (that dataset did materialize, see the propagation section); treat the
failures as *unexplained delays*, not as size rejections. Daily splits are still the preferred
unit — members of 1-2 GB keep per-file hashing diagnostic and let a single day be re-fetched
without touching the rest — but do not claim a size ceiling that was never reproduced.

## Staging with hardlinks: du lies, deletion frees nothing until every link is gone

Staged shard dirs are built with `ln` (hardlinks) against the source ZIPs, so `du -sh` on each
directory counts the same inode repeatedly and reports phantom gigabytes (`_shards` showed 43 GB
while `_stage` held those same inodes). Removing one link frees zero bytes: deleting the daily
output dir still left free space unchanged because the publish dir held a second link to every
file. Check `ls -l` link counts and remove ALL links before expecting a `df` change, and read
`df` — not `du` — when deciding whether a multi-GB build can start.

## Absolute-path gotcha

`df` on macOS: `df -g /System/Volumes/Data` gives free GB in field 4. A build that needs ~9-10 GB
should refuse to start below ~10 GB free; enforce that in the driver, not by eye.



It was inferred from a synthetic 40 GB probe that appeared rejected. That probe later
materialized, twice (80 GB private coexisting with public bulk). Quota was never the binding
constraint in the observed failures; payload shape was. Distribution across datasets is still
worth doing for its own reasons (per-dataset 200 GB limit is documented), but do not cite
quota as the cause of a disappearing create.

## `dataset_list_files` paginates at 20 (2026-11-01)

The Python SDK returns **20 files by default**. A 22-member dataset therefore lists as 20, which
reads exactly like "two members are missing" — and right after a fresh publish that is the
obvious, alarming conclusion. It is wrong.

Check counts with the CLI, which walks every page:

`kaggle datasets files <owner>/<dataset> | tail -n +2 | awk -F, '{print $1}' | wc -l`

Cross-check membership, not just the count: the same command's first field is
`<month>/<month>.csv` per member, so a sorted diff against the expected months proves which
month — if any — is genuinely absent.

Also: the size change that looks like corruption is not. Kaggle expands uploaded ZIPs, so the
listed member is the **inner CSV** — 12.35 GB of aggTrades zips listed as 62.65 GB, 19.05 GB of
trades zips as 120.11 GB. Verify against the inner-CSV length recorded before upload (what the
verifier does), never against the zip size.

## Public vs private

`kaggle datasets create` ignores `isPrivate` in `dataset-metadata.json` — pass `-u/--public`,
or flip afterwards with `kaggle datasets metadata <ref> -p <dir> --update` where the metadata
file carries `"isPrivate": false`. Flipping an existing dataset is metadata-only: no data is
re-uploaded and no new version is created. Public datasets do not consume the private
allowance, and redistributing exchange archives publicly is a licensing decision that needs
the owner's explicit approval (Binance Vision data: Binance Market Data Terms of Use; the
binance-public-data repo itself is MIT).
