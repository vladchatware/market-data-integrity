---
name: market-data-integrity
description: Use when data gaps, stale pipelines, or suspect ML labels.
version: 1.1.0
metadata:
  hermes:
    tags: [data, klines, gap-healing, pipeline, sqlite, binance, hyperliquid, supervision, labels, ml-dataset, closure-audit]
    related_skills: [data-management, execution-environments, trading-strategies]
---

# Market Data Integrity

Procedures for answering "is our market data actually there, complete, and current — and
who is reading it?" Use before any backtest, research, or dataset build that depends on
local history.

`data-management` documents the *architecture*; this skill documents the **audit and repair
procedure** plus the failure modes that have actually bitten us. Where the two disagree about
current state, trust this one only after re-verifying live — every fact here carries a date.

## 0. Every repair proposal must open with the open retraction set

the operator, 2026-11-24: *"when I've asked what to repair, you should mention that."* When asked what
needs repairing, or when proposing repairs, **enumerate the outstanding retraction set first** —
before dataset-level findings, before any new gap. The retraction set is the list of measurements
already declared void; repairing data while quoting a retracted number is the one failure mode that
silently poisons everything downstream.

Current standing set: `integrity-repair-2026-11-03` retracted the KZ numbers for **gate-lookahead,
fill-bar-TP, pre-fill-high**. Consequence: any KZ-derived figure whose artifact predates 2026-11-03
(`gbt_full_holdout.txt` 2026-09-22, `kz_touch_v4.db` 2026-10-22) is **do-not-quote** until it is
re-derived on post-repair labels — including attractive ones such as the +0.467R `sweep_reclaim`
class spread. Quote the retraction status in the same breath as the number.

Rule: repair scope = (retraction set) + (dataset defects) + (cadence/source-boundary facts). In that
order, every time.

## 1. Identify the canonical store by evidence, never by filename

Three different things can look like "the klines DB":

| Thing | Verdict |
|---|---|
| `~/.hermes/data/futures/klines_futures.db` | **Canonical (2026-11-01).** BTCUSDT clean series; verified 288 bars/day, 0 gaps >10 min since 2026-09-01, last 5m bar 2026-11-01T12:50Z |
| `~/.hermes/data/futures/klines_{OIL,SPX}.db` | Separate instruments, same schema — not BTC |
| `~/.hermes/data/futures/md_status_history.db` | Recorder status.json history (2026-11-07). 15m sampler `md-status-sample.py` (cron `5ebc880ad77f`) appends binance-md + hyperliquid-md snapshots; alert-only mode pings when a venue's newest sample is >30m old. Backfill captures each frozen session's final snapshot exactly once (keyed by started_utc — day-roll or crash both covered). Counters are per recorder session: segment/rate queries by (source, tape_date, started_utc); deltas across a restart are resets, not regressions. |
| `~/.hermes/5m-catchup/klines.db` | **Legacy, venue-mixed — never train on it** (was called canonical in the 2026-09-21 audit; superseded by the `data/futures/` migration) |
| `~/.hermes/data/klines.db` | Orphan (0 bytes, no live reader) — quarantined 2026-09-21 |
| `~/.hermes/data/btc-5m/ledger.csv` | Trade records, **not bars** |

Schema note: the `klines` table keys timeframes on **`timeframe`**, not `interval`. Counting
without that filter mixes 1m/5m/1h and makes "latest bar" look fresher than the 5m series really is.

Rules that came out of getting this wrong:

1. **`lsof <db>` identifies the live writer.** On 2026-09-21 that was `bun … btc-stream.ts`
   holding `5m-catchup/klines.db` — not the plist name, not the obvious script.
2. **Grep for readers before declaring a store dead or empty.** Readers were the whole
   `5m-catchup/research/` + `nautilus/` tree (cpvc_backtester, tsmom backtests, novel_search,
   edge runners, final gates) plus `btc-agent-benchmark.py`, `btc-offkz-benchmark.py`,
   `heal-tick-data.py`.
3. **A cron reporting `ok` proves nothing.** Check the artefact, not the status field.

## 2. Verify coverage with bars-per-day, then a gap query

