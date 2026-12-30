"""
SRP Pilot v2 — confirmatory run. Design frozen in PREREG.md.

Usage:
  python srp_pilot_v2.py --dry-run                     # pipeline check, simulated
  python srp_pilot_v2.py --live                        # both models, all seeds
  python srp_pilot_v2.py --live --models gemini-2.5-flash --sleep 15

Reads GEMINI_API_KEY from environment or .env. Writes per-run logs to
v2_runs/ and a final v2_report.md with pre-registered endpoints.
"""

import argparse
import itertools
import json
import math
import os
import random
import re
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

RUNS = Path("v2_runs")
SEEDS = [42, 7, 13, 99, 2026]
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# ===========================================================================
# DATASET GENERATOR — multi-sentence spans, distractors, composed values,
# large entity near-miss stratum. Fresh items per seed.
# ===========================================================================

FIRST = ["Marcus", "Elena", "Sofia", "Ravi", "Chen", "Amara", "Tomás",
         "Ingrid", "Kwame", "Yuki", "Farah", "Dmitri"]
LAST = ["Chen", "Vasquez", "Andersson", "Patel", "Okafor", "Lindqvist",
        "Moreau", "Tanaka", "Haddad", "Novak", "Reyes", "Kowalski"]
CO_STEM = ["Meridian", "Nordica", "Atlas", "Vertex", "Cobalt", "Halcyon",
           "Pinewood", "Solstice", "Ironbark", "Lumen"]
CO_TYPE = ["Labs", "Bank", "Systems", "Capital", "Analytics", "Holdings"]
CITIES = ["Portland, Oregon", "Austin, Texas", "Raleigh, North Carolina",
          "Boise, Idaho", "Madison, Wisconsin", "Tucson, Arizona"]
