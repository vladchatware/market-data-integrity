# ML dataset & label integrity — closure-verified labels

Bars/pipelines have coverage and hash gates (§2, §3b, §3c of SKILL.md). **Labels have
none of those.** A dataset can be complete, monotonic, hash-clean and still be labelled
backwards — and a wrong-signed label looks exactly like a weak model, which is how it
survives review.

The instrument is a **necessary closure**: a relation the labels must satisfy whatever
the model does. Violations are **label defects, not weight defects**, and they are
detectable **with zero labels and zero ground truth**.

Case study (2026-11-22, Laya implication corpus): the fitted head was declared
representation-limited ("constant-model signature, λ at the grid edge") when in fact
**175/925 pairs were labelled backwards** — see §Case study.

## 0. The common-sense gate — four numbers, printed before anything else

Most label damage is not subtle. It is a corpus no human would sign off on if they printed
four numbers. Print them first; a corpus failing any row is **not a task yet**.

| check | how | fail | 2026-11-22 measured |
|---|---|---|---|
| label base rate | share of the majority label | > 0.80 | **0.909** (853 A_implies_B vs 72) |
| cell-identity leak | accuracy using only family+deadline, never the question | > 0.85 | **0.932** |
| rows with contrast | rows in a cell whose label rate ∈ (0.02, 0.98) | < 30% | **132/792 = 17%**, 2 of 9 cells |
| split overlap | eval rows whose family also appears in train | > 0 | **223/301 = 74%**, 4 of 5 families |

Also open the file the trainer actually consumes. `implication_train_v1.jsonl` held only
`input/target/family/direction` — **no thresholds, no `pair_id`, no deadline** — so it could
neither be audited nor joined. A derived file with the evidence stripped out is not the
corpus; the auditable one is the pair file.

The base-rate defect was construction, not modelling: the builder always put the higher rung
in slot A. Deterministically swapping A/B on half the pairs
(`~/.hermes/data/futures/balance_pair_slots.py`) moved base rate 0.909 → **0.508**,
cell-identity leak 0.932 → **0.528**, contrast rows 132 → **792**, without touching a single
question or threshold. Base rate ~1.0 also destroys every calibrated metric: a constant
answer scores 0.909, so "AUC 0.709" was *below* the trivial predictor.

Split-side rule: **a held-out family that appears in train is not held out** — and a
family-constant eval (0.00 / 0.97 / 1.00) makes the metric family identification no matter
how the split is drawn. Split units must be cells (family + deadline), and eval cells must be
absent from train.

## 1. Pick the closure before touching the data

For an implication / nested-event task, `A implies B` requires `P(A) <= P(B)`. For a
probability ladder, rungs must be monotone on their own axis. Match the closure to the
generative structure, not to the metric:

| Family shape | Closure | Direction rule (rung order) |
|---|---|---|
| "reach/at least/above X" (same deadline) | higher ⊂ lower ⇒ `P(hi) <= P(lo)` | `A=>B` iff `a_thr > b_thr` |
| "below X" | lower ⊂ higher | `A=>B` iff `a_thr < b_thr` |
| "continues through <date>" | earlier ⊂ later | `A=>B` iff `date(a) < date(b)` |
| "cut/raise by N bps" | larger move ⊂ smaller, same sign | `A=>B` iff `|a| > |b|` |
| "upper bound **be** x%" | **mutually exclusive**, NOT nested | **quarantine** |
| "(LOW)/(HIGH) $X" tagged ladders | two axes / exact reported buckets | **quarantine** |
| mixed above/below, or unparsed thresholds | none available | **quarantine** |

Quarantine is a first-class outcome. A guessed label is indistinguishable from a leak.

## 2. Re-derive direction structurally, never from prices

Derive the label from rung order only. Prices are a **diagnostic**, because the bound
`P(A) <= P(B)` is necessary but **not sufficient** — cheap/expensive can also mean stale,
one-sided, or a different resolution criterion.

Ideal (rung order) → evidence (snapshot) must stay separate in the output so a reader can
see which one produced each label. Emit per pair: `old_label`, `label`,
`direction_source`, `status ∈ {ok, flipped, quarantine}`, `price_consistent`,
`stale_price`, and a `pair_id` join key.

## 3. Verify with a different instrument than the one that made the fix

This step is where the repair earns trust — and where it catches its own errors.

- **Executable venue check:** `A=>B` requires `bid(A) <= ask(B)` on the live book. Snapshot
  mids are not executable; a violation of *snapshots* is not an arbitrage, a violation of
  *two-sided books* is.
- **Semantics check on quarantines:** prove the family really is non-nested. For the
  fed-rate exact-level family the price ladder was **non-monotone in the level** with ~80%
  of the mass on the modal level (0.8035) and 0.0005–0.0025 elsewhere — a unique winner,
  so never an implication.
