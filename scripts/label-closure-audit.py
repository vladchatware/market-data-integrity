#!/usr/bin/env python3
"""Closure audit for nested-event / implication label corpora  (template).

Re-derives label DIRECTION from rung order only, quarantines anything not provably
nested, and reports residual bound breaches split into stale-vintage vs current.
Prices are a diagnostic, never the source of a label.

Why: a wrong-signed label is invisible to coverage/hash gates and looks exactly like a
weak model. See references/ml-dataset-and-label-integrity.md.

Template note: the family dispatch table is dataset-specific. Adapt RULES, then run.

Input jsonl rows need: a_q, b_q, a_thr, b_thr, a_p, b_p, label, family.
Output adds: old_label, direction_source, status(ok|flipped|quarantine), flipped,
price_consistent, stale_price, pair_id.

Usage:
  python label-closure-audit.py --src pairs.jsonl --out pairs_fixed.jsonl
  python label-closure-audit.py --src pairs.jsonl --out pairs_fixed.jsonl --probe 10
"""
import argparse, json, re, sys
from collections import Counter

# ---- closure dispatch: each rule returns 'A_implies_B' | 'B_implies_A' | None --------
EXACT_LEVEL = re.compile(r"\bbe\s+[\d.]+\s*%", re.I)          # unique level wins -> disjoint
LOWHIGH_TAG = re.compile(r"\((low|high)\)", re.I)             # two axes / exact buckets
BELOW       = re.compile(r"\bbelow\b", re.I)
CHANGE      = re.compile(r"\b(decrease|increase)\b.*\bby\b", re.I)
DATE_RX     = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

def as_date(x):
    if isinstance(x, str):
        m = DATE_RX.match(x.strip())
        if m: return tuple(int(g) for g in m.groups())
    return None

def as_num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def derive(r):
    aq, bq = r["a_q"], r["b_q"]
    if EXACT_LEVEL.search(aq) and EXACT_LEVEL.search(bq):
        return None, "exact_level_not_nested"
    if LOWHIGH_TAG.search(aq) or LOWHIGH_TAG.search(bq):
        return None, "ambiguous_lowhigh_axis"
    if CHANGE.search(aq):
        a, b = as_num(r["a_thr"]), as_num(r["b_thr"])
        if a is None or b is None: return None, "unparsed_thr"
        if (a < 0) != (b < 0):    return None, "opposite_signs"
        if abs(a) == abs(b):      return None, "same_size"
        return ("A_implies_B" if abs(a) > abs(b) else "B_implies_A"), "signed_change"
    da, db = as_date(r["a_thr"]), as_date(r["b_thr"])
    if da and db:
        if da == db: return None, "same_date"
        return ("A_implies_B" if da < db else "B_implies_A"), "date_ladder"
    a, b = as_num(r["a_thr"]), as_num(r["b_thr"])
    if a is None or b is None: return None, "unparsed_thr"
    if a == b:                 return None, "same_threshold"
    if BELOW.search(aq) or BELOW.search(bq) or str(r.get("dir", "")).lower() == "below":
        # the explicit `dir` field is load-bearing: many "below" questions never say it
        if BELOW.search(aq) != BELOW.search(bq) and str(r.get("dir", "")).lower() != "below":
            return None, "mixed_above_below"
        return ("A_implies_B" if a < b else "B_implies_A"), "below_ladder"
    return ("A_implies_B" if a > b else "B_implies_A"), "above_or_count_ladder"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--probe", type=int, default=8, help="how many flips to print")
    a = ap.parse_args()

    R = [json.loads(l) for l in open(a.src)]
    out, stats = [], {}
    for r in R:
        lab, reason = derive(r)
        old = r["label"]
        flipped = (lab is not None and lab != old)
        pa, pb = as_num(r.get("a_p")), as_num(r.get("b_p"))
        price_ok = None
        if lab is not None and pa is not None and pb is not None:
            price_ok = (pa <= pb) if lab == "A_implies_B" else (pb <= pa)
        _d = as_date(r.get("a_thr")) or as_date(r.get("b_thr"))
        rec = dict(r, old_label=old, label=lab or old, direction_source=reason,
                   status="quarantine" if lab is None else ("flipped" if flipped else "ok"),
                   flipped=flipped, price_consistent=price_ok,
                   stale_price=bool(_d and _d < (2025, 1, 1)),
                   pair_id=f"{r.get('slug','')}|{r.get('a_thr')}|{r.get('b_thr')}")
        out.append(rec)
        s = stats.setdefault(r.get("family", "?"), Counter())
        s["n"] += 1; s[rec["status"]] += 1
        s["breach"] += int(price_ok is False)

    with open(a.out, "w") as fh:
        for rec in out: fh.write(json.dumps(rec) + "\n")

    sound = [x for x in out if x["status"] != "quarantine"]
    priced = [x for x in sound if x["price_consistent"] is not None]
    breach = [x for x in priced if x["price_consistent"] is False]
    stale = [x for x in breach if x["stale_price"]]
    print(f"{'family':<28}{'n':>5}{'ok':>5}{'flip':>6}{'quar':>6}{'breach':>8}")
    for f, s in sorted(stats.items(), key=lambda t: -t[1]["n"]):
        print(f"{f[:27]:<28}{s['n']:>5}{s['ok']:>5}{s['flipped']:>6}{s['quarantine']:>6}{s['breach']:>8}")
    t = sum(stats.values(), Counter())
    print(f"{'TOTAL':<28}{t['n']:>5}{t['ok']:>5}{t['flipped']:>6}{t['quarantine']:>6}{t['breach']:>8}")
    print(f"\nsound: {len(sound)}/{t['n']} ({100*len(sound)/t['n']:.1f}%)  "
          f"flipped {t['flipped']}  quarantined {t['quarantine']}")
    print(f"residual breaches: {len(breach)}/{len(priced)} "
          f"({100*len(breach)/len(priced):.1f}%) | stale vintage {len(stale)} | "
          f"current {len(breach)-len(stale)} ({100*(len(breach)-len(stale))/len(priced):.1f}%)")
    print("\nnext: verify the flips against an INDEPENDENT instrument (live bid(A) <= ask(B)), "
          "prove each quarantine is non-nested, then compute blast radius on train/eval rows.")
    for rec in [x for x in out if x["flipped"]][:a.probe]:
        print(f"  {rec['family'][:22]:<23} [{rec['direction_source']}] "
              f"{rec['old_label']} -> {rec['label']}")

if __name__ == "__main__":
    sys.exit(main())