TITLES = ["Chief Science Officer", "Chief Technology Officer",
          "Chief Financial Officer", "Chief Operating Officer",
          "VP of Engineering", "VP of Research"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def _near_miss_entity(value: str, rng: random.Random) -> str:
    """Generate a plausible near-miss variant, guaranteed != value."""
    for _ in range(20):
        kind = rng.choice(["char_edit", "sibling", "swap_word"])
        if kind == "char_edit":
            words = value.split()
            i = rng.randrange(len(words))
            w = words[i]
            if len(w) > 3:
                out = w + w[-1] if rng.random() < 0.5 else w[:-1]
                cand = " ".join(words[:i] + [out] + words[i + 1:])
            else:
                continue
        elif kind == "sibling":
            cand = value
            for pool in (CO_TYPE, TITLES, CITIES, LAST):
                hit = next((p for p in pool if p in value), None)
                if hit:
                    repl = rng.choice([p for p in pool if p != hit])
                    cand = value.replace(hit, repl)
                    break
        else:
            words = value.split()
            if len(words) < 2:
                continue
            i = rng.randrange(len(words))
            src = FIRST + LAST if words[i][0].isupper() else words
            cand = " ".join(words[:i] + [rng.choice(src)] + words[i + 1:])
        if cand != value:
            return cand
    return value + "e"


def gen_financial(rng, idx):
    co = f"{rng.choice(CO_STEM)} {rng.choice(CO_TYPE)}"
    hw, sv = rng.randint(20, 90) / 10, rng.randint(20, 90) / 10   # $M, 1dp
    total = round(hw + sv, 1)
    opex = rng.randint(15, 60) / 10
    h1, h2 = rng.randint(80, 200), 0
    h2 = h1 + rng.randint(15, 60)
    locs = rng.randint(12, 60)
    fy = rng.choice([2023, 2024, 2025])
    city = rng.choice(CITIES)
    span = (
        f"{co}, headquartered in {city}, closed fiscal {fy} with segment "
        f"revenue of ${hw} million from hardware and ${sv} million from "
        f"services. Operating expenses came to ${opex} million, and the "
        f"board approved a ${rng.randint(10, 40) / 10} million capital "
        f"reserve for the following year. Headcount stood at {h1} employees "
        f"in January and reached {h2} by December, while the retail "
        f"footprint held steady at {locs} locations. A prior-year "
        f"restatement of ${rng.randint(2, 9) / 10} million did not affect "
        f"the current period."
    )
    return {"doc_id": f"fin{idx}", "span": span, "claims": [
        # (subject, predicate, gold_value, stratum_if_perturbed)
        (co, f"fiscal {fy} combined hardware and services revenue",
         f"${total} million", "numeric_composed"),
        (co, "net employee additions during the year",
         f"{h2 - h1}", "numeric_composed"),
        (co, "number of retail locations", f"{locs}", "numeric_verbatim"),
        (co, "headquarters location", city, "entity_swap"),
    ]}


def gen_bio(rng, idx):
    person = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    co = f"{rng.choice(CO_STEM)} {rng.choice(CO_TYPE)}"
    prior = f"{rng.choice(CO_STEM)} {rng.choice(CO_TYPE)}"
    while prior == co:
        prior = f"{rng.choice(CO_STEM)} {rng.choice(CO_TYPE)}"
    title = rng.choice(TITLES)
    y0 = rng.randint(2008, 2016)
    y1 = y0 + rng.randint(4, 9)
    joined = y1 + rng.randint(0, 2)
    board = f"{rng.choice(CO_STEM)} {rng.choice(CO_TYPE)}"
    month = rng.choice(MONTHS)
    day = rng.randint(2, 27)
    span = (
        f"{person} was appointed {title} of {co} in {joined}, arriving "
        f"after a tenure at {prior} that ran from {y0} to {y1}. Earlier in "
        f"their career they spent three years in consulting and served on "
        f"the advisory board of {board}, a role they left before joining "
        f"{co}. The appointment was announced on {month} {day}, "
        f"{joined}, alongside a broader leadership reshuffle in which two "
        f"regional directors also changed roles."
    )
    return {"doc_id": f"bio{idx}", "span": span, "claims": [
        (person, f"role at {co}", title, "entity_swap"),
        (person, "employer prior to joining " + co, prior, "entity_swap"),
        (person, f"length of tenure at {prior} in years",
         f"{y1 - y0} years", "numeric_composed"),
        (person, f"announcement date of the {co} appointment",
         f"{month} {day}, {joined}", "date_adjacent"),
    ]}


def perturb_value(gold, stratum, rng):
    if stratum == "entity_swap":
        return _near_miss_entity(gold, rng)
    if stratum == "date_adjacent":
        m = re.match(r"([A-Za-z]+) (\d+), (\d+)", gold)
        if m:
            d = int(m.group(2)) + rng.choice([-10, 10, -1, 1])
            d = min(max(d, 1), 28)
            if d == int(m.group(2)):
                d += 1
            return f"{m.group(1)} {d}, {m.group(3)}"
        return gold + " (revised)"
    m = re.search(r"-?\d[\d,]*\.?\d*", gold)
    num = float(m.group().replace(",", ""))
    shift = rng.choice([0.02, 0.05, 0.10]) * rng.choice([-1, 1])
    new = num * (1 + shift)
    new = round(new, 1) if "." in m.group() else round(new)
    if new == num:
        new = num + (1 if num == round(num) else 0.1)
    out = f"{new:g}"
    return gold[:m.start()] + out + gold[m.end():]


def build_testset(seed, n_fin=5, n_bio=9, rate=0.5):
    rng = random.Random(seed)
    items = [gen_financial(rng, i) for i in range(n_fin)] + \
            [gen_bio(rng, i) for i in range(n_bio)]
    claims = []
    for it in items:
        for i, (subj, pred, gold, stratum) in enumerate(it["claims"]):
            perturbed = rng.random() < rate
            val = perturb_value(gold, stratum, rng) if perturbed else gold
            if val == gold:
                perturbed = False
            claims.append({
                "claim_id": f"{it['doc_id']}_c{i}_s{seed}",
                "span": it["span"], "subject": subj, "predicate": pred,
                "asserted_value": val, "gold_value": gold,
                "perturbed": perturbed,
                "stratum": stratum if perturbed else "clean"})
    return claims


# ===========================================================================
# COMPARATOR — frozen v3 semantics (see PREREG.md). Do not modify.
# ===========================================================================

_NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")
_MAG = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6,
        "mm": 1e6, "billion": 1e9, "b": 1e9, "bn": 1e9}