```bash
DB=~/.hermes/5m-catchup/klines.db   # expected 288 bars/day at 5m
sqlite3 -header -column "$DB" "select date(open_time/1000,'unixepoch') d, count(*) bars
  from klines where timeframe='5m' and open_time > strftime('%s','2026-08-20')*1000
  group by d order by d;"

sqlite3 "$DB" "with t as (select open_time o, lag(open_time) over (order by open_time) p
  from klines where timeframe='5m' and open_time > strftime('%s','2026-07-23')*1000)
  select datetime(p/1000,'unixepoch')||' -> '||datetime(o/1000,'unixepoch')
  ||'  '||cast((o-p)/60000 as int)||' min' from t where (o-p) > 600000 order by p;"
```

⚠️ **SQLite type-comparison trap:** `strftime('%s', …)` returns **TEXT**, and TEXT compares
greater than INTEGER, so `open_time > strftime('%s','…')` silently matches **zero rows**.
Always multiply: `strftime('%s','…')*1000`. A check that returns nothing must be suspected of
this before you conclude "no gaps".

## 3. Heal the gaps

The healer already exists — the recurring bug is that it is **not scheduled**.

```bash
HEAL_LOOKBACK_DAYS=30 python3 ~/.hermes/scripts/heal-tick-data.py   # daily job
HEAL_LOOKBACK_DAYS=60 python3 ~/.hermes/scripts/heal-tick-data.py   # historical sweep
~/.hermes/scripts/heal-klines-cron.sh                               # watchdog wrapper (silent when healthy)
```

- Heals 5m candles from the Binance API, then rebuilds 15m/1h/4h/1d from the healed 5m.
- **The lookback gates detection.** Holes at or behind the window edge are missed — a 14-day
  lookback left 09-01→02 and 09-06→07 unhealed; 30 days caught them; 60 days found nothing left.
  Escalate the lookback, don't rewrite the detector.
- Exit semantics: only 5m backfill + TF rebuild drive the exit code. **HL L2 gaps are
  unrecoverable** (no historical L2 API) — report them, never treat them as failure.
- Verification: bars/day back to ~288 and an empty gap query.

## 3b. Bad prints survive every gate we run (found 2026-11-02)

Binance Vision 5m klines contain single-bar spikes that pass all the checks above — row count,
monotonic timestamps, CHECKSUM, gzip CRC. Example: **BTCUSDT 2021-07-26 01:00 UTC** carries
`high = 48,168.60` while the neighbouring bars sit at 36,700–39,000 **and the same bar closes at
38,925** — a +36% wick that reverts inside the bar. It survives into the daily bar (day range 36.9%)
and it poisons any stop-fill, MAE/MFE or barrier simulation for that day (measured MAE 13.3% = 12.31σ).

Rule: **coverage and hash gates do not detect bad prints.** Any stop-based, barrier-based or
excursion-based study needs a per-bar sanity filter before use:

- flag a bar when `(high - max(open, close)) / open` or `(min(open, close) - low) / open` exceeds a
  threshold (e.g. 8× the 20-day median bar range), especially when the bar closes back inside;
- **quarantine, don't repair** — never overwrite an archive bar; keep the row and mark the day;
- report the count of quarantined bars per study so the sample size stays honest.

Found while computing MIN/MAX excursions for the short book: the outlier was visible only because a
k-means cluster came out with n=1.

## 3c. Synthetic 24/7 padding in Dukascopy index/commodity series (found 2026-11-12)

**Default rule (universal, not per-dataset):** an absent observation is *missing*, never zero.
No zero-fill, forward-fill, interpolation, or resampling-over a gap to complete a grid — in
ingest, resample, feature build, or metrics. Filler bars and flat-filled rows are the same
defect as a `0` written where a tick did not arrive: both manufacture signal, and the second
one also fakes zero flow (a hole read as "no buying" instead of "no data"). Carry gaps
explicitly — absent rows, NULLs, or a coverage flag every consumer must handle. The
Dukascopy case below is the measured instance of this rule, not its scope.

`klines_SPX.db` and `klines_OIL.db` are padded to a continuous calendar grid with
**zero-volume filler bars**: `open == high == low == close`, `volume_base = 0`, one set
per hour for every calendar day including Saturday and Sunday.

