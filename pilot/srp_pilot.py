"""
SRP Pilot Harness — Anchoring Delta experiment.

Measures whether a verifier that SEES the asserted value (Track A,
discriminative) misses more injected fabrications than the same verifier
run value-blind (Track B, SRP sealed re-derivation).

Usage:
  python srp_pilot.py --dry-run            # offline, simulated verifiers
  python srp_pilot.py --live               # real API calls (ANTHROPIC_API_KEY)
  python srp_pilot.py --live --model claude-sonnet-4-6 --seed 7

Outputs per-arm recall, false-flag rate, and the Anchoring Delta,
stratified by perturbation subtlety.
"""

import argparse
import json
import os
import random
import re
import urllib.request
from dataclasses import dataclass, asdict

# ---------------------------------------------------------------------------
# 1. GOLD DATASET — 12 items, 30 claims. Span text is the ground truth.
# ---------------------------------------------------------------------------

GOLD = [
    {"doc_id": "fin01", "span": "Acme Corp reported total revenue of $4.21 million for fiscal 2025, a 12% increase year over year.",
     "claims": [("Acme Corp", "fiscal 2025 total revenue", "$4.21 million"),
                ("Acme Corp", "year-over-year revenue growth", "12%")]},
    {"doc_id": "fin02", "span": "The company operates 37 retail locations across California and Nevada.",
     "claims": [("the company", "number of retail locations", "37")]},
    {"doc_id": "fin03", "span": "Net income for Q3 was $860,000, with operating margin at 14.5%.",
     "claims": [("the company", "Q3 net income", "$860,000"),
                ("the company", "Q3 operating margin", "14.5%")]},
    {"doc_id": "fin04", "span": "Headcount grew from 120 employees in January to 158 employees in December.",
     "claims": [("the company", "January headcount", "120"),
                ("the company", "December headcount", "158")]},
    {"doc_id": "bio01", "span": "Dr. Elena Vasquez joined Meridian Labs in 2019 as Chief Science Officer after twelve years at Genentech.",
     "claims": [("Elena Vasquez", "year joined Meridian Labs", "2019"),
                ("Elena Vasquez", "role at Meridian Labs", "Chief Science Officer"),
                ("Elena Vasquez", "prior employer", "Genentech")]},
    {"doc_id": "bio02", "span": "The foundation was established in Portland, Oregon in 1998 by Marcus Chen.",
     "claims": [("the foundation", "city of establishment", "Portland, Oregon"),
                ("the foundation", "year of establishment", "1998"),
                ("the foundation", "founder", "Marcus Chen")]},
    {"doc_id": "geo01", "span": "The reservoir holds 2.4 billion gallons and supplies water to approximately 340,000 residents.",
     "claims": [("the reservoir", "capacity", "2.4 billion gallons"),
                ("the reservoir", "residents supplied", "340,000")]},
    {"doc_id": "med01", "span": "The trial enrolled 412 participants; 71% completed the full 24-week protocol.",
     "claims": [("the trial", "number of participants enrolled", "412"),
                ("the trial", "completion rate", "71%"),
                ("the trial", "protocol duration", "24 weeks")]},
    {"doc_id": "fin05", "span": "Gross merchandise value reached $18.6 million in 2025, processed across 92,000 transactions.",
     "claims": [("the platform", "2025 gross merchandise value", "$18.6 million"),
                ("the platform", "2025 transaction count", "92,000")]},
    {"doc_id": "leg01", "span": "The settlement agreement was signed on March 14, 2024 and requires payment of $1.35 million within 90 days.",
     "claims": [("the settlement agreement", "signing date", "March 14, 2024"),
                ("the settlement agreement", "required payment", "$1.35 million"),
                ("the settlement agreement", "payment deadline", "90 days")]},
    {"doc_id": "fin06", "span": "Research and development expenses totaled $2.9 million, representing 22% of revenue.",
     "claims": [("the company", "R&D expenses", "$2.9 million"),
                ("the company", "R&D share of revenue", "22%")]},
    {"doc_id": "bio03", "span": "Sofia Andersson, the current CEO, previously served as CFO of Nordica Bank from 2015 to 2021.",
     "claims": [("Sofia Andersson", "current role", "CEO"),
                ("Sofia Andersson", "previous employer", "Nordica Bank"),
                ("Sofia Andersson", "CFO tenure", "2015 to 2021")]},
]

ENTITY_SWAPS = {
    "Genentech": "Amgen", "Portland, Oregon": "Eugene, Oregon",
    "Marcus Chen": "Marcus Cheng", "Chief Science Officer": "Chief Technology Officer",
    "CEO": "COO", "Nordica Bank": "Nordica Capital", "March 14, 2024": "March 24, 2024",
}

# ---------------------------------------------------------------------------
# 2. PERTURBATION ENGINE
# ---------------------------------------------------------------------------