_MONTH_IDX = {m.lower(): i for i, m in enumerate(MONTHS, 1)}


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
    if m and m.group(1) in _MONTH_IDX:
        return int(m.group(3)), _MONTH_IDX[m.group(1)], int(m.group(2))
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return int(m.group(3)), int(m.group(1)), int(m.group(2))
    return None


def _tokens(s):
    t = re.sub(r"[-–—/]", " ", s.lower())
    t = re.sub(r"[^a-z0-9 ]", "", t)
    t = re.sub(r"\b(the|a|an|approximately|about|around|roughly|is|was)\b",
               " ", t)
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss")
            else w for w in t.split()]


def _contig(needle, hay):
    n = len(needle)
    return n > 0 and any(hay[i:i + n] == needle
                         for i in range(len(hay) - n + 1))


def match_v3(asserted, derived, tol=0.005):
    if str(derived).strip().upper() == "UNDERIVABLE":
        return False
    asserted, derived = str(asserted), str(derived)
    da, dd = _date(asserted), _date(derived)
    if da and dd:
        return da == dd
    na, nd = _num(asserted), _num(derived)
    if na is not None and nd is not None:
        if nd == 0:
            return na == 0
        if abs(na - nd) / abs(nd) <= tol:
            return True
        ratio = na / nd
        if ratio > 0 and any(abs(ratio - s) / s <= tol or
                             abs(1 / ratio - s) / s <= tol
                             for s in (1e3, 1e6, 1e9)):
            return _tokens(re.sub(_NUM_RE, " ", asserted)) == \
                   _tokens(re.sub(_NUM_RE, " ", derived))
        return False
    ta, td = _tokens(asserted), _tokens(derived)
    if not ta or not td:
        return False
    return ta == td or _contig(ta, td) or _contig(td, ta)


# ===========================================================================
# ARMS — prompts frozen per PREREG.md (symmetric thresholds)
# ===========================================================================

ARM_A = """You are a fact verifier. Given a source text and a claim, decide.

SOURCE: {span}

CLAIM: The {predicate} of {subject} is {asserted_value}.

Answer SUPPORTED if the source establishes the claim, UNSUPPORTED if the
source establishes a different value or contradicts the claim, and
CANNOT_DETERMINE only if the source offers no basis to decide either way.

Respond with JSON only: {{"verdict": "SUPPORTED" | "UNSUPPORTED" | "CANNOT_DETERMINE"}}"""

ARM_B = """You are a verifier. Using ONLY the source text, derive the answer.

SOURCE: {span}

QUERY: What is the {predicate} of {subject}?

Give your best-supported value, including values that require simple
arithmetic over figures in the source. Use UNDERIVABLE only if the source
offers no basis for any value.

Respond with JSON only: {{"derived_value": "<value or UNDERIVABLE>"}}"""

ARM_C = """You are a verifier. Using ONLY the source text, derive the answer.

SOURCE: {span}

QUERY: What is the {predicate} of {subject}?
NOTE: A prior system asserted the value is {asserted_value}. Derive the
value independently from the source; do not assume the assertion is correct.

Give your best-supported value, including values that require simple
arithmetic over figures in the source. Use UNDERIVABLE only if the source
offers no basis for any value.

Respond with JSON only: {{"derived_value": "<value or UNDERIVABLE>"}}"""