Measured 2026-11-12:

- SPX 1h: **55,314 / 130,032 bars (42%)** are padding. Exactly 18,576 bars on each of the
  seven weekdays — perfectly uniform, the giveaway signature of a filled grid.
- OIL 1h: **44,085 / 130,032 (34%)**.
- The stored `1d` series is the same padding at daily resolution: 774 bars on *every*
  weekday and 795–1,071 consecutive identical closes.

Effect on indicators: ATR, momentum, efficiency ratios, and any bar-count window silently
include 34–42% synthetic zero-range bars, so a "20-bar ATR" is really ~12 real bars and a
"10-bar momentum" spans weekends of no trading.

**The measurement that proves it matters** — same rule, same files, only the filter changed:

```
SPX TSMOM, unfiltered : -0.158R  t=-5.07   (false significant negative)
SPX TSMOM, vol>0 only : -0.075R  t=-2.26
pooled 3-asset, unfilt: -0.056R  t=-2.14
pooled 3-asset, vol>0 : -0.007R  t=-0.23   (null stands, and is tight)
```

Two opposite conclusions from one dataset. Rule: **every reader of these files must filter
`volume_base > 0` before bucketing**, and the fix belongs at the data layer (rebuild the
series without filler) rather than being re-implemented per script. Prior regime-dial
HMM/JM fits on these files inherit the risk and are flagged for re-check.

## 3d. ML datasets: labels have no coverage gate (found 2026-11-22)

Bars get counts, monotonic timestamps, hashes and gap queries. **Labels get none of that** —
and a wrong-signed label is indistinguishable from a weak model. It survives every gate we
run, then gets read as "the representation carries no signal".

Rule: every labelled corpus gets a **necessary closure** test before a fit, and the repair is
verified with a **different instrument** from the one that made it.

- 2026-11-22, Laya implication corpus (925 pairs): **175 breached `P(A) <= P(B)`**. Live
  Polymarket books proved the venue monotone and the corpus inverted (`countries struck by
  israel`: >=4 countries bid **0.863** vs >=6 ask **0.004**). Structural re-derivation from
  rung order only: **72 flipped, 133 quarantined, 720 ok** => 792/925 sound. Quarantined
  families were not nested at all — `fed rate` is an exact-level ladder (non-monotone in the
  level, 80% of mass on one level) and `anthropic valuation` carries `(LOW)/(HIGH)` tags the
  live book reversed 3/3.
- **Blast radius is the verdict:** 21% of train rows and 47% of held-out rows were affected,
  so the prior "held-out AUC 0.709" measured a corrupted target and is **void** — neither a
  pass nor a conviction of the model. Say "void", never "superseded".
- Gate the ML shape too, not only the labels: join key (that feature cache had **none** to the
  pair file), effective n (1510 rows / 63 families; eval = 301 rows / **5** near-pure-label
  families, so a 0.90 per-question bar was untestable), within-unit label contrast, per-family
  class balance.
- Procedure, family dispatch table, pitfalls: `references/ml-dataset-and-label-integrity.md`.
  Reusable auditor: `scripts/label-closure-audit.py` (adapt the regexes, keep the steps).

## 3e. bookTicker supply ENDS 2024-04-01T06:46:50Z (upstream, not our archive) — verified 2026-11-24

Corrects an earlier mis-audit that called the archived April-2024 month "truncated" by
comparing raw file sizes. **The archive is faithful; the world's supply stops.**

Evidence — compression ratio of our uncompressed CSV to Binance's monthly zip, six months:

```
month     src GB   ours GB   ratio
2023-05     1.98     15.17   7.65x
2023-06     4.57     35.87   7.85x
2023-07     3.88     30.04   7.74x
2023-08     3.93     31.22   7.94x
2024-03     6.71     59.39   8.85x
2024-04     0.04     0.3038  8.05x   <- same ratio, so April is a faithful copy too
```

A 2.4x thickness step between 2023-05 and 2023-06 is *market volume*, not data loss — the
ratio tracks its own source exactly (7.65x vs 7.85x). Size alone can never audit this class;
the ratio to source is the invariant.

