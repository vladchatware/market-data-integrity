# fwd_touch_watcher int(None) crash — 2026-10-27 incident note

Class: latent guard-branch crash surfacing days after the fix that introduced it.
Skill home: market-data-integrity §4 (failure modes). This file is the full case detail.

## Traceback (cron alert, rc=1)

```
File ".../fwd_touch_watcher.py", line 469, in advance_exits
    " where entry_id=?", (fav, stop_cur, int(pending), eid))
TypeError: int() argument must be a string, a bytes-like object or a number, not 'NoneType'
```

## Root cause

The 2026-10-22..25 fix for the empty-batch cursor bug (bumping
`processed_upto_ms` on empty batches walked every cursor past `window_end_ms`
and silently killed all exit processing — 27 entries, 0 exits) had this shape:

```python
if pending is None and bars:
    # advance cursor on non-empty batch
else:
    # UPDATE ... processed_upto_ms=int(pending)   ← crashes when pending is None
```

The `else` branch was written FOR the pending case (a stop triggered on the
newest closed bar; fill lands at next bar's open, not yet available → park
cursor at the trigger bar, retry next tick). But it ALSO caught the normal
empty-batch case — an OPEN entry whose window just opened, before its first 5m
bar closes: `bars=[]`, `pending=None` → `int(None)`.

The crash path was never exercised when the fix shipped, because no OPEN entry
happened to sit in a fresh window for days afterwards. First post-fix OPEN
entry entering its window tripped it.

## Fix (semantics preserved, third case made explicit)

```python
if pending is not None:
    # park cursor at trigger bar, retry next tick
    fcon.execute("update entries set fav_ext=?, stop_cur=?, processed_upto_ms=?"
                 " where entry_id=?", (fav, stop_cur, int(pending), eid))
elif bars:
    # advance cursor ONLY on a non-empty batch (original 10-22..25 guard)
    last_ot = bars[-1][0]
    fcon.execute("update entries set fav_ext=?, stop_cur=?, processed_upto_ms=?"
                 " where entry_id=?", (fav, stop_cur, int(last_ot) + 300000, eid))
# else: empty batch, nothing pending — leave cursor alone (normal)
```

## Verification protocol that worked

1. Manual tick from the working dir: `python fwd_touch_watcher.py` → rc=0.
2. Row-count check before/after: `OPEN=1 exits=32 joins=5` unchanged — a
   failed tick commits nothing (`fcon.commit()` only at the end), so a crashed
   run leaves the DB untouched. Verify this rather than assuming it.
3. Next scheduled cron tick passing is the standing proof.

## Transferable rules

- A guard-fix's `else` branch is code too — enumerate EVERY case that falls
  into it before shipping (here: pending vs non-empty vs EMPTY).
- Crash-on-alert with commit-at-end design = no data damage by construction,
  but say so from evidence (counts unchanged), not assertion.
- Cron rc=1 on a watcher is a pipeline incident under market-data-integrity
  §4: read traceback → locate guard → check DB state → patch → prove → report.
