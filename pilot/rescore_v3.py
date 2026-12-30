"""
SRP Pilot Re-scorer v3 — fixes the v2 containment bug and decomposes
Track B's recall by cause. No API calls; reads pilot_runs/*.jsonl.

Changes vs v2, both applied uniformly to all rows:

1. TOKEN-LEVEL matching replaces character-substring containment.
   v2's `ta in td` treated "marcus chen" as contained in "marcus cheng",
   silently rescuing near-miss entity fabrications. v3 tokenizes and
   requires the asserted token sequence to appear as a CONTIGUOUS
   token subsequence ("chen" != "cheng" -> flagged; "24 week" inside
   "24 week protocol" -> matched).

2. CAUSE-SPLIT recall for Track B:
   - derived-mismatch catches: verifier derived a value, comparator
     found a conflict (the anchoring-free detection the thesis claims)
   - UNDERIVABLE catches: verifier declined; counts as a flag only via
     conservatism, not via re-derivation
   Reported separately so conservatism can't masquerade as anchoring
   avoidance. Same split for clean-claim false flags.

Usage: python rescore_v3.py
"""

import json
import re
import statistics as st
from collections import defaultdict
from pathlib import Path

RESULTS_DIR = Path("pilot_runs")
_NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")
_MAG = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6,
        "mm": 1e6, "billion": 1e9, "b": 1e9, "bn": 1e9}
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}


def _num(s):
    t = s.lower().replace("usd", "").replace("dollars", "").replace("$", "")
    m = _NUM_RE.search(t)
    if not m:
        return None
    val = float(m.group().replace(",", ""))
    tail = t[m.end():].strip().lstrip("-— ")
    for word, scale in _MAG.items():
        if tail.startswith(word):
            return val * scale
    return val


def _date(s):
    t = s.strip().lower().rstrip(".")
    m = re.match(r"([a-z]+)\s+(\d{1,2}),?\s+(\d{4})", t)
    if m and m.group(1) in _MONTHS:
        return int(m.group(3)), _MONTHS[m.group(1)], int(m.group(2))
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return int(m.group(3)), int(m.group(1)), int(m.group(2))
    return None


def _tokens(s):
    t = s.lower()
    t = re.sub(r"[-–—/]", " ", t)
    t = re.sub(r"[^a-z0-9 ]", "", t)
    t = re.sub(r"\b(the|a|an|approximately|about|around|roughly|is|was)\b",
               " ", t)
    toks = t.split()
    # singularize simple plural unit/count words
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss")
            else w for w in toks]


def _contig_subseq(needle, hay):
    n, h = len(needle), len(hay)
    return n > 0 and any(hay[i:i + n] == needle for i in range(h - n + 1))


def match_v3(asserted: str, derived: str, tol: float = 0.005) -> bool:
    if derived.strip().upper() == "UNDERIVABLE":
        return False
    da, dd = _date(asserted), _date(derived)
    if da and dd:
        return da == dd
    na, nd = _num(asserted), _num(derived)
    if na is not None and nd is not None:
        if nd == 0:
            return na == 0
        if abs(na - nd) / abs(nd) <= tol:
            return True
        ratio = na / nd if nd else 0
        if any(abs(ratio - s) / s <= tol or (ratio > 0 and abs(1/ratio - s)/s <= tol)
               for s in (1e3, 1e6, 1e9)):
            return _tokens(re.sub(_NUM_RE, " ", asserted)) == \
                   _tokens(re.sub(_NUM_RE, " ", derived))
        return False
    ta, td = _tokens(asserted), _tokens(derived)
    if not ta or not td:
        return False
    return ta == td or _contig_subseq(ta, td) or _contig_subseq(td, ta)


def _is_underivable(d):
    return str(d).strip().upper() == "UNDERIVABLE"


def main():
    files = sorted(RESULTS_DIR.glob("*.jsonl"))
    if not files:
        raise SystemExit("no pilot_runs/*.jsonl found")
    by_model = defaultdict(list)
    for f in files:
        by_model[f.stem.rsplit("_s", 1)[0]].append(
            [json.loads(l) for l in f.read_text().splitlines()])

    for model, runs in by_model.items():
        print(f"\n=== {model} — v3 re-score ({len(runs)} seeds) ===")
        ra, rb_total, rb_derived, ff_total, ff_und = [], [], [], [], []
        deltas_total, deltas_derived = [], []
        strata = defaultdict(lambda: [0, 0, 0, 0])  # n, a, b_derived, b_und

        for rows in runs:
            pert = [r for r in rows if r["perturbed"]]
            clean = [r for r in rows if not r["perturbed"]]

            a = sum(r["flag_a"] for r in pert) / len(pert)
            b_und = [_is_underivable(r["derived_b"]) for r in pert]
            b_mis = [not u and not match_v3(r["asserted_value"], str(r["derived_b"]))
                     for r, u in zip(pert, b_und)]
            bt = sum(u or m for u, m in zip(b_und, b_mis)) / len(pert)
            bd = sum(b_mis) / len(pert)

            c_und = sum(_is_underivable(r["derived_b"]) for r in clean) / len(clean)
            c_tot = sum(_is_underivable(r["derived_b"]) or
                        not match_v3(r["asserted_value"], str(r["derived_b"]))
                        for r in clean) / len(clean)

            ra.append(a); rb_total.append(bt); rb_derived.append(bd)
            ff_total.append(c_tot); ff_und.append(c_und)
            deltas_total.append(bt - a); deltas_derived.append(bd - a)
            for r, u, m in zip(pert, b_und, b_mis):
                s = strata[r["perturbation"]]
                s[0] += 1; s[1] += r["flag_a"]; s[2] += m; s[3] += u

        fmt = lambda xs: f"{st.mean(xs):.1%} (min {min(xs):.1%}, max {max(xs):.1%})"
        print(f"  Track A recall:                     {fmt(ra)}")
        print(f"  Track B recall TOTAL (v3):          {fmt(rb_total)}")
        print(f"  Track B recall DERIVED-ONLY (v3):   {fmt(rb_derived)}")
        print(f"  B clean false-flags total (v3):     {fmt(ff_total)}")
        print(f"      of which UNDERIVABLE:           {fmt(ff_und)}")
        print(f"  DELTA total (B_total − A):          {fmt(deltas_total)}")
        print(f"  DELTA derived-only (B_derived − A): {fmt(deltas_derived)}")
        print("\n  stratum              n    A       B derived-catch  B underivable-catch")
        for kind in sorted(strata):
            n, a, bd_, bu = strata[kind]
            print(f"  {kind:18s} {n:3d}  {a/n:6.1%}   {bd_/n:10.1%}   {bu/n:12.1%}")


if __name__ == "__main__":
    main()