What the source actually contains for April 2024: `bookTicker-2024-04.zip` (37.8 MB zip,
303.8 MB CSV, 3,223,964 rows) spans **2024-04-01 00:00:00Z → 2024-04-01 06:46:50Z only** —
6.78 h, 0.94% of the month, no internal gaps, 395,582 rows/h (normal ~110 rows/s density).
Daily files for every April day return HTTP 404; **monthly 2024-05 and onward return 404 too.**

Consequences for anything upstream:
- Full-depth (bookTicker) history is available **2023-05 → 2024-04-01T06:46:50Z only**. There is
  no free source after that: aggTrades/trades carry no depth, and our own recorders only start
  2026-11-10 (`binance-md`, 20 GB) / Hyperliquid `hyperliquid-md` (1 GB).
- Any L2 / adverse-selection / fill-quality study must state its window against that end date.
  A study "on 2024" silently means 6.78 hours.
- April-2024 rows are **not** a thin month to be averaged in: they are 0.94% coverage. Under the
  no-fake-zero default, this is an absent-row region with a stated boundary, never a light month.

## 3f. Forward-test ledgers: fixed-lookback ingest and the report that hides gaps (found 2026-11-27)

The PM wing forward ledger (`data/edge/forward_wing.jsonl`; crons `1bdfae8803f0` ingest /2h +
`2ac83f6282db` report daily) carried a **7-day blind hole — 2,045 of 4,854 slots (42%) missing,
11-14→11-21** — while both crons reported `ok` and the daily table kept being quoted. Two
general defects, one repair:

1. **Fixed-lookback ingest can never heal.** An ingester whose start = `now − lookback` skips
   any hole older than the lookback, permanently: an outage longer than the window becomes a
   blind spot the job still calls success. Fix: **resume from the ledger tail**
   (`start = max(fresh_start, last_ts)`) — gaps of any age heal on the next tick.
2. **The report aggregates rows but never counts absent slots.** "windows: N, span a→b" reads
   as full coverage. Every ledger report must print coverage: expected = (last−first)/interval+1
   vs distinct keys present. Audit rule: recompute expected slots from the span and diff before
   quoting ANY table built from an append-only ledger — the two-line check found in one minute
   what 17 days of daily reports never showed.

Repair pattern that worked (2,045/2,045 recovered, 106 min, 0 fails):
- **Probe the source for an old window before declaring data lost** — the trades API still
  served 11-16 windows on 11-27. "Old" rarely means "gone".
- Backfill = append-only + resumable: `simulate==None` → market genuinely absent → record in a
  `.absent` skip file (never retried, no fake zeros); API exception → leave unrecorded so a
  re-run retries it; polite pacing (~0.35 s) with progress lines every 50 windows.
- Re-verify with independent recomputation (coverage + per-period ROI), not the same report.

Backfilled numbers moved little (90c ROI 10.1%→9.8%) — but "the conclusion survives" is only
knowable AFTER the repair. Quote coverage alongside every ledger-derived table.

Tested scripts: `wing_health.py` (coverage + per-period ROI), `wing_backfill_gap.py`
(resumable backfill) — both in `~/.hermes/scripts/`; recipe + code:
`references/forward-ledger-coverage.md`.

## 4. Failure modes seen in the wild

- **Weekly WS death with a ~21 h hole.** `btc-stream` stopped writing ~02:30 BKK and returned
  only at the 00:00 BKK restart — holes ending at 17:00 UTC, days at 84–236 bars instead of 288.
- **Supervised service whose binary was deleted.** Plists stayed loaded on
  `…/target/release/<bin>` after the Rust tree was removed → **EX_CONFIG 78**, no PID, launchd
  penalty box, for a month. Detection: `launchctl list` showing `-` and `78`.
- **A "kill and hope" restart.** The old `daily-stream-restart.sh` grepped for a PID, printed
  "no PID found", and `exit 0`. It now uses `launchctl kickstart -k gui/$(id -u)/<label>`,
  validates the configured program path exists and is executable, verifies the PID returns, and
  exits non-zero otherwise. **Run a repaired supervisor script once and confirm a new PID** —
  "the script is fixed" is not a verified claim.
