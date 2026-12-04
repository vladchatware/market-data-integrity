# External API outage → recovery verification (worked example 2026-11-28)

Trigger seen this session: the operator states "Binance api is fixed" with no evidence. Rule: a user's
recovery claim is a hypothesis — verify against live endpoints AND the fleet's own sensors before
anything downstream consumes the API again.

## Three-step verification sequence

### 1. Layered public-endpoint probe (direct, data-plane proof)

One command, all planes the fleet uses — ping alone proves reachability, the ticker proves the
data plane serves:

```bash
curl -s -m 15 "https://api.binance.com/api/v3/ping"                        # spot control plane → {}
curl -s -m 15 "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT" # data plane → real price
curl -s -m 15 "https://fapi.binance.com/fapi/v1/ping"                      # futures plane → {}
```

2026-11-28 result: `{}` / BTCUSDT 60179.43 / `{}` → recovery confirmed directly.

### 2. Corroborate with the fleet's independent sensors

`cronjob list` → check `last_run_at` + `last_status` of API-touching jobs: binance-api-watchdog
(*/5m), payer-binance-5m (*/5m), klines gap-healer (05:30 daily), tf demo echo, carry-shadow-daily.
All green the same morning = independent confirmation from code paths other than the probe.

### 3. Post-outage dataset hygiene (this skill's home turf)

"Endpoints answer" ≠ "dataset is whole". After any outage longer than a few bars:

- Let/check `heal-klines-cron.sh` run — its 30-day lookback covers any recent outage window
  (holes at/behind the lookback edge are missed; escalate `HEAL_LOOKBACK_DAYS` only if the outage
  predates the window, per §3 of SKILL.md).
- HL L2 gaps inside the outage window are **unrecoverable** (no historical L2 API) — count them,
  report, never treat as healable.
- Check `md-status-sample.sh` output / binance-md recorder status for crash-mid-outage markers
  (a recorder that died during the outage needs its own restart check, §4 "supervised service").

## Session evidence

Probe green + 4 fleet sensors ok (watchdog 09:20, payer 09:20, gap-healer 05:30, tf demo echo
07:10, sampler 09:15) → declared fixed. No gap query re-run — justified because the healer's
daily run (post-recovery) exited ok, but if a recorder crash is suspected, run the §2 gap query
before trusting the window.

## Related pitfall learned same session

A stale terminal cwd (`cd: /private/tmp/...: No such file or directory`, exit 126) poisons every
command with noise BEFORE the real command runs — results look failed when they aren't. Set
`workdir` explicitly on the first terminal call of any session.
