# Live runner health — the zombie node, and a fail-closed restart

Written 2026-11-22 after finding the TSMOM-12H mainnet Nautilus runner alive for **6d22h while
doing nothing**: it had logged `check_connected() == False` twice, `Timed out (60.0s) waiting for
engines to connect`, then **`TradingNode: RUNNING`** — and never wrote another line.

This is the same failure class as §4's "starved producer still reporting success" and "supervised
service whose binary was deleted": **the status surface says healthy, the work is not happening.**
A trading runner is worse than a data feed because its silence leaves a live position unmanaged.

## 1. The fail-open signature

A Nautilus node can declare itself RUNNING with **zero instruments and zero engines**:

```
HyperliquidInstrumentProvider: No Hyperliquid instruments matched the requested filters
ExecClient-HYPERLIQUID: Loaded 0 instruments
TradingNode: Timed out (60.0s) waiting for engines to connect
Status  DataEngine.check_connected() == False   ExecEngine.check_connected() == False
TradingNode: RUNNING                      <-- and then silence
```

`graceful_shutdown_on_exception=False` (observed config) means it does not exit on this path.
`launchctl list` shows exit status **0**, so launchd treats it as healthy and, with
`OnDemand = true`, will not relaunch it while the PID lives.

## 2. Detection — five cheap checks, in order

```bash
ps -o pid,etime,time,%cpu,stat -p <PID>        # CPU time is the tell: 0:43 total over 6d = idle
ls -l ~/.hermes/logs/tsmom-nautilus.out.log    # mtime is the whole story
grep -aoE '2026-1[0-2]-[0-9]{2}T[0-9]{2}' LOG | cut -c1-13 | sort | uniq -c
lsof -nP -p <PID> | grep -c TCP                # sockets held, no activity
launchctl list com.hermes.nautilus-tsmom-mainnet   # LastExitStatus / OnDemand
```

Lessons that cost time:

- **Use `grep -a`.** These logs can contain NUL bytes; plain `grep` reports "binary file matches",
  prints nothing, and the empty result reads as "no lines" — faking a clean timeline.
- **The day histogram is the timeline.** A healthy 12H rule writes 1–2 lines per bar boundary
  (00:0x / 12:0x UTC). Two per boundary = alive and deciding; a gap = dead, not "quiet".
- Cross-check the network independently. If `curl -X POST https://api.hyperliquid.xyz/info`
  succeeds now while the node has logged nothing for days, the outage was transient and the
  process **simply never retried** — there is no reconnect loop in this configuration.
- **Never `cat` a redis dump.** `backups/tsmom-phantom/*/redis-namespace.json` is ~10.7 MB of
  base64; count keys instead (§4).

## 3. Fail-closed restart

```bash
launchctl kickstart -k gui/$(id -u)/com.hermes.nautilus-tsmom-mainnet
```

`kickstart -k`, never kill-then-hope (a grep-a-PID-and-exit-0 script reports success while doing
nothing — §4 of the parent skill). Gate acceptance on the **bring-up log**, not the PID:

1. `Loaded <N> instruments` with **N > 0** (0 in the zombie)
2. `DataClient: Connected` **and** `ExecClient: Connected`
3. `TradingNode: RUNNING` only after both
4. a new PID and a log mtime that moves

Observed good bring-up: 589 instruments, both clients Connected, `Cached cloid mappings for 1
existing order(s)`, all engines RUNNING, zero error lines.

## 4. Redis state ghosts ("phantom", one generation back)

Nautilus persists trader state under `trader-<TRADER-ID>:*`; generations accumulate and coexist:

```bash
redis-cli --scan --pattern "trader-TSMOM12H-MAINNET-*:*" | cut -d: -f1 | sort | uniq -c
redis-cli --scan --pattern "trader-<ID>:*" | sed 's/.*-004://' | cut -d: -f1 | sort | uniq -c
```

Measured: `-001` **8,358 keys** (retired), `-002` 1,118, `-003` 1,106, `-004` 1,128 — of which
1 accounts, 543 currencies, 8 index, 563 instruments, **11 orders**, 1 position, 1 strategy state.
The boot line `Cached 11 orders from database` is that namespace, **not** the venue (which held
1 open order). `backups/tsmom-phantom/20260908-003334/redis-namespace.json` is the archived `-001`
namespace: same class, one generation earlier, and the reason
`scripts/enforce-hl-mainnet-controller.py` exists.

**Do not purge before trying reconciliation** — a healthy start recovered the cloid for the single
venue order and reconciled on its own. Purge only on a logged reconciliation mismatch.

## 5. Post-restart behaviour that is not a bug

- The strategy may act within seconds: `SubmitOrder(BUY … MARKET IOC)` at +19 s, filled,
  `PositionClosed`. It is reconciling to its target.
- `OrderCancelRejected` on an old reduceOnly stop arriving right after `PositionClosed` is benign
  — reduce-only orders die with the position.
- A restart hands the strategy whatever position is open, at market. **Treat it as an
  order-mutating action and get explicit approval before firing.**

## 6. Attribution before crediting the dead process

Split the open PnL at the death timestamp before claiming the outage "earned" it:

```
managed   entry 74,444 -> 65,342 (death)   +2.37
unmanaged 65,342   -> 59,137 (now)         +1.62   -> 41% of the open leg, 29% of total
```

The rule had been ticking every 12h and *choosing* to hold; only post-death drift is unmanaged.
"Most of it was luck" without the split is its own fabrication.

## 7. Watch it rather than remember it

`~/.hermes/scripts/tsmom-lane-watch.py` + cron `ee96fa27f842` (15 min, `no_agent`): append-only
`tsmom_watch.db`, one snapshot per tick, alerts on fill / position / order-count change, log age
> 13h, missing PID, or >20% equity move. Standing faults re-fire at most every 6h; healthy ticks
print nothing. Verify a new watch by running it twice — it must fire once, then go quiet.
