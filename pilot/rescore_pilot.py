"""
SRP Pilot Re-scorer — comparator v2, applied post-hoc to logged runs.

Reads pilot_runs/*.jsonl (no API calls), re-scores every Track B verdict
with an improved value normalizer, and reports:
  1. What the original B false-flags actually were:
     UNDERIVABLE vs format mismatch (fixed by v2) vs true wrong derivation
  2. Corrected metrics under v2 — applied uniformly to ALL rows, clean AND
     perturbed, so recall can legitimately drop if v2 rescues a fabrication
     that only "failed" on formatting.

Usage: python rescore_pilot.py
"""

import json
import re
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

RESULTS_DIR = Path("pilot_runs")
_NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")

_MAG = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6,
        "mm": 1e6, "billion": 1e9, "b": 1e9, "bn": 1e9}
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"], 1)}


def _num_v2(s: str) -> float | None:
    """Extract a number with magnitude-word and currency handling."""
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


def _date_v2(s: str):
    """Normalize 'March 14, 2024', '2024-03-14', '3/14/2024' -> (y, m, d)."""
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


def _text_v2(s: str) -> str:
    t = s.lower()
    t = re.sub(r"[-–—]", " ", t)                      # 24-week -> 24 week
    t = re.sub(r"[^a-z0-9 ]", "", t)
    t = re.sub(r"\b(the|a|an|approximately|about|around|roughly)\b", " ", t)
    t = re.sub(r"(\d+)\s*(weeks?|days?|months?|years?|employees?|"
               r"participants?|locations?|transactions?|residents?|"
               r"gallons?)\b", r"\1 \2", t)
    # singularize trailing unit words for comparison
    t = re.sub(r"(weeks|days|months|years|employees|participants|locations|"
               r"transactions|residents|gallons)\b",
               lambda m: m.group(1)[:-1], t)
    return re.sub(r"\s+", " ", t).strip()


def match_v2(asserted: str, derived: str, tol: float = 0.005) -> bool:
    if derived.strip().upper() == "UNDERIVABLE":
        return False
    da, dd = _date_v2(asserted), _date_v2(derived)
    if da and dd:
        return da == dd
    na, nd = _num_v2(asserted), _num_v2(derived)
    if na is not None and nd is not None:
        # unit-word tolerance: if magnitudes differ by exactly 1e3/1e6/1e9
        # AND text units agree, treat scale words as normalization, else strict
        if nd == 0:
            return na == 0
        if abs(na - nd) / abs(nd) <= tol:
            return True
        ratio = na / nd if nd else 0
        if any(abs(ratio - s) / s <= tol or abs(1 / ratio - s) / s <= tol
               for s in (1e3, 1e6, 1e9) if ratio > 0):
            return _text_v2(re.sub(_NUM_RE, "", asserted)) == \
                   _text_v2(re.sub(_NUM_RE, "", derived))
        return False
    ta, td = _text_v2(asserted), _text_v2(derived)
    return ta == td or (len(ta) > 3 and len(td) > 3 and (ta in td or td in ta))


def main():
    files = sorted(RESULTS_DIR.glob("*.jsonl"))
    if not files:
        raise SystemExit("no pilot_runs/*.jsonl found")

    by_model = defaultdict(list)
    for f in files:
        model = f.stem.rsplit("_s", 1)[0]
        rows = [json.loads(l) for l in f.read_text().splitlines()]
        by_model[model].append(rows)

    for model, runs in by_model.items():
        print(f"\n=== {model} — comparator v2 re-score ({len(runs)} seeds) ===")

        # 1. autopsy of ORIGINAL clean-claim false flags
        autopsy = Counter()
        examples = []
        for rows in runs:
            for r in rows:
                if r["perturbed"] or not r["flag_b"]:
                    continue
                d = str(r["derived_b"])
                if d.strip().upper() == "UNDERIVABLE":
                    autopsy["underivable"] += 1
                elif match_v2(r["asserted_value"], d):
                    autopsy["format_mismatch_fixed_by_v2"] += 1
                else:
                    autopsy["true_wrong_derivation"] += 1
                    examples.append((r["claim_id"], r["asserted_value"], d))
        print("original B false-flag autopsy:", dict(autopsy) or "none")
        for cid, a, d in examples[:8]:
            print(f"    wrong derivation: {cid}: asserted={a!r} derived={d!r}")

        # 2. corrected metrics under v2 (uniform: clean AND perturbed)
        ra, rb, ffb, deltas = [], [], [], []
        strata = defaultdict(lambda: [0, 0, 0])  # kind -> [n, a_flags, b_flags]
        for rows in runs:
            pert = [r for r in rows if r["perturbed"]]
            clean = [r for r in rows if not r["perturbed"]]
            a_rec = sum(r["flag_a"] for r in pert) / len(pert)
            b_flags_p = [not match_v2(r["asserted_value"], str(r["derived_b"]))
                         for r in pert]
            b_rec = sum(b_flags_p) / len(pert)
            b_ff = sum(not match_v2(r["asserted_value"], str(r["derived_b"]))
                       for r in clean) / len(clean)
            ra.append(a_rec); rb.append(b_rec); ffb.append(b_ff)
            deltas.append(b_rec - a_rec)
            for r, bf in zip(pert, b_flags_p):
                s = strata[r["perturbation"]]
                s[0] += 1; s[1] += r["flag_a"]; s[2] += bf

        fmt = lambda xs: f"{st.mean(xs):.1%} (min {min(xs):.1%}, max {max(xs):.1%})"
        print(f"\n  Track A recall (unchanged):      {fmt(ra)}")
        print(f"  Track B recall under v2:         {fmt(rb)}")
        print(f"  Track B clean false-flags v2:    {fmt(ffb)}")
        print(f"  ANCHORING DELTA under v2:        {fmt(deltas)}")
        print("\n  stratum              n    A recall   B recall (v2)")
        for kind in sorted(strata):
            n, af, bf = strata[kind]
            print(f"  {kind:18s} {n:3d}   {af/n:7.1%}   {bf/n:7.1%}")


if __name__ == "__main__":
    main()
