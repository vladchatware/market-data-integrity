# md_status_history.db — recorder status history store

Created 2026-11-07. Gives tape-health history that the in-place-overwritten `status.json`
snapshots destroy. Driven by `~/.hermes/scripts/md-status-sample.py`, cron job
`5ebc880ad77f` ("md-status-history sampler + stale guard"), every 15m, wrapper
`~/.hermes/scripts/md-status-sample.sh` (silent when healthy).

## Sources

| Venue | status.json root | Stream keys in `counts_json` |
|---|---|---|
| binance | `~/.hermes/data/binance-md/<YYYY-MM-DD>/` | trade, aggTrade (always 0 — known-dead), bookTicker, depth, markPrice (always 0 — known-dead), other |
| hyperliquid | `~/.hermes/data/hyperliquid-md/<YYYY-MM-DD>/` | l2Book, trades, allMids, other |

Venue keys differ → the DB is venue-uniform: counts/stream_health/open_writers stored as
JSON blobs; query with `json_extract`.

## Schema

Table `status_samples`, PK `(ts_utc, source)`:

- ts_utc — sample time ISO Z; for backfill rows, the file mtime of the captured snapshot
- source — binance | hyperliquid
- tape_date, pid, started_utc, last_msg_utc, reconnects
- counts_json, stream_health, writers_json (open_writers: per-tape lines/raw_bytes)
- backfill — 1 = rescued historical snapshot (last EOD state of a prior day), 0 = live 15m sample

## Mechanics

- Live sample: status.json mtime < 30 min old → row keyed by mtime (INSERT OR REPLACE =
  idempotent re-runs, no dupes).
- Backfill: a never-sampled snapshot (identified by source+tape_date+started_utc) older than
  30 min → recorded at file mtime, backfill=1. Captures the final state each daily recorder
  session wrote before dying.
- Alert mode (`--alert-only`, what cron runs): silent unless a venue's newest sample is
  >30 min old → one line `MDSAMPLE: <venue>: last good row <ts> (Nm ago, stale > 30m)`.
  Recovery alert vs last good row per the standard watch pattern. Also alerts if a venue
  has NO sample ever (recorder down since before sampling began).
- Corrupt/unreadable status.json: prints `unreadable`, keeps sampling the other venue, no crash.

## Verified 2026-11-07

- Idempotency: double run → row count unchanged.
- Stale-alert branch tested via temp-root monkeypatch (live recorders untouched).
- Corrupt-injection tested (broken JSON → graceful line, recovery after restore).
- System python3 and loop venv both run it (cron-safe, stdlib only).

## Query cookbook

```sql
-- msg rate per stream between consecutive live samples (binance bookTicker example)
select ts_utc, json_extract(counts_json,'$.bookTicker') -
       lag(json_extract(counts_json,'$.bookTicker')) over (order by ts_utc) as msgs_15m
from status_samples where source='binance' and backfill=0 order by ts_utc;

-- reconnects per venue per day
select source, tape_date, sum(reconnects) from status_samples where backfill=0
group by source, tape_date;

-- tape ingestion (bytes) between samples
select ts_utc, json_extract(writers_json,'$.bookTicker|"2026-11-07".raw_bytes') b
from status_samples where source='binance' and backfill=0 order by ts_utc;
```

## Known limit

Intra-day granularity starts 2026-11-07 (15m resolution). Oct 26 → Nov 6 holds only one EOD
snapshot per venue per day (backfill=1). Pre-backfill intra-day state is unrecoverable.