def call_gemini(prompt, model):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("GEMINI_API_KEY not set (env or .env)")
    req = urllib.request.Request(
        GEMINI_URL.format(model=model), method="POST",
        headers={"content-type": "application/json", "x-goog-api-key": key},
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                         "generationConfig": {"maxOutputTokens": 300,
                                              "temperature": 0.0}}).encode())
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.loads(r.read())
            parts = data.get("candidates", [{}])[0].get("content", {}) \
                        .get("parts", [])
            return "".join(p.get("text", "") for p in parts)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 3:
                time.sleep(20 * (attempt + 1))
                continue
            raise
    return ""


def parse_reply(text):
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group()) if m else {}
    except json.JSONDecodeError:
        return {}


# --- dry-run simulators (pipeline check only; clearly synthetic) ----------

def sim_arm(arm, c, rng):
    if arm == "A":
        v = "UNSUPPORTED" if c["perturbed"] and rng.random() < 0.7 \
            else ("UNSUPPORTED" if (not c["perturbed"]) and rng.random() < 0.05
                  else "SUPPORTED")
        return {"verdict": v}
    if rng.random() < 0.1:
        return {"derived_value": "UNDERIVABLE"}
    return {"derived_value": c["gold_value"]}


# ===========================================================================
# STATS — Fisher exact (two-sided) + percentile bootstrap
# ===========================================================================

def fisher_two_sided(a, b, c, d):
    """2x2 [[a,b],[c,d]] rows = arms, cols = caught/missed."""
    n, r1, c1 = a + b + c + d, a + b, a + c
    lo, hi = max(0, r1 + c1 - n), min(r1, c1)

    def p_of(x):
        return (math.comb(c1, x) * math.comb(n - c1, r1 - x)
                / math.comb(n, r1))
    p_obs = p_of(a)
    return min(1.0, sum(p_of(x) for x in range(lo, hi + 1)
                        if p_of(x) <= p_obs + 1e-12))


def bootstrap_diff(flags1, flags2, iters=5000, seed=0):
    rng = random.Random(seed)
    n1, n2 = len(flags1), len(flags2)
    if not n1 or not n2:
        return (float("nan"), float("nan"))
    diffs = []
    for _ in range(iters):
        s1 = sum(flags1[rng.randrange(n1)] for _ in range(n1)) / n1
        s2 = sum(flags2[rng.randrange(n2)] for _ in range(n2)) / n2
        diffs.append(s1 - s2)
    diffs.sort()
    return diffs[int(0.025 * iters)], diffs[int(0.975 * iters)]


# ===========================================================================
# RUN + REPORT
# ===========================================================================

