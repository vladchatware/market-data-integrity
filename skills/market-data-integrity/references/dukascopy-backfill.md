# Dukascopy backfill — non-Binance index/commodity 1m candles (validated 2026-10-27)

Purpose: multi-year 1-minute BID candles for instruments HL/Binance don't carry
(SPX, WTI) — the replication/backfill spine for cross-instrument doctrine work.
Provenance: Dukascopy bank feed, exchange-grade but **BID-side candles only** —
no trades, no L2, no last-trade prints. Fine for bar-level touch/reach replication;
not a microstructure source.

## Instruments + URL shape

| Symbol | Instance | Anchor (2024-01-15) |
|---|---|---|
| SPX | `USA500IDXUSD` | 4,777.71 |
| WTI | `LIGHTCMDUSD` | 72.08 |
| USDJPY | `USDJPY` | 145.149 (probe 2026-12-04) |
| NKY225 yen | `JPNIDXJPY` | 35,637.47 (probe 2026-12-04) |

Probe table for the Japan 225 name (2024-01-15 day file, 2026-12-04):
`JPNIDXJPY` 200 + valid lzma (~35,637 = NKY in yen points) — correct;
`JPN225JPY`, `JPNDIJPY`, `JAPAN225JPY`, `JAPANIDXJPY`, `NKYIDXJPY` all 404;
`JPNIDXUSD` = USD-denominated twin (~244.8, wrong unit for yen doctrine).

Day file:
`https://datafeed.dukascopy.com/datafeed/{INST}/{YYYY}/{MM 0-indexed}/{DD}/BID_candles_min_1.bi5`

- LZMA `FORMAT_ALONE` → 34,560 bytes = 1,440 × 24-byte records
- Record `>I iiii f` = u32 seconds-offset + 4× i32 prices in **0.001 points**
  (÷1000 universal, index and commodity alike) + f32 volume
- Month-level bi5 = 404; day files are the only granularity
- Anchors above validate the scale decode; always re-derive and check them after
  touching the parser
- urllib times out — **curl subprocess + browser UA required**
  (`Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36`)

## The 45s stall is the ban ladder, NOT the User-Agent (corrected 2026-11-01)

**Do not remove the browser UA.** It is required. On 2026-11-01 the SPX store sat at
2026-01-09 while the job "ran" for hours: every day tripped the 3×45s curl timeout, `netfail`
fired, the 120s backoff ran, nothing committed. Removing `-A` made the next probe succeed
(14,043 B in 6.2s), so the UA looked like the cause.

It was not. Stage 2 of the ladder below is *exactly* `curl rc=28` with 0 bytes at ~45s, and
the block **decays on its own**. The only evidence was one before/after pair separated by
minutes of waiting, i.e. confounded with decay. Subsequent requests returned HTTP **429**
(113-byte JSON body) at a rate of roughly one success then two throttles, which is the
ladder's own signature, not a header negotiation failure.

Rules that actually follow:
- Diagnose a stall against the ladder (§ below) first: 503 HTML → rc=28 at ~45s → TLS-RST.
  If it matches a rung, wait. Probing harder extends the block.
- One changing variable per test, and **wait out the decay before the second measurement** —
  otherwise the "after" reading measures the decay, not the change.
- 429 is the polite throttle: treat it as `netfail` and let the wrapper's 120→240→900s
  backoff (plus its 15-minute pause between cycles) do the work.
- Year-level candle endpoints do **not** exist: `{YYYY}/BID_candles_day_1.bi5` and
  `{YYYY}/BID_candles_hour_1.bi5` both return **404**. Day files (`BID_candles_min_1.bi5`)
  are the only granularity, so there is no shortcut around the per-day drain.
- Commit each day, not every 200 (§ doctrine: unit = one day, committed incrementally).

## Ban escalation ladder (observed, in order)

1. 503 HTML page (107B)
2. curl `rc=28` stall (0 bytes, ~45s)
3. **TLS-RST at handshake** — TCP connects, handshake dies; connection-level block

Diagnosis discipline: control host (google.com 200 OK same minute) rules out local
egress. **The block decays on its own** — verified live 2026-10-27: TLS-RST in the
morning, steady ingest by afternoon. No VPN/proxy needed; patience is the fix.

## Inception extension (2026-11-03, probed + running)

Both instruments serve **from 2012** — the 2020 start was the script's `START`
constant, not a data limit. Ranged-GET probes (spaced, status-code based,
`{YYYY}/05/15`): SPX 200 at 2012/2013/2014/2015, 404 at 2011; OIL 200 at
2012/2013/2014/2015, 404 (0 bytes rc≠0) at 2011. Adds the 2014 oil crash +
2015-16 collapse — the risk-off regime diversity the 2020+ fit starves for
(paper validated on 8.3k–13k days; 2012 inception gives ~3,600 traded days
per leg vs 2,127).

- Backfill trigger: `DUKA_START=YYYY-MM-DD` env (added 2026-11-03) drains
  from that date and **stops at the store's existing first day** (no overlap
  re-drain). Unset = the original resume-from-max forward behaviour.
- 404 vs ban: day files now fetched with `-w %{http_code}`; a **404 is a
  stable absence** (pre-inception) → day marked dead, not a netfail.
  Throttles (429/503/rc=28) remain netfail → backoff.
- Ban-stall exit is now **rc=2** (was break→rc=0, which let the wrapper
  declare a ban-stalled symbol COMPLETE); wrapper sleeps 15m and reruns.
- Wrapper deadline: `DUKA_DEADLINE_HOURS` env (default 36). 8-year drain
  launched with 60h: `backfill_2012.sh` (SPX then OIL, sequential single
  stream, polite 3s spacing).