- **The check must be able to reverse the fix.** On 2026-11-22 the live book reversed 3/3
  checked `(LOW)` pairs (bid $800B 0.226 > bid $700B 0.151) → the whole family was
  downgraded from `flipped` to `quarantine`; flip count fell 103 → 72, quarantine rose
  78 → 133. A verification that can only confirm is not a verification.

## 4. Attribute the residual, don't just count it

After the fix, recount breaches and split them:

- **stale vintage** — rung date already in the past ⇒ stored prices are dead. Flag
  `stale_price` and exclude from price-based diagnostics (case: 45 of 67 residual breaches).
- **direction** — breaches that survive on current-vintage rows and have two-sided books.
  Case: **22/792 = 2.8%**, consistent with snapshot spread.
- Report the pair: `175/925 (18.9%) → 67/792 (8.5%), of which 45 stale ⇒ 2.8% current`.

## 5. Compute the blast radius before anyone re-fits

Counting affected rows is what turns a data note into a verdict:

- **train:** rows in flipped/quarantined families / total rows (case: **310/1510 = 21%**).
- **eval:** same fraction on the held-out side (case: **142/301 = 47%**), plus whether a
  quarantined family is the eval's **largest** (it was: 78 of 301).

A prior gate verdict computed on that target is **void**, and must be labelled void in
whatever ledger records it — not silently superseded. Void ≠ pass: the representation is
neither exonerated nor convicted.

## 6. ML-specific gates the bar/series audits do not cover

Run these on any labelled corpus before a fit, alongside §1–§5:

1. **Join key.** A feature cache must carry the same `pair_id`/row id as the label file.
   Case: the 1811-row marker cache had **no join key** to the 925 pairs, so no ordering
   constraint could attach to a weight at all. A cache you cannot join is not a cache.
2. **Effective n, not row count.** Count independent units (contracts, events, dates), not
   rows. Case: 1510 rows / **63 contract families**; the eval side was 301 rows but **5
   families with near-pure labels** (0.97 / 1.00 / 0.00 / 0.00 / 0.00) — so "AUC 0.709"
   was a five-group ranking, and a per-question bar of 0.90 was untestable by construction.
3. **Within-unit contrast.** If a family's label is constant across all its rungs there is
   no cross-sectional signal to learn: measure `share of families with label disagreement`
   and discard the rest from cross-sectional claims.
4. **Leakage of the label into the feature.** Timestamps on both sides of the anchor,
   question text that reveals the resolution, ladder metadata that encodes the direction.
5. **Class balance per family**, not just overall — a pooled 0.41 mean can hide families
   that are 0.00 or 1.00.
6. **A repaired corpus does not inherit the old gate.** New labels ⇒ new holdout cut under
   the one-shot protocol, pre-registered before the fit.

## 7. Record it

- Amendment in the owning `RESULTS.md` with the measured numbers, including the errors the
  verification caught.
- The repair scripts and the fixed corpus are artifacts: state paths, not intentions.
- If a fit was gated on the corrupted target, mark that cycle **void** in the ledger and
  say what it does *not* prove.

## Case study — numbers worth re-reading

```
corpus                     925 pairs, 10 families, Polymarket implication task
closure                    P(A) <= P(B) for A=>B
breaches before            175/925  (18.9%)
structural re-derivation   72 flipped · 133 quarantined · 720 ok  => 792 sound (85.6%)
quarantined                fed rate 78 (exact level) · anthropic 55 ((LOW)/(HIGH) axis)
live venue on the flips    32 confirmed · 0 contradicted · 40 no two-sided book
first pass, before verify  103 flipped · 847 sound  (anthropic 31 later reversed 3/3 live)
residual after fix         67/792 (8.5%) · 45 stale vintage · 22/792 = 2.8% current
blast radius               train 310/1510 = 21% · eval 142/301 = 47%
prior verdict              0.709 held-out AUC -> VOID (measured a corrupted target)
-- common-sense layer, same corpus --
label base rate            0.909 (853 A_implies_B vs 72)   -> balanced 0.508
cell-identity leak         0.932                          -> balanced 0.528
contrast rows              132/792 (2 of 9 cells)          -> balanced 792/792
split overlap              223/301 eval rows in a train family (4 of 5 families)
trainer file               813 rows, no pair_id/thr/deadline -> unauditable, unjoinable
clean classes              duplicate keys 6 (0 conflicting) · reversed pairs 0 · a_thr==b_thr 0
```

Tooling: `~/.hermes/data/futures/fix_implication_labels.py` (structural re-derivation),
`verify_label_fix.py` (live venue + quarantine semantics + residual),
`label_defect_sweep.py` (§0 gate + split/duplicate/constant-lane checks),
`balance_pair_slots.py` (base-rate repair), `rebuild_auditable_split.py` (cell-disjoint,
join-keyed train/eval), and the reusable copy in `scripts/label-closure-audit.py`. Adapt the
family dispatch table — the pattern is general, the regexes are not.
