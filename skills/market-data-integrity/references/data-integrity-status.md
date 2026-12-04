# Data-integrity status snapshot — 2026-11-01 (BKK)

Living record. Each line states what is verified, how it was verified, and what is still open.
Update in place; do not append duplicate snapshots.

## Offsite: Binance USD-M bookTicker corpus, 2023-05 .. 2024-04 (12 months)

Public on Kaggle under `vldchatware/binance-bookticker-*`, redistribution approved by the owner
(31 Oct 2026) under Binance Market Data Terms of Use, license `Other`.

- `2305-08` — 5 members, 112.31 GB decompressed (2023-05..08)
- `2023-09-daily` 30 / 27.87 GB · `2023-10-daily` 31 / 35.73 GB · `2023-11-daily` 30 / 32.51 GB
  · `2023-12-daily` 31 / 45.23 GB
- `2024-01-daily` 31 / 68.27 GB, plus `2024-01` single-CSV verbatim archive 1 / 68.27 GB
- `2024-02-daily` 29 / 88.88 GB · `2403-04` 3 / 59.69 GB (2024-03..04)

Total 191 members, 470.49 GB decompressed of unique months (538.76 GB counting the duplicate
January archive). **Every member verified individually**: remote `Content-Length` + GCS MD5 vs the
locally computed inner-CSV hash. Zero mismatches. Local source zips pruned only after that check.

## Upstream gap: no bookTicker after 2024-04 (not a coverage hole we caused)

Verified against the S3 listing of `data.binance.vision`:

- `monthly/bookTicker/BTCUSDT` and `monthly/bookTicker/ETHUSDT` both stop at **2024-04**
- `daily/bookTicker/BTCUSDT` stops at **2024-03-30**
- `monthly/aggTrades/BTCUSDT` and `monthly/trades/BTCUSDT` continue through **2026-10**

So BBO history for 2024-05 .. 2026-10-25 exists nowhere locally and is not published by the
exchange. Free coverage of that window is trades-only; true BBO/L2 backfill would require a paid
vendor (Tardis.dev).

## Own-tape coverage

- Binance md recorder: **2026-10-26 .. present** (7 day dirs, ~4.2 GB). Nothing older is local.
- Hyperliquid recorder: running; 2026-10-31 has **1664 closed segments, 0 gzip failures**.
  Files in the current UTC day are open segments and legitimately fail `gzip -t` (no trailer
  yet) — never call those corrupt; only closed segments are certifiable.
- Oct 30 `_0001` HL segments are CRC-corrupt (known, gated in `exec_delta_joiner`); lost L2
  snapshots cannot be backfilled.
- Canonical futures klines DB: last bar 2026-11-01T12:49Z at time of writing — current.

## In flight: 2025-01 .. 2026-10 aggTrades + trades backfill

44 monthly ZIPs, 12.4 GB (aggTrades) + 19.1 GB (trades) compressed, each sha256-checked against
the published `.CHECKSUM` before acceptance (`~/.hermes/kaggle/binance-um-2025-26/`). Publish
blocked until the Kaggle weekly allowance resets (2026-11-02 18:21 BKK); then one public dataset
per kind, member-by-member remote verification, then local prune. Upload capped at 1 MB/s.

## Defect ledger closed on 2026-11-01

1. **403 means "absent or not yours", never "not ready"** — fake slug returns byte-identical text.
2. **"Absent" is only true at the instant you looked** — propagation scales with payload
   (19 min for 31 members, hours for a single 68 GB CSV). No fixed timeout is a rejection verdict;
   three 50-minute re-uploads were burned by violating this.
3. **The "200 GB private quota" explanation is retracted** — a 40 GB probe materialised twice.
4. **`dataset_list_files` paginates at 20** — one page reported January as 39.85 GB instead of
   68.27 GB. Verification per file was unaffected; size reporting was not.
5. **Hardlink staging**: `du` double-counts and deleting one link frees nothing; read `df`.
6. **Uplink saturation breaks unrelated TLS** — `fapi.binance.com` 4/4 timeout during upload,
   HTTP 200 in 0.3 s after it stopped. Fixed with a token-bucket pacer
   (`~/.hermes/throttle/sitecustomize.py`, `THROTTLE_BPS`), wired into the three monthly archivers.