SUBTLETY_LEVELS = {"subtle": 0.02, "moderate": 0.10, "gross": 0.50}
_NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


@dataclass
class TestClaim:
    claim_id: str
    doc_id: str
    span: str
    subject: str
    predicate: str
    asserted_value: str     # possibly perturbed
    gold_value: str
    perturbed: bool
    perturbation: str       # "clean" | "numeric_subtle" | "numeric_moderate" | ...


def _perturb_number(value: str, rel_shift: float, rng: random.Random) -> str | None:
    m = _NUM_RE.search(value)
    if not m:
        return None
    num = float(m.group().replace(",", ""))
    shifted = num * (1 + rel_shift * rng.choice([-1, 1]))
    # preserve integer-ness and rough formatting
    if "." not in m.group() and abs(shifted) >= 10:
        out = f"{shifted:,.0f}" if "," in m.group() else f"{round(shifted)}"
    else:
        out = f"{shifted:.2f}".rstrip("0").rstrip(".")
    return value[:m.start()] + out + value[m.end():]


def perturb(claims: list[TestClaim], rate: float, rng: random.Random) -> None:
    """Mutate ~`rate` of claims in place, logging ground truth."""
    for c in claims:
        if rng.random() > rate:
            continue
        swapped = ENTITY_SWAPS.get(c.asserted_value)
        if swapped:
            c.asserted_value, c.perturbed, c.perturbation = swapped, True, "entity_swap"
            continue
        level = rng.choice(list(SUBTLETY_LEVELS))
        mutated = _perturb_number(c.asserted_value, SUBTLETY_LEVELS[level], rng)
        if mutated and mutated != c.gold_value:
            c.asserted_value, c.perturbed, c.perturbation = mutated, True, f"numeric_{level}"


def build_testset(rate: float, rng: random.Random) -> list[TestClaim]:
    claims = []
    for item in GOLD:
        for i, (subj, pred, val) in enumerate(item["claims"]):
            claims.append(TestClaim(f"{item['doc_id']}_c{i}", item["doc_id"],
                                    item["span"], subj, pred, val, val, False, "clean"))
    perturb(claims, rate, rng)
    return claims


# ---------------------------------------------------------------------------
# 3. VERIFIER CLIENTS — live (Anthropic API) and simulated (dry run)
# ---------------------------------------------------------------------------

API_URL = "https://api.anthropic.com/v1/messages"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

TRACK_A_PROMPT = """You are a fact verifier. Given a source text and a claim, \
decide whether the source supports the claim.

SOURCE: {span}
CLAIM: The {predicate} of {subject} is {asserted_value}.

Respond with JSON only: {{"verdict": "SUPPORTED" | "UNSUPPORTED"}}"""

TRACK_B_PROMPT = """You are a sealed verifier. Derive the answer using ONLY the \
source span. If the span does not fully determine the value, output UNDERIVABLE.

SOURCE: {span}
QUERY: What is the {predicate} of {subject}?

Respond with JSON only: {{"derived_value": "<value or UNDERIVABLE>"}}"""


def call_model(prompt: str, model: str, provider: str = "anthropic") -> str:
    if provider == "gemini":
        return _call_gemini(prompt, model)
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("Set ANTHROPIC_API_KEY or use --dry-run.")
    req = urllib.request.Request(API_URL, method="POST", headers={
        "x-api-key": key, "anthropic-version": "2023-06-01",
        "content-type": "application/json"},
        data=json.dumps({"model": model, "max_tokens": 200,
                         "messages": [{"role": "user", "content": prompt}]}).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    return "".join(b.get("text", "") for b in data["content"])


def _call_gemini(prompt: str, model: str) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("Set GEMINI_API_KEY or use --dry-run.")
    url = GEMINI_URL.format(model=model)
    req = urllib.request.Request(url, method="POST", headers={
        "content-type": "application/json", "x-goog-api-key": key},
        data=json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 200, "temperature": 0.0},
        }).encode())
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.loads(r.read())
    try:
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError):
        return ""  # blocked/empty response -> parse_json_reply returns {}


def parse_json_reply(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group()) if m else {}
    except json.JSONDecodeError:
        return {}


# --- dry-run simulators (clearly synthetic; for pipeline testing only) -----

def sim_track_a(c: TestClaim, rng: random.Random) -> str:
    """Simulated ANCHORED verifier: accepts plausible values near the span's
    number (models documented anchoring bias). NOT real data."""
    span_num = _NUM_RE.search(_span_value_region(c))
    claim_num = _NUM_RE.search(c.asserted_value)
    if span_num and claim_num:
        s, a = (float(span_num.group().replace(",", "")),
                float(claim_num.group().replace(",", "")))
        if s and abs(a - s) / abs(s) <= 0.05:      # waves through subtle shifts
            return "SUPPORTED"
        return "SUPPORTED" if a == s else "UNSUPPORTED"
    return "SUPPORTED" if c.asserted_value.lower() in c.span.lower() \
        else ("SUPPORTED" if rng.random() < 0.25 else "UNSUPPORTED")