- Verification trap still applies to the extended range: closed days are
  padded 1,440-row zero-volume blocks — filter `volume_base > 0` before
  any regime fit; `count(*)/1440` is calendar days, not trading days.

## Ingest procedure (polite-fetch doctrine)

- Scripts: `~/.hermes/data/futures/dukascopy-klines.py` (curl+UA fetch, 3 retries
  `sleep(2+attempt×3)`, `netfail` sentinel, **resume from `max(open_time)`**,
  `sleep(3)` between days, provenance DDL) and `duka-resilient.sh` (rerun-until-DONE
  wrapper: netfail backoff 120→240→900s, 15m pause between cycles, 36h deadline).
- Env: `SYMBOL=SPX DUKA_INST=USA500IDXUSD` / `SYMBOL=OIL DUKA_INST=LIGHTCMDUSD`;
  stores `klines_SPX.db` / `klines_OIL.db` (same schema as klines_futures incl.
  `provenance`).
- Unit = one day, committed incrementally — interruption anywhere resumes from the
  newest committed day. Never materialize multi-day batches in RAM (8GB box).
- Pre-flight: check the target DB has the `provenance` table BEFORE launch — the
  script crashes *after* a successful ingest if the DDL is missing.
- Wrapper deadline expiring mid-run is safe: relaunch resumes; nothing is lost.

## Verification traps (this store)

- **The calendar is padded to 1,440 minutes per calendar day.** Closed days are present as
  1,440 rows with `volume_base = 0` and flat OHLC (open = close = the stale price). Measured
  after the 2026-11-01 catch-up: SPX `1d` has **2,497 rows, of which 2,127 have volume > 0**
  (370 zero-volume Saturdays/Sundays/holidays); OIL 2,497 / 2,125 (372 zero). A daily consumer
  that does not filter `volume_base > 0` feeds the regime fit **370 fake zero-return days** —
  exactly the kind of flat run an HMM/JM happily reads as a regime. Filter on volume, not on
  the row's existence, and report the filtered count (`count(*)/1440` counts CALENDAR days,
  not trading days).
- `open_time` is stored as **TEXT ms**, not INTEGER. `datetime(open_time,'unixepoch')`
  silently returns empty and `substr(open_time,1,4)` yields `1577` (ms not s) —
  both look like "no data". Verify with `min(open_time)/max(open_time)` raw and
  divide by 1000 yourself; `count(*)/1440` gives committed days.
- A "0 rows" verdict on these DBs without re-checking the type is the same trap as
  the §2 strftime TEXT comparison — suspect typing before concluding gaps.

## State after the 2026-11-01 catch-up

Both stores are complete to 2026-10-31 and validated:

| | 1m bars | span | 1d rows (traded) | anchor 2024-01-15 close |
|---|---|---|---|---|
| SPX (`USA500IDXUSD`) | 3,594,240 | 2019-12-31 17:00 → 2026-10-31 16:59 | 2,497 (2,127) | 4,763.72 vs doc 4,777.71, inside the day's 4,760.21–4,788.73 |
| OIL (`LIGHTCMDUSD`) | 3,594,240 | same | 2,497 (2,125) | 72.52 vs doc 72.08, inside 71.22–72.95 |

The drain from 2026-01-09 → 2026-10-31 took ~2.5 h at the documented pacing (3 s between
days, wrapper backoff on netfail), i.e. the strategy works once you stop interrupting it. A
ban at the very tail (today's partial day) is harmless: the resume point is `max(open_time)`.

## JPY + NKY stores (2026-12-04)

`klines_JPY.db` (USDJPY) complete: 7.85M 1m bars 2012-01-01 → 2026-12-01, 1d 5,449 rows.
`klines_NKY.db` (JPNIDXJPY) 2012→now drain launched 2026-12-04 (~4 days ETA at polite
pacing; per-leg 60h wrapper deadlines). Wrapper: `backfill_jpy_nky.sh` v3, logs internally
(relaunch = bare `bash <script>`; a `>> "$HOME/...` redirect trips the dotfile guard).

Lessons, each paid for with a real failure:

- **One shared wrapper deadline starves later legs.** v1 gave JPY+NKY a single 60h
  deadline; JPY's leg alone ran ~98h, so `run_sym NKY` entered already past it and
  "completed" without fetching one file (`klines_NKY.db` never created). The watchdog
  misread this as a bad instrument name — the name was right all along. Wrapper law:
  per-leg deadline, started when the leg begins.
- **DUKA_STOP pin is mandatory on multi-leg wrappers.** v1 dropped v2's pin; without it
  a rerun after partial progress snaps stop_at to the store's current min, the window
  retreats, and the pass false-completes with years missing.
- **HTTP 200 does not imply a full day.** datafeed intermittently serves truncated
  lzma (decompress raises) AND short-but-valid bodies (clean decompress, <1,440
  records) — observed on JPNIDXJPY 2012-01-07 within minutes. The parser now requires
  exactly 1,440×24 B decompressed; anything else is skipped as a dead day, never
  partially committed.
- **Flat-carry minutes are filtered at record level since 2026-12-04** (o=h=l=c and
  vol=0 dropped before aggregation — JPY Saturday carry closed 00:00–07:00 UTC at the
  Friday close; the old `h>0` filter let all of it through). Stores built earlier keep
  padded closed-day rows: JPY 1d still holds 778 zero-volume Saturday bars — daily
  consumers MUST filter `volume_base > 0` (SPX/OIL trap above applies verbatim).