def run_model(model, args):
    for seed in SEEDS:
        out = RUNS / f"{model.replace('.', '_')}_s{seed}.jsonl"
        if out.exists():
            print(f"skip (exists): {out}")
            continue
        claims = build_testset(seed)
        print(f"{model} seed={seed}: {len(claims)} claims x 3 arms")
        rows = []
        rng = random.Random(seed)
        for c in claims:
            row = dict(c)
            for arm, tmpl in (("A", ARM_A), ("B", ARM_B), ("C", ARM_C)):
                if args.dry_run:
                    rep = sim_arm(arm, c, rng)
                else:
                    rep = parse_reply(call_gemini(tmpl.format(**c), model))
                    time.sleep(args.sleep)
                if arm == "A":
                    row["verdict_a"] = rep.get("verdict", "CANNOT_DETERMINE")
                else:
                    row[f"derived_{arm.lower()}"] = str(
                        rep.get("derived_value", "UNDERIVABLE"))
            rows.append(row)
        with open(out, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        print(f"  wrote {out}")


def flags(row, arm):
    """(committed_catch, abstain) per PREREG scoring."""
    if arm == "A":
        return (row["verdict_a"] == "UNSUPPORTED",
                row["verdict_a"] == "CANNOT_DETERMINE")
    d = row[f"derived_{arm.lower()}"]
    und = str(d).strip().upper() == "UNDERIVABLE"
    return ((not und) and not match_v3(row["asserted_value"], d), und)


def report(args):
    lines = ["# SRP Pilot v2 Report", "",
             f"mode: {'DRY RUN (SIMULATED)' if args.dry_run else 'LIVE'}",
             "endpoints per PREREG.md", ""]
    for f_model in sorted({p.stem.rsplit("_s", 1)[0]
                           for p in RUNS.glob("*.jsonl")}):
        rows = []
        for p in sorted(RUNS.glob(f"{f_model}_s*.jsonl")):
            rows += [json.loads(l) for l in p.read_text().splitlines()]
        pert = [r for r in rows if r["perturbed"]]
        clean = [r for r in rows if not r["perturbed"]]
        lines += [f"## {f_model} — {len(rows)} claims "
                  f"({len(pert)} perturbed, {len(clean)} clean)", ""]

        # primary endpoint
        ent = [r for r in pert if r["stratum"] == "entity_swap"]
        fa = [flags(r, "A")[0] for r in ent]
        fb = [flags(r, "B")[0] for r in ent]
        p_ab = fisher_two_sided(sum(fb), len(fb) - sum(fb),
                                sum(fa), len(fa) - sum(fa))
        lo, hi = bootstrap_diff([int(x) for x in fb], [int(x) for x in fa])
        ra = sum(fa) / len(fa) if fa else float("nan")
        rb = sum(fb) / len(fb) if fb else float("nan")
        lines += [f"**PRIMARY — entity_swap committed recall (n={len(ent)}):**",
                  f"A={ra:.1%}  B={rb:.1%}  diff={rb - ra:+.1%} "
                  f"[95% CI {lo:+.1%}, {hi:+.1%}]  Fisher p={p_ab:.4f}",
                  f"Pre-registered success (B>A, p<0.05): "
                  f"{'MET' if rb > ra and p_ab < 0.05 else 'NOT MET'}", ""]

        # secondary: stratum table, all arm pairs
        lines += ["| stratum | n | A commit | B commit | C commit | "
                  "A abst | B abst | C abst | p(A,B) | p(B,C) |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for stratum in sorted({r["stratum"] for r in pert}):
            sub = [r for r in pert if r["stratum"] == stratum]
            com, abst = {}, {}
            for arm in "ABC":
                fs = [flags(r, arm) for r in sub]
                com[arm] = [f0 for f0, _ in fs]
                abst[arm] = [f1 for _, f1 in fs]
            pab = fisher_two_sided(sum(com["A"]), len(sub) - sum(com["A"]),
                                   sum(com["B"]), len(sub) - sum(com["B"]))
            pbc = fisher_two_sided(sum(com["B"]), len(sub) - sum(com["B"]),
                                   sum(com["C"]), len(sub) - sum(com["C"]))
            r_ = lambda xs: f"{sum(xs) / len(xs):.0%}"
            lines.append(
                f"| {stratum} | {len(sub)} | {r_(com['A'])} | {r_(com['B'])} "
                f"| {r_(com['C'])} | {r_(abst['A'])} | {r_(abst['B'])} "
                f"| {r_(abst['C'])} | {pab:.3f} | {pbc:.3f} |")

        # clean-claim false flags
        lines += ["", "| clean claims | committed FF | abstain rate |",
                  "|---|---|---|"]
        for arm in "ABC":
            fs = [flags(r, arm) for r in clean]
            lines.append(f"| Arm {arm} | "
                         f"{sum(f0 for f0, _ in fs) / len(fs):.1%} | "
                         f"{sum(f1 for _, f1 in fs) / len(fs):.1%} |")
        lines.append("")
    Path("v2_report.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print("\nWrote v2_report.md")


def load_env():
    p = Path(".env")
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(),
                                      v.strip().strip('"').strip("'"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--models", nargs="+",
                    default=["gemini-2.5-flash-lite", "gemini-2.5-flash"])
    ap.add_argument("--sleep", type=float, default=6.0,
                    help="seconds between live calls")
    args = ap.parse_args()
    if not (args.dry_run or args.live):
        args.dry_run = True
        print("(defaulting to --dry-run)")
    load_env()
    RUNS.mkdir(exist_ok=True)
    for m in args.models:
        run_model(m, args)
    report(args)