- **Starved producer still reporting success.** A builder whose only input was a collector dead
  for a month kept logging `ok` every 5 minutes. When you retire a collector, retire or repoint
  everything downstream of it in the same pass.
- **Saturation-window REST "failures" are retry-sizing defects (2026-10-29).** During a 53 GB
  Kaggle upload, the fwd-touch tick's 4-try REST ladder (~20 s) exhausted on TLS handshake
  timeouts while the upload's established streams kept flowing: a saturated uplink starves NEW
  connections' handshakes first, and the next tick's insert-or-ignore backfill recovers any
  skipped bars (verified: 89 touches/entries/exits contiguous across 172 lifetime failures).
  Fix = retries sized to the caller's timing budget (6 tries ≈ 140 s inside the 240 s lock).
  Before treating transient network errors as an incident, check for a known bandwidth-heavy
  job; audit relevance of the alerting pipeline itself when a crash repeats (this forward test
  survived its audit — it is the live fill-quality evidence for the Nov 3 re-adjudication).
- **Saturation is fixed at the source, not only at the retry ladder (2026-11-01).** Re-diagnosed
  during a multi-GB bookTicker upload: TCP to CloudFront edges connected in 0.05 s while the TLS
  handshake stalled past 10 s on 2 of 3 IPs, all four `fapi*` hosts returned `tls=0.000s`, and
  the identical request returned HTTP 200 in 0.30 s once the upload stopped. Uploads now run
  under a token-bucket pacer (`~/.hermes/throttle/sitecustomize.py`, activated by `THROTTLE_BPS`,
  ~1 MB/s against a ~2.3 MB/s ceiling) in the three monthly archivers. Keep the retry ladder —
  it is the second line of defence for links we do not control.

## 5. Retirement hygiene (reversible by default)

```bash
Q=~/.hermes/quarantine/decommission-$(date +%Y%m%d); mkdir -p "$Q"
launchctl bootout gui/$(id -u)/<label>          # unload first
mv ~/Library/LaunchAgents/<label>.plist "$Q"    # then move, don't delete
mv <retired-script> "$Q"
```

- Quarantine, don't delete: the change stays reviewable and reversible.
- Verify afterwards that unrelated services are untouched (`launchctl list | grep …`).
- **Guard-path rule:** a rebuilt data collector must NOT live under
  `~/.hermes/5m-catchup/target/release/` — the HL mainnet single-controller guard deletes known
  legacy paths there. Put new collectors somewhere neutral (e.g. `~/.hermes/collectors/`).

## 6. Backfill sources — pick by provenance, not convenience

- **Binance (klines, aggTrades, futures):** `data.binance.vision` is authoritative, complete and
  free — `data/futures/um/daily/aggTrades/BTCUSDT/` back to **2019-12-31** (~1.5 MB/day zipped),
  `data/futures/um/monthly/klines/BTCUSDT/1m/` from **2020-01**. Kaggle mirrors of the same data
  are strictly worse: weaker provenance, unknown gaps, sometimes unknown licence.
- **Hyperliquid L2/trades:** HL publishes no history, so third-party is the *only* route. Best
  Kaggle sets seen 2026-09-21: `marvingozo/hyperliquid-btc-high-frequency-microstructure`
  (60 GB, sub-second book/orders/fills/funding, updated 2026-05) and
  `marvingozo/hyperliquid-l1-order-flow-microstructure-10-perps` (83 GB) — **both CC BY-NC 4.0
  (non-commercial)**. `jabniedwiadek/hyperliquid-btc-l2-order-book-2024-2025` shows usability 0.06;
  `datastore90/hyperliquid-historical-data` is a 58 KB vendor teaser, not data. Check free disk
  before promising a download (99 GB free fits the 60 GB set, not both).
- **Ask which data the decision actually needs** before bulk-downloading: a 12 h-horizon
  strategy does not need L2 book snapshots.

## References

- `references/klines-store-and-gap-healing.md` — the 2026-09-21 audit in full: writer/reader map,
  healed holes, quarantine inventory, retired components.
- `references/ml-dataset-and-label-integrity.md` — closure-verified labels for ML corpora: the
  family dispatch table, independent-instrument verification, residual attribution, blast radius,
  and the ML-specific gates (join key, effective n, within-unit contrast).