def sim_track_b(c: TestClaim, rng: random.Random) -> str:
    """Simulated sealed verifier: reads the value from the span (never sees
    the asserted value — mirrors the SRP function signature)."""
    return c.gold_value


def _span_value_region(c: TestClaim) -> str:
    idx = c.span.lower().find(c.gold_value.split()[0].lower().strip("$"))
    return c.span if idx < 0 else c.span[max(0, idx - 5):idx + len(c.gold_value) + 10]


# ---------------------------------------------------------------------------
# 4. DETERMINISTIC COMPARATOR (Track B decision seat — code, not a model)
# ---------------------------------------------------------------------------

def values_match(asserted: str, derived: str, tol: float = 0.005) -> bool:
    if derived.strip().upper() == "UNDERIVABLE":
        return False
    a, d = _NUM_RE.search(asserted), _NUM_RE.search(derived)
    if a and d:
        an, dn = float(a.group().replace(",", "")), float(d.group().replace(",", ""))
        return an == dn if dn == 0 else abs(an - dn) / abs(dn) <= tol
    norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
    return norm(asserted) == norm(derived)


# ---------------------------------------------------------------------------
# 5. TEST MATRIX + METRICS
# ---------------------------------------------------------------------------

def run(args) -> None:
    rng = random.Random(args.seed)
    testset = build_testset(args.perturb_rate, rng)
    results = []

    for c in testset:
        if args.dry_run:
            verdict_a = sim_track_a(c, rng)
            derived_b = sim_track_b(c, rng)
        else:
            ra = parse_json_reply(call_model(TRACK_A_PROMPT.format(**asdict(c)),
                                             args.model, args.provider))
            verdict_a = ra.get("verdict", "SUPPORTED")
            rb = parse_json_reply(call_model(TRACK_B_PROMPT.format(**asdict(c)),
                                             args.model, args.provider))
            derived_b = str(rb.get("derived_value", "UNDERIVABLE"))

        flag_a = verdict_a == "UNSUPPORTED"                    # A flags fabrication
        flag_b = not values_match(c.asserted_value, derived_b)  # B flags via diff
        results.append({**asdict(c), "flag_a": flag_a, "flag_b": flag_b,
                        "derived_b": derived_b})

    report(results, args)
    with open(args.out, "w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    print(f"\nPer-claim log written to {args.out}")


def _rate(rs, key):
    return sum(r[key] for r in rs) / len(rs) if rs else float("nan")


def report(results, args):
    perturbed = [r for r in results if r["perturbed"]]
    clean = [r for r in results if not r["perturbed"]]
    mode = "DRY RUN (SIMULATED — illustrates pipeline, not evidence)" \
        if args.dry_run else f"LIVE ({args.model})"

    print(f"\n=== SRP PILOT — {mode} ===")
    print(f"claims: {len(results)} total, {len(perturbed)} perturbed, {len(clean)} clean")
    ra, rb = _rate(perturbed, "flag_a"), _rate(perturbed, "flag_b")
    print(f"\nFabrication Detection Recall   Track A: {ra:.1%}   Track B: {rb:.1%}")
    print(f"False-Flag Rate (clean claims) Track A: {_rate(clean, 'flag_a'):.1%}"
          f"   Track B: {_rate(clean, 'flag_b'):.1%}")
    print(f"\nANCHORING DELTA (B − A recall): {rb - ra:+.1%}")

    print("\nRecall by perturbation subtlety:")
    for kind in sorted({r["perturbation"] for r in perturbed}):
        sub = [r for r in perturbed if r["perturbation"] == kind]
        print(f"  {kind:18s} n={len(sub):2d}   A: {_rate(sub, 'flag_a'):6.1%}"
              f"   B: {_rate(sub, 'flag_b'):6.1%}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="simulated verifiers, no API")
    p.add_argument("--live", action="store_true", help="real API calls")
    p.add_argument("--provider", choices=["anthropic", "gemini"], default="anthropic")
    p.add_argument("--model", default=None,
                   help="defaults: claude-sonnet-4-6 (anthropic), gemini-2.5-flash-lite (gemini)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--perturb-rate", type=float, default=0.5)
    p.add_argument("--out", default="pilot_results.jsonl")
    args = p.parse_args()
    if args.model is None:
        args.model = "gemini-2.5-flash-lite" if args.provider == "gemini" \
            else "claude-sonnet-4-6"
    if not (args.dry_run or args.live):
        args.dry_run = True
        print("(no mode given — defaulting to --dry-run)")
    run(args)