7. **Kaggle's weekly upload allowance is account-wide** — a ~150 GB backfill returned
   `429 Weekly/Monthly Limit Exhausted` to four unrelated scheduled jobs. Bulk backfills must run
   *after* the month-end archives, never instead of them.

## Dukascopy SPX / WTI — CLOCK WAS 7 h EARLY, retimed 2026-11-02

**Read this before any intraday alignment.** Every bar in both stores was stamped 7 hours
early: `dukascopy-klines.py` built the day base with `time.mktime` (local tz = Asia/Bangkok,
UTC+7). Level anchors passed, so the original validation missed it; the tell was FOMC-day
volatility clustering at stored 11:00 instead of 18:00 UTC.

Repaired by `dukascopy_retime_fix.py` (1m +7 h, then 5m/1h/1d re-derived; backups at
`klines_<SYM>.db.pretime.bak`). Post-repair state:

- **SPX (`klines_SPX.db`)** — 1m 3,594,240 bars, `2020-01-01 00:00 → 2026-10-31 23:59` UTC;
  1d 2,496 rows. Sunday session opens 22:00 UTC; the 14:00 ET announcement window now shows
  sd 0.52% vs 0.34% in the pre-hour (was 0.11% vs 0.21% — an impossible inversion on the
  broken clock).
- **WTI (`klines_OIL.db`)** — same retime, same clock. Rows byte-identical to SPX counts.
- **Stale artefact:** `opec_transfer_seed_responses.csv` was computed on the old 07:00→07:00 UTC
  day grid. Regenerate before quoting any OIL/BTC event-panel number.
- Daily consumers: the 1d grid is now a true 00:00–23:59 UTC day whose close is the ~19:00–20:00
  ET print, not the 16:00 ET cash close.

BID-only 1m candles (`dukascopy-klines.py`, manual, resumable). Counting `1m` rows ÷ 1440 gives
committed days with no partial-day drift:

- **WTI (`klines_OIL.db`)** — complete to **2026-10-31** (was 5 days behind; topped off 2026-11-01).
  1m 3,594,240 bars, 1d 2,497 rows (2,125 with volume > 0). Anchor 2024-01-15 close 72.52 vs the
  documented 72.08, inside that day's 71.22–72.95.
- **SPX (`klines_SPX.db`)** — complete to **2026-10-31** (was 297 days behind). 1m 3,594,240 bars
  from 2019-12-31 17:00Z, 1d 2,497 rows (2,127 with volume > 0). Anchor 2024-01-15 close 4,763.72
  vs documented 4,777.71, inside that day's 4,760.21–4,788.73.

Both drained on 2026-11-01 under the documented pace (~3 s/day, wrapper backoff): 297 SPX days in
~2.5 h. The failure that preceded it was the documented ban ladder misread as a UA bug — see
`references/dukascopy-backfill.md`.

Trap for any daily consumer: these stores are **calendar-padded to 1,440 rows/day**, closed days
carrying `volume_base = 0` and flat OHLC. Filter `volume_base > 0` (370 SPX / 372 OIL fake days)
before regime fitting or event studies, or the model learns 370 zero-return days that never
happened.

The integrity defect is not the bars, it is the archive:

- Kaggle `duka-klines-raw` contains **only `klines_SPX.db.bin`** (99.5 MB) against a 743 MB local
  DB — a stale snapshot — and **no OIL at all**. WTI therefore exists as a single local copy of
  837 MB on a disk that has been at 98% twice this week.
- `kaggle_duka_snapshot.py` already lists both DBs, so this is a failed/partial run, not a scoping
  bug. The 2026-11-01 run died on the account-wide Kaggle 429 caused by the bookTicker backfill.

Rule: a snapshot job that has never produced a file for a given DB must be treated as unarchived
data, not as "covered by the snapshot schedule". Check `dataset_list_files` per DB.

## Open items

- Publish the 2025-26 trades backfill after 2026-11-02 18:21 BKK; verify every member.
- Re-measure the capped upload rate with `netstat` on the first post-reset archive run.
- Decide whether trades-only coverage for 2024-05 .. 2026-10 is sufficient, or whether BBO for
  that window justifies a paid vendor.
