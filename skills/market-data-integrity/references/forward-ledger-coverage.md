# Forward-ledger coverage: the 2026-11-27 wing-ledger repair

Session-specific detail behind SKILL.md §3f. Context: PM wing forward test on Polymarket 5m BTC
up/down binaries — cron `1bdfae8803f0` (`pm-forward-ingest.sh`, every 2h, `--ingest 180`) and
`2ac83f6282db` (`pm-forward-report.sh`, 09:00 BKK). Ledger: `~/.hermes/data/edge/forward_wing.jsonl`
(one JSON row per 5m window, keyed `ts`). Simulator: `~/.hermes/scripts/pm_forward_wing.py`.

## What happened

- Ledger span said 11-10 → 11-27 but contained only 2,809 rows; expected 4,854 slots.
  **2,045 missing (42%), one contiguous run 11-14 06:55 → 11-21 09:15 UTC** — an ingest outage
  longer than the 180-min lookback, never healed because `ingest()` recomputed
  `start = now − 180min` every tick.
- Both crons reported `ok` throughout; the daily report printed `windows: N, span a → b`,
  which reads as full coverage but isn't.

## Fixes applied (all verified in-session)

1. `pm_forward_wing.py` ingest patched to resume from ledger tail:

```python
last_ts = None                       # track while loading `seen` from the ledger
...
end = ((now - 360) // 300) * 300
fresh_start = ((end - minutes * 60) // 300) * 300
start = fresh_start if last_ts is None else max(fresh_start, last_ts)
```

2. Report prints coverage (in `report()`):

```python
lo_t = min(r["ts"] for r in rows); hi_t = max(r["ts"] for r in rows)
have = {r["ts"] for r in rows}
exp = len(range(lo_t, hi_t + 1, 300))
print("windows: %d   span: %s -> %s   coverage: %d/%d slots, gaps %d" % (
    len(rows), ..., len(have), exp, exp - len(have)))
```

3. One-off backfill `~/.hermes/scripts/wing_backfill_gap.py` — pattern to copy for any
   slot-keyed append-only ledger:

```python
# missing = expected slots minus seen minus known-absent
for ts in missing:
    try:
        rec = simulate_window(ts)
    except Exception:
        failed += 1; time.sleep(2.0); continue   # left unrecorded -> retried next run
    if rec is None:
        with open(LEDGER + ".absent", "a") as f:
            f.write("%d absent\n" % ts)          # genuinely no market: never retried, no fake zero
    else:
        with open(LEDGER, "a") as f:
            f.write(json.dumps(rec) + "\n")
    time.sleep(0.35)                             # polite pacing; progress line every 50
```

Result: 2,045/2,045 added, 0 absent, 0 failed, 106 min. Re-verify with an independent
recomputation (`wing_health.py`: coverage + per-period high-wing ROI), not the same report.

## Results context (for comparison if re-run later)

High wing (90-99c) per-period ROI, full 4,854-window ledger: 4.57% / 4.40% / 4.63% (weeks 2/3/4
of Nov) — stable. Per-cell: 90c +9.8%, 92c +7.7%, 94c +5.9%, 95c +5.0%, 97c +2.7%, 99c +0.8%;
low wing 5-20c −83..−95%. All-in +1.02%, bootstrap CI [$1,471, $1,961]. Fill model = print at
level, queue NOT modelled → upper bounds. CLIP=10 shares/level/outcome, T−30s cutoff.

## Open caveat — trades page cap

`trades_for(maxpages=5, limit=100)` caps at 500 trades/market; a probe window returned exactly
500 (`has_more` unknown). If page order is newest-first, early-window fills are lost on
high-volume markets and per-window cost/payout is understated exactly where the wing trades
most. Before trusting per-window fill detail (not the aggregate trend), raise `maxpages` /
check `has_more` binding rate, and quantify: what fraction of windows sit at the 500 cap.

## Polymarket API notes (verified 2026-11-27)

The `polymarket` skill is user-owned (writes refused), so these live here until it is adopted:

- Per-market fill pull: `GET data-api.polymarket.com/v2/trades?condition_id=<id>&limit=100`,
  cursor-paged via `pagination.next_cursor` / `has_more` (see `trades_for()` in
  `pm_forward_wing.py`). Subject to the 500-trade page cap above.
- 5m BTC up/down resolution: `GET gamma-api.polymarket.com/events?slug=btc-updown-5m-<unix_ts>`
  (window open time). `closed` + double-encoded `outcomePrices` → winner token via
  `max(final)`; `clobTokenIds` (also double-encoded) → token id to attribute trades per outcome.
- History depth: full trade pull of an 11-16 market succeeded on 11-27 — trade history is
  served ≥11 days back. Probe the source before declaring old windows lost.

