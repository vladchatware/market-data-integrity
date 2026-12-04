# Vision bookTicker purge — 2026-10-26

Binance Vision deleted its futures/um bookTicker archive on 2026-10-26,
mid-download-run. First-place record of what happened, how it was verified,
and the builder adaptations that now exist.

## Timeline (UTC)
- Oct 25 20:46 — holdout chain starts (2024-02 → 2026-10, 2 passes).
- 2024-02 + 2024-03 derive normally (~4–19 min/day, real downloads).
- ~01:00 Oct 26 — daily bookTicker 2024-03-31 downloads fine.
- 01:08 — every month from 2024-04 crashes `tick=None` in seconds:
  daily bookTicker 404s began MID-RUN (progressive server-side deletion).

## Ground truth (S3 listing, not probes)
`data.binance.vision/?prefix=` returns a JS HTML shell — query the bucket:
`https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?prefix=data/futures/um/daily/bookTicker/BTCUSDT/&max-keys=1000`
(page via `NextContinuationToken`).

- daily bookTicker zips: 2023-05-16 → **2024-03-30** (320 files, contiguous)
- monthly bookTicker zips: 2023-05 → **2024-04** (nothing later)
- bookDepth + aggTrades daily archives: UNAFFECTED (complete, still growing)
- spot/ bookTicker: absent too — no alternative public source

## Substrate consequence
bookTicker-based tensors (spread/mid features) are derivable ONLY for
2023-05..2024-04. 2024-01–03 were derived pre-purge; 2024-04 derives from
the monthly zip (recovered pre-purge, sha256-verified). 2024-05→2026-10
holdout months are permanently unavailable. Registered as Amendment 03 in
`~/.hermes/data/futures/exec_delta_registration.md`.

## Builder adaptations (vision_tensor_builder.py, verified live)
- `fetch(bookTicker)` → monthly-zip fallback; stall-guarded curl
  (`--retry 5 --retry-all-errors --speed-limit 10000 --speed-time 60 -C -`)
  — this box silently stalls long transfers, and `-C -` resumes partials.
- Chunked sha256 (a month zip can exceed RAM; never `read_bytes()` the hash
  input).
- `parsed()` stream-extracts ONE UTC day per call from the month zip into a
  day-npz (atomic `.part` → replace). NEVER materialise the month: a
  6.7GB zip / ~775M-row month OOMs the 8GB box. First extraction
  (2024-03-31, csv tail) took ~25 min — one-time per day.
- `prune()` never deletes bookTicker csv/zip or month zips (irreplaceable);
  depth/aggTrades day-level pruning unchanged.
- `load_unit()` raises an explicit purge RuntimeError on tick=None;
  `main()` catches it → gate-keeps the day ("KEPT raw (fetch failure)") so
  pass 2 retries instead of the chain dying.

## Pitfalls hit (do not repeat)
- Misdiagnosed a COMPLETE 6.7GB download as "stalled" by guessing ~15GB
  from an early probe; ~40 min burned on a false alarm. Always `curl -sI`
  the Content-Length BEFORE stall diagnosis — byte-growth checks are
  meaningless without the expected size.
- "Parse the whole month" steps on bookTicker-scale files are crashes on
  the 8GB box, not slow steps — stream per-day from the zip.
- Disk at 100% (87GB cache accumulation) amplified the purge into instant
  failures; free-disk state is part of any fetch-failure diagnosis.
