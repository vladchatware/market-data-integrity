# Offsite offload gates: split → public create → ready → verify → prune

Class-level procedure for pushing a large local archive (exchange monthly ZIPs, klines dumps,
tapes) to Kaggle as an offsite copy **without** silent failure. Measured on the BTCUSDT
bookTicker corpus, 2026-10-31 → 11-01: 9 months, 4 datasets, every member hash-verified.

Two scripts implement it and should be used rather than re-typed:
`scripts/offload-daily-split-dataset.py` and `scripts/prune-verified-offsite-sources.py`.

## Gate order (never reorder, never shortcut)

1. **Free-space floor.** `df -g /System/Volumes/Data`, refuse below 10 GB. A monthly split needs
   ~9 GB of outputs next to a 7 GB source. Read `df`, never `du`.
2. **Split in one streaming pass.** Source archives are not time-sorted, so one pass with N open
   day-writers beats N rescans by a factor of N. Result: 28–31 members of 1.0–3.3 GB.
3. **Public create.** `kaggle datasets create -p DIR -u`. Metadata `isPrivate` is ignored at
   create time; `-u` is the switch. Flip later with `datasets metadata <ref> -p DIR --update`.
4. **Wait for `ready`.** 6–20 min for 30-member datasets; two 40 GB probes took ~1 h. A create
   printing "being created" + URL and exiting 0 proves nothing.
5. **Verify every member.** Remote `<zip-stem>/<inner-file>`, compare Content-Length AND
   `x-goog-hash` MD5 to the local CSV. Size alone passes truncated uploads.
6. **Delete locals only after a full-green verify**, then record rows/csv_bytes/payload_bytes and
   per-day content hashes in a manifest that outlives the files.

## Failure signatures and what each means

| signature | meaning | action |
|---|---|---|
| 403 on status/files | dataset does not exist (or is not yours) | check `list --mine`, never retry the 403 |
| create rc=0, prints URL, never listed | ingest/activation failure, not a transport error | re-list later; if still absent after ~1 h, treat the payload shape as the cause |
| listed but `files` empty / zero sizes | activation incomplete | keep polling |
| verify mismatch on one member | truncated or re-encoded object | halt, keep locals, re-create as a new version |
| `list --mine` SSL EOF | transport unknown, under upload saturation | retry; do NOT read as absent |

## Payload envelope (empirical, bookTicker)

- Works: 59.4 GB single member; 112 GB dataset total; 40 GB synthetic; 68.27 GB across 31 members.
- Fails: 68.3 GB and 88.9 GB single members; 130–157 GB totals. They upload fine (rc=0, URL
  printed) and then never materialize.
- So cap **per-member** size, not total size, when designing the unit.

## Prune law

Verify-before-prune offsite: re-hash the local source against the remote object in the same pass
as the `unlink`. Proven on 7 sources of 15–59 GB. After pruning, remove staging dirs holding
hardlinks or `df` will not move; report `df`.

## Disk traps

- Hardlinks: `du` double-counts, one `unlink` frees nothing. Check `ls -l` link counts.
- A 466 GB volume that reads "99% full" with 6 GB free will abort large builds mid-write;
  enforce the floor in the driver so a long unattended campaign cannot wedge the machine.
