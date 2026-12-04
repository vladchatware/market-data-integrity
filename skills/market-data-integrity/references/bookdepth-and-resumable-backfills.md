# bookDepth: verified dataset facts + the resumable-backfill bug class

Built 2026-11-24. Read this before writing any code that (a) touches `bookdepth_btcusdt.db`, or
(b) resumes a long multi-day ingest. Both halves cost real time to learn.

## The dataset (verified, not assumed)

`~/.hermes/data/futures/bookdepth_btcusdt.db` — 2.44 GB

```
966 days   2024-04-02 00:00:09Z -> 2026-11-23 23:59:29Z
963 ok · 2 absent · 1 partial (2026-01-15, 4.9% of levels missing)
28,922,302 rows
table bookdepth(ts TEXT, pct REAL, depth REAL, notional REAL, PK(ts,pct))
table coverage(day, status, rows, first_ts, last_ts, checked_at, stamps, levels, missing_pct)
```

Source: `https://data.binance.vision/data/futures/um/daily/bookDepth/BTCUSDT/BTCUSDT-bookDepth-YYYY-MM-DD.zip`
(small, ~0.5 MB/day compressed, ~2 MB raw). This is the *only* free depth source after bookTicker
ends at 2024-04-01T06:46:50Z.

**Schema eras — depth ladder changed, cadence did not:**

```
2024-05 -> 2025-12 : 30s cadence, 10 levels   ±1 ±2 ±3 ±4 ±5 %
2026-01 -> 2026-11 : 30s cadence, 12 levels   ±1..±5  plus ±0.2 %
```

Binance added a **±0.2% near-touch band** in 2026. Treat it as a regime break: a depth feature built
on ±0.2% has no 2024–2025 analogue, and a feature built on ±1% is available throughout. Cadence is
2,880 stamps/day in both eras — an earlier note claiming "60s × 24 levels" was an arithmetic error
(dividing row counts by an assumed level count); do not repeat it.

## The coverage gate must be per-day, not per-constant

A fixed `LEVELS_PER_STAMP` constant marks every old day `partial` (10 levels vs 24) and hides real
gaps. Correct gate, measured from the day's own content:

```
levels  = count(DISTINCT pct) within the day
expected = stamps * max(1, levels)
missing_pct = 1 - rows/expected      ->  ok if < 1%, else partial
```

Store `stamps`, `levels`, `missing_pct` in the coverage table so cadence is auditable later. A 404
day is recorded `absent` — never zero-filled (see the no-fake-zero default in `behavioral-contract`).

## The three bug classes that killed this run

1. **One sqlite connection shared across a `ThreadPoolExecutor`.**
   `sqlite3.ProgrammingError: SQLite objects created in a thread can only be used in that same
   thread.` Fix: workers do network + parse ONLY and return rows; every INSERT and every coverage
   row happens on the main thread. (Alternative: `threading.local()` per-thread connections, but the
   main-thread-writer shape also removes lock contention.)

2. **A mid-run `ALTER TABLE` breaking a positional INSERT.**
   `table coverage has 8 columns but 6 values were supplied` — a concurrent schema widening (to add
   `stamps`) invalidated `INSERT ... VALUES (?,?,?,?,?,?)`. Fix: always name the columns
   (`INSERT OR REPLACE INTO coverage (day,status,rows,...) VALUES (...)`). Never widen a table that a
   running process is writing, and never use positional inserts in a resumable job.

3. **Mixed return arity.** `fetch_parse` returned 8-tuples on success and 5-tuples on the 404 /
   corrupt / timeout paths, so the loop died the first time a day was absent:
   `ValueError: not enough values to unpack (expected 8, got 5)`. Fix: one return shape, with `None`
   placeholders. A resumable job must survive its own error paths.

Cost of the bugs: two crashes at day 287 and day 676, ~4 extra minutes. Cost of *not* catching them:
silent gaps or, worse, partial days silently labelled `ok`. Nothing bad landed — the coverage table
was correct after each fix.

## Framework

Free depth after bookTicker ends is 1-minute-ish snapshots at percentage levels, i.e. **"how much
size sits inside X%"**, not L2 queue state. It can support defended-vs-hollow level tests and
exposure-as-cash-flow work; it cannot support queue position, fill simulation, or adverse-selection
measurement at tick resolution.
