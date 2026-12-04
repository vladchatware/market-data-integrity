# klines store + gap healing — 2026-09-21 audit

Session detail behind the `market-data-integrity` procedure. Re-verify live before acting;
dates are as-observed.

## Store identity

| Path | State | Notes |
|---|---|---|
| `~/.hermes/5m-catchup/klines.db` | **Canonical, live** | 143,425,536 B; 1,059,130 rows; timeframes 5m 673,073 / 15m 283,858 / 1h 79,134 / 4h 19,799 / 1d 3,246 / 1w 20; 2017-08-17 → now; 3,323 distinct days |
| `~/.hermes/data/klines.db` | **Orphan**, 0 B, mtime Jun 22 | No live reader. Grep hits were only a session dump, ccwebui session, and the `ccxt` library's own files. Quarantined |
| `~/.hermes/data/btc-5m/` | `ledger.csv` (256 KB) + `state.json` | Trade records, not bars |
| `~/.hermes/data/5m-catchup.db` | `klines` 1,643 rows, `gap_calls` 0 | Small/legacy; not the store |

Writer identity, established with `lsof` (not by reading plists):

```
COMMAND   PID USER   FD   TYPE DEVICE  SIZE/OFF     NODE NAME
bun     48932 op      4u   REG    1,6 143425536 1031092582 ~/.hermes/5m-catchup/klines.db
```

`ps -o lstart` showed that bun process was launched by the 00:00 BKK restart.

Schema (UNIQUE(timeframe, open_time) — so backfill uses `INSERT OR IGNORE`):

```sql
CREATE TABLE klines (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timeframe TEXT NOT NULL,
  open_time INTEGER NOT NULL,
  close_time INTEGER NOT NULL,
  open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL,
  close REAL NOT NULL, volume REAL NOT NULL,
  inserted_at TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE(timeframe, open_time)
);
```

Readers (all already pointing at the canonical path): `5m-catchup/research/*` (final_gates,
execution_edge, horizon_edge, information_edge), `5m-catchup/nautilus/*` (cpvc_backtester,
novel_search, sweep_donchian, run_single_bt, tsmom_nautilus_backtest, run_limit_backtest),
`scripts/btc-agent-benchmark.py`, `btc-agent-bench-runner.py`, `btc-agent-bench-batch.py`,
`btc-offkz-benchmark.py`, `scripts/heal-tick-data.py`.

## The holes that were healed

Observed before repair — bars/day at 5m (288 = complete):

```
09-01 217 | 09-02 84 | 09-06 234 | 09-07 84 | 09-08 236 | 09-09 84
09-15 233 | 09-16 84 | 08-29 159
```

Repair ladder and result:

| Run | Lookback | Outcome |
|---|---|---|
| 1 | 14 d | 2 gaps healed (09-16, 09-09) — 514 candles; still 2 left |
| 2 | 30 d | 2 gaps healed (09-02, 09-07) — 533 candles; all days 287–288 |
| 3 | 60 d | 0 5m gaps; only informational HL L2 gaps (32–115 s) reported |

After the 30-day run the highest-TF rebuilds reported 15m 1,938 / 1h 485 / 4h 122 / 1d 21 candles
rebuilt. Final check: **no 5m gap > 10 min across 60 days**; 09-16 and 09-18 sit at 287/288
(a single bar each — immaterial).

The pattern of every hole: bars stop ~19:25–19:35 UTC and resume at 17:00 UTC — i.e. the stream
died ~02:30 BKK and only came back at the 00:00 BKK restart, ~21.5 h later. Roughly weekly.

## What was retired (quarantine: `~/.hermes/quarantine/decommission-20260921/`)

| Item | Why |
|---|---|
| `~/.hermes/data/klines.db` (0 B) | Orphan, no reader |
| `~/.hermes/scripts/build-klines.py` + cron `e52d5eefdcc1` (`hl-klines-builder`, every 5 m) | Source (today's HL trades file) ceased existing 2026-08-22 → printed "No trades file", exited 0, logged `ok` for a month. Also had the aggregation block indented *outside* the concatenated-JSON inner loop, so all but the last record per line were dropped |
| plist `ai.hermes.hl-data-collector` | Program `…/target/release/hl-data-collector` deleted at the Jul-15 decommission → EX_CONFIG 78, penalty box. HL capture last wrote 2026-08-22 |
| plist `com.hermes.5m-catchup` | Same class of failure; program `…/target/release/5m-catchup` |

Untouched and verified still running: `ai.hermes.btc-stream`, `ai.hermes.pm-stream`.

## Current supervision (after repair)

- `~/.hermes/scripts/daily-stream-restart.sh` — rewrote to iterate `ai.hermes.btc-stream` only,
  `launchctl kickstart -k gui/$(id -u)/<label>`, validate the plist program exists and is
  executable, verify the PID returns after 4 s, `exit $rc`. Verified by running it: new PID
  11244, `lsof` still shows it holding klines.db.
- `~/.hermes/scripts/heal-klines-cron.sh` → cron `f9c4d149f520` (`klines gap-healer`, 05:30 BKK
  daily, `no_agent`), `HEAL_LOOKBACK_DAYS=30`, logs to `~/.hermes/logs/heal-klines.log`, silent
  when healthy. `heal-tick-data.py` was patched: lookback is env-overridable and HL L2 gaps no
  longer drive the exit code.
- Note: before 2026-09-21 the healer was referenced by **nothing** in `cron/jobs.json`; the
  older documented "3am-upkeep" wiring did not exist in the live job table.
- HL L2/trade capture remains **off**. L2 history is unrecoverable; the 5.4 GB Jun 22 – Aug 22
  archive is a frozen sample (third-party sets are the only route to more — see SKILL.md §6).
- HL data dir gap inventory at audit time: 59 day-dirs, first 2026-06-22, last 2026-08-22,
  **33 missing days** (e.g. 06-24, 06-25, 06-30, and everything from 08-23 on).

## Reusable gotchas hit during the audit

- `strftime('%s', …)` is TEXT; comparing an INTEGER column against it matches nothing silently.
- `lsof` beats plist reading for "who writes this file".
- `<dir>/target/release/` is a **guarded** path (HL mainnet single-controller guard deletes known
  legacy binaries there) — never rebuild a collector into it.
- `unfiltered premiumIndex` returns ~739 symbols: filter by `symbol` before reading `markPrice`
  or you will read another symbol's price and misjudge the venue (see `execution-environments`,
  Binance Demo futures).
- Two different files named `klines.db` existed simultaneously; the empty one was the wrong one.
