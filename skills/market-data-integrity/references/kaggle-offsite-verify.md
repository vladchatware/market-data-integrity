# Kaggle offsite verify — bookTicker rescue saga + Vision access probes (Oct 2026)

Session-level detail backing §7 of this skill. Dates: 2026-10-26 → 2026-10-28.

## The dataset

- Asset: Binance Vision BTCUSDT bookTicker, the ONLY public historical substrate,
  2023-05 → 2024-04 monthly zips (April = dead shell, collector died 2024-04-01 06:47 UTC).
- 12 zips, ~53.55 GB staged at `~/.hermes/kaggle/binance-bookticker-hist/_stage/`.
- Offsite target: Kaggle `vldchatware/binance-bookticker-hist` (private).

## Incident 1 — atomic create rollback (2026-10-27/28)

`BTCUSDT-bookTicker-2024-01.zip` (6.48 GB) died at ~80% during the FIRST create attempt.
Result: `datasets list --mine` showed the dataset ABSENT — ~35 GB of successful uploads
erased by full rollback. 403-on-nonexistent-handle confirmed the doctrine: Kaggle CLI
`create` is atomic; there is no partial dataset to resume into.

Fix shipped: manifest hash reuse (same 12 zips + sizes → no 53 GB re-hash on retry;
local `.CHECKSUM` bit-verify against Vision before upload per file) + a 20-line
rerun-on-failure wrapper (`bookticker_upload_loop.sh`: 15-min cooldown, success ONLY on
`_stage/verified.json`, 40-pass cap).

## Incident 2 — the verify design was a disk bomb (2026-10-28)

Original script's post-create path: poll `datasets status` (403s forever under
access-token auth ⇒ 3h budget burned on guaranteed 403s), then on success download-back
the WHOLE dataset into /tmp for sha256 compare — 53 GB into a volume with 14 Gi free.
It would have reported success while filling the disk.

Rewrite (survives in `bookticker_rescue_upload.py`):
1. Existence: `datasets list --mine` (works). Never `datasets status` under token auth.
2. Readiness probe: download SMALLEST file (2024-04, 37.8 MB) via `datasets download -f`.
3. Verify: per-file download → stream-hash → delete. /tmp never holds >8.3 GB (largest
   single file), volume never at risk. verified.json only on 12/12 content-sha match.
4. Holes found ⇒ one version push (`create ... -m`), re-verify. Create (first version,
   no -m) only if dataset absent.
5. Landmine: Kaggle may DECOMPRESS zips at ingest — `-f name.zip` can deliver the inner
   CSV under either name. `fetch_file(name, inner)` accepts both, hashes what arrives.

## Diagnostics traps hit

- Chained probe (`ls | grep -i "verif\|json"; ps -p PID; ... ; kaggle list | head`)
  exited 0 with ONE line of output — diagnostic noise, inconclusive. Read outputs
  individually; a busy-wait python at 0% CPU with zero sockets can still be legitimately
  status-polling, not hung — read the script before killing.
- Auth on this box: access token only (`~/.kaggle/access_token`, Bearer header), NO
  kaggle.json. Direct REST reads work: `GET /api/v1/datasets/list?user=...` with
  `Authorization: Bearer <token>`.

## Incident 3 — atomic create appeared successful but dataset rolled back (2026-10-30)

The split uploader uploaded the 2024-01/02 shard for ~65 min, then polled the
per-file download endpoint for hours on HTTP 403. `datasets list --mine`
showed the slug absent; the create was atomic and had rolled back. A successful
CLI process exit/progress bar is not proof the dataset exists. After every
`datasets create`, require the slug to appear in `datasets list --mine` before
probing files. If absent after bounded propagation retries, report create
failure and retry the whole shard; never poll a download 403 as readiness. The
split uploader now follows that rule and hard-fails HTTP 403 immediately.

- 2026-10-28, OPEN from this IP: `data.binance.vision` HEAD 200s with true
  content-lengths (monthly bookTicker + klines); range-GET 20 MB @ 4.7 MB/s.
- S3 listing endpoint `s3-ap-northeast-1.amazonaws.com/data.binance.vision?list-type=2&prefix=...`
  returns full XML Key+Size inventory — the 12-zip list matched local stage byte-for-byte
  on sizes. The portal root `data.binance.vision/?list-type=2` returns HTML, not XML —
  always use the S3 endpoint for listings.
- 2026-10-27 audit: monthly window still live; 2025/2026 404s were eras that never
  existed, not deletions. Access has flapped at least twice across the two days —
  hence the standing rule: offsite regardless of source reachability (upkeep law).
- Wrong-path trap: futures bookTicker is under `monthly/` — `daily/.../2024-04.zip`
  404s while the monthly file is live.