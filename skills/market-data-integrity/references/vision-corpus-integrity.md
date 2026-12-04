# Binance Vision daily corpus — integrity audit + tensor-builder lessons (2026-10-26)

Session detail behind SKILL.md §4/§6. All numbers verified against
CHECKSUM-verified files (futures/um, BTCUSDT, 2024-01-01..03). Checker:
`~/.hermes/data/futures/vision_tensor_builder.py`; full narrative in
`~/.hermes/data/futures/RESULTS.md` ("Phase 3 tensor builder" entry).

## Corpus facts (verified 2026-10-26)

- **bookDepth**: 30s cadence, ~2,880 snaps/day, integer percentage bands
  ±1..5 ONLY (ten values), notional depth per band. ~478KB/day zip. Depth at
  an arbitrary level = linear interpolation between the two integer bands
  bracketing |dist|, clamped at 5% — there are no 0.5 bands, so a fractional-
  band lookup returns None for most levels.
- **bookTicker**: event-level, 12–19M rows/day (170–600MB zips). Header:
  `update_id,best_bid_price,best_bid_qty,best_ask_price,best_ask_qty,
  transaction_time,event_time`. **transaction_time is NOT globally sorted**:
  2024-01-02 carried 180,806 backward jumps, worst −85,936s (−23.9h) — rows
  re-emitted with stale timestamps. 2024-01-01/-03 were clean → per-day
  defect, not systemic. An unsorted array silently corrupts every
  searchsorted/merge built on it (see failure mode below). Fix: stable-sort
  by the time column at parse time.
- **aggTrades**: ~1M prints/day; clean ordering on all days probed. Header:
  `agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,
  is_buyer_maker`.
- **A missing daily file is an HTTP 200 HTML error page, not a 404.** Fetch
  with `curl -f` or the HTML lands on disk as a fake "zip" that then fails
  checksum forever (a retry loop, since the bad zip is cached). Legitimate
  404s exist: month edges and future days.
- bookTicker files ending mid-day exist: 2024-01-02's file stops at
  23:38:29 UTC (18.5M rows) — the day is "complete" only by row count.

## Failure mode: a monthly dump fetched mid-month is PARTIAL, and its CHECKSUM validates it (2026-11-01)

`monthly/aggTrades/BTCUSDT/BTCUSDT-aggTrades-2026-10.zip` downloaded during the month was
252,690,308 B and ended at **2026-10-21T01:20Z**; the finished file upstream is 388,760,500 B and
runs to month end. Worst part: the published `.CHECKSUM` matches whatever version is currently
served, so sha256-verifying a stale download against a freshly fetched CHECKSUM can pass while the
file is a partial month — and the local sidecar checksum "matches" itself forever.

**Checksums verify the transfer, never the coverage.** What caught it was the downstream coverage
gate (`kz_tape.py` reported cov 0.64 = 20.05/31 days, matching the truncated window exactly), not
any hash. So: re-fetch any monthly file whose build-time coverage falls short, and treat
"sha256 ok" as necessary but not sufficient.

## Failure mode: the phantom gap (reader artifact, not data loss)

v1 builder's coverage gate tripped on a touch at 00:10 UTC with
`tick_age=10.4m` at one cell. Probe showed a "1,418-minute gap" spanning all
of Jan 2 in the MERGED 3-day tick array — yet Jan 2's own file had 18.5M
rows covering the full day. Root cause: 180k out-of-order timestamps made
`searchsorted` land far from the true position, manufacturing a hole.
Diagnostic that cracked it (all from cached npz, no re-downloads):

1. Per-day row counts + first/last timestamps per file (all days complete).
2. `backward_jumps = (diff(tt) < 0).sum()` per day → 180,806 on Jan 2 only.
3. Stable-sort at parse → gap vanished, day derived clean.

Lesson: **a detected gap must be reproduced at the SOURCE-file level before
it is believed.** A merge/searchsorted over concatenated files is a reader,
and an unsorted or duplicated-timestamp reader fabricates gaps as easily as
it hides them.

## Builder pattern (v2, working)

v1 structural failure (hours of compute, 0 days committed): derived day D
against D's files only → midnight-adjacent ±5min grid cells had no feed →
gate kept EVERY day → download cache grew to 4.7GB with derived_days=0.
Lesson: **a window that crosses a file boundary needs the neighbouring
files loaded**; only then does the coverage gate flag real holes instead of
structural impossibilities. A gate that fails 100% of units is a design
bug, not strictness.

v2 design (all units idempotent via a derived_days marker table):
1. Derive unit = day D against merged **D−1 + D + D+1** feeds. D+1 may 404
   at month edges → forward cells carry last known state (registered).
2. Parse-once npz cache (`/tmp/vision_cache/<SYMBOL>/npz/`): bookTicker is
   15–20M rows/day (~200s parse per stream) — parse each day exactly once
   per machine and reuse across the three neighbouring units. Steady-state
   cache ≈ 3 days ≈ 1.7GB.
3. Staleness gate: a grid cell resolves only if its bookDepth snap AND its
   bookTicker tick are ≤10min old. Real holes fail the day; raw kept for
   retry.
4. Verify-then-prune: D−1's raw CSVs deleted only after D commits.
5. Geometry honesty: an aligned t0 with ±5min/30s window yields exactly 21
   cells; an UNALIGNED t0 yields 20. Gate on "all expected cells resolved"
   (`len(ks)` per touch) — never a hardcoded 21.

## Touch identity / PK lesson

kz_touch_v4: 4,002 t0 values shared by >1 touch; shared-t0 pairs can carry
DIFFERENT levels (distinct real touches). A (t0, grid_ms) PK silently
last-write-wins over them. Correct corpus-wide unique key:
**(t0, side, level_kind, level)** — exact-duplicate quadruples: 0. Tensor
PK is therefore (t0, side, level_kind, level, grid_ms). Verify with:
`SELECT count(*) FROM (SELECT t0,side,level_kind,level FROM kz_touch
GROUP BY 1,2,3,4 HAVING count(*)>1)` → 0.

## Smoke reference (2024-01-02)

17 touches → 357 rows = exactly 17×21 cells; ~200s/stream parse cold,
~60s warm, ~60s derive+commit. Diagnose gate trips from cached npz first
(seconds) before blaming the network.
