# Dataset census — the five numbers to pull before any aggregate or fit

A store can be complete, hash-clean, monotonic and still useless as a training target, because
the *label column* is degenerate or the coverage is not what the row count implies. Census the
store first; every number below is a measured value from this fleet, 2026-11-22.

## The five queries

```python
# 1 base rate of every categorical label column
SELECT outcome, COUNT(*) FROM t GROUP BY 1 ORDER BY 2 DESC;
# 2 concentration: does one family/group hold almost everything?
SELECT family, COUNT(*) FROM t GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
# 3 zero-variance columns (a "label" that never varies)
SELECT COUNT(DISTINCT y2) FROM payoff;          -- 1 means dead column
# 4 NULL coverage on every outcome/metric column
SELECT COUNT(*), COUNT(gross_R_1R) FROM kz_outcomes;
# 5 split integrity: do eval groups also appear in train?
-- join the two sides on the group key and count the overlap
```

## What the census found (2026-11-22)

| store | rows | finding | consequence |
|---|---|---|---|
| `labels.db / labels` | 415,758 | `confirm` **343,221 = 82.6%**; family **L4 = 401,236 = 96.5%** | any accuracy claim must sit against the 0.826 constant baseline; no cross-section to hold out by family |
| `labels.db / payoff.y2` | 29,796 | **constant 0** — zero variance | anything reading `y2` learns nothing; check before it enters a feature set |
| `labels.db / payoff.y` | 29,796 | 15,333 / 14,463 = **51.5%** | this is the reference shape for a usable target |
| `kz_decisions.db / kz_outcomes` | 51,558 | `gross_R_1R` **NULL 31,400 = 60.9%** | `AVG()` silently reports on 39% of the population; filter `IS NOT NULL` and state coverage |
| implication corpus | 925 pairs | base rate **0.909**, cell leak **0.932**, contrast rows **132/792**, split overlap **223/301** | the metric was a constant-predictor test (see `ml-dataset-and-label-integrity.md` §0) |

Genuine imbalance is **not** a defect — most level touches really do resolve to `confirm`, and
`payoff.y` is healthy at 51.5%. The defect is quoting a discrimination metric without its
baseline, or treating a 96.5%-single-family store as if per-family generalisation were testable.

## Rules

1. **Census before aggregate.** Any `AVG`/`rate`/`accuracy` on a store you have not censused is
   a number about an unknown population.
2. **State coverage beside every outcome statistic** — resolved rows over total rows. 39% of
   `kz_outcomes` is not a detail, it is the denominator.
3. **A zero-variance label column is a bug or a placeholder, never a feature.** Query
   `COUNT(DISTINCT col)` before joining anything into a design matrix.
4. **Baseline before model.** Report majority-class / constant-predictor performance next to
   every accuracy, AUC or balanced-accuracy figure. On the implication corpus the celebrated
   0.709 was *below* the 0.909 constant.
5. **Concentration defeats holdout design.** If one group holds >90% of rows, a family-disjoint
   split leaves single-digit groups on the eval side — say so instead of quoting an AUC.

## Where this sits

- `market-data-integrity/references/ml-dataset-and-label-integrity.md` §0 — the label-side gate
  (base rate, cell-identity leak, contrast rows, split overlap) and the balancing fix.
- `calibrated-signal-research/references/label-closure-audit.md` — the closure audit for nested
  event corpora.
- `research-model-evaluation/references/cycle-verdict-ledgering.md` — what to do when a metric
  computed on an uncensused store turns out to be void.
