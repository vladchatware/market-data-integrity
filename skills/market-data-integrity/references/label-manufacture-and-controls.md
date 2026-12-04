# Manufacturing labels at scale, and the control a fitted direction must beat

Companion to `ml-dataset-and-label-integrity.md`. That file covers auditing labels you were
handed. This one covers **making more of them for free** once the audit says the corpus is too
small, and the **null** that decides whether any fitted direction means anything.

## 1. Ladder harvest — labels that need no human

Inside one event, the stricter rung implies the looser one. So an event with N ladder markets
yields up to N(N−1) directed pairs whose labels follow from rung order alone — and once the
markets resolve, the outcome is an **independent check** on every pair (stricter YES ⇒ looser
must be YES).

Measured 2026-11-22 on the Polymarket archive:

```
438,058 resolved events  ->  14,417 ladder events  ->  1,543,156 pairs
resolution-checkable     1,541,771   consistent 99.994%   (96 contradictions dropped)
families                 447
```

That is ~1,600× a hand-built corpus, for one crawl plus a builder.

### Parsing rules that decide whether it works at all

- **Read the rung from `groupItemTitle`**, the venue's clean per-outcome label ("104,000",
  "November 30"). Regexing numbers out of question text is order-dependent: "above $104,000 on
  October 1" can yield 104000 or 1. First builder version produced **34 pairs from 438k
  events**; switching to `groupItemTitle` produced 1.54M.
- **Date ladders**: take the rung from the date *in the question*. The market `endDate` is
  identical across rungs of one event, so keying on it collapses the ladder to a single rung —
  zero pairs while the event still counts as "kept". That is a silent zero: count **distinct
  rungs**, not rows, and assert `>= 3` distinct before emitting.
- **`negRisk: true` events are mutually-exclusive baskets** ("who wins the nomination") — never
  nested; quarantine wholesale. Same for exact-level ladders ("upper bound **be** 2.25%") and
  `(LOW)/(HIGH)` tagged ladders.
- **Direction semantics are per group, not per event**: price ladders ("reach $X") and dip
  ladders ("dip to $X") co-occur inside one event. Group markets by direction (and kind), build
  one ladder per group, and never quarantine the whole event because two kinds collided.
- **Resolution contradictions are data, not noise to delete silently**: record
  `resolution_consistent` per pair, count them, and drop only after the rate is known
  (96/1.54M here — parse noise, not a systematic inversion).

### Then the §0 gate applies twice more

1. **Balance the slots.** A harvest emits 100% `A_implies_B`, i.e. base rate **1.00** — exactly
   the defect that voids every calibrated metric. Swap A/B on half the pairs by hash and flip the
   label with them. Target yes-rate ≈ 0.50 on both sides.
2. **Split by family, never by row.** Pairs inside one event share rungs, so they are not
   independent. Whole families go to one side; assert zero family overlap.

### Cost

A marker/label forward pass runs ~**1.05 s/item**. 6,000 pairs ≈ 105 min; 1.54M pairs ≈ 19 days.
Sample stratified by family (e.g. cap per family, evenly spaced within family) and state the
arithmetic. **Effective n is (events × rungs), not the pair count** — 1.5M pairs of 14k events is
not 1.5M observations.

## 2. The matched-norm random-direction control

Before believing any fitted direction evaluated on a small set, measure what a **random
direction of the same norm** scores through the identical pipeline.

v3 gate, 2026-11-22: n = 66 per cell, 20 random draws gave AUCs from **0.077 to 0.928**. Two
consequences:

- A cell that size **cannot certify a modest effect**. Any single result inside that range is
  indistinguishable from noise, and the honest report says so.
- Therefore report each arm's margin over the control's **mean and p95**, not only its own AUC.
  "0.557 against a bar of 0.65" means nothing when random reaches 0.93 on the same rows.

Failure signatures the control exposes:

- **Ridge whose max-λ optimum is the constant model** — the likelihood is maximised by the most
  regularised solution, i.e. the feature map carries no class structure *for that target*.
- **An ordering-constraint solve that is anti-correlated out of sample** (AUC 0.086 in the v3
  gate). Usually means the axis is encoded **family-specifically**, so one global direction
  inverts across families — a representation finding, not a solver bug.
- **A constraint-only objective must carry `||w|| = 1` or a margin term.** Unconstrained, `w = 0`
  satisfies every ordering constraint and reproduces the constant model exactly.

## 3. Reporting shape

State, in this order: corpus provenance and counts → base rate and family overlap **after**
balancing → control spread → each arm's per-cell and pooled metrics → verdict against a bar
registered *before* the fit. If the fit fails, that is the result; the next lever is corpus size
or representation, never another λ grid on the same rows.
