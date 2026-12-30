"""
Second look at the confirmatory run. Reads v2_runs/*.jsonl. No API calls.

PREREG.md fixed one main test in advance. Everything in this file was
added AFTER seeing the results, so treat it as exploratory:

1. Splits the changed names into spelling edits ("Officer" -> "Officerr")
   and genuinely different names ("Boise, Idaho" -> "Austin, Texas").
2. Uses McNemar's exact test. Every arm saw the same claims, so the
   comparison is paired. The pre-registered Fisher test treats the arms
   as separate samples.
3. Checks that arithmetic catches come from a different NUMBER and not
   from a missing "$" or "million".

Usage: python analysis.py
"""

import json
from math import comb
from pathlib import Path

from srp_pilot_v2 import _num, flags

RUNS = Path(__file__).parent / "v2_runs"
MODELS = ["gemini-2_5-flash-lite", "gemini-2_5-flash"]
ARMS = "ABC"
COMPOSED = ("combined hardware", "net employee", "length of tenure")


def load(model):
    return [json.loads(line) for path in sorted(RUNS.glob(f"{model}_s*.jsonl"))
            for line in path.read_text().splitlines()]


def is_spelling_edit(row):
    """True when one word only gained a repeated last letter or lost its last letter."""
    old, new = row["gold_value"].split(), row["asserted_value"].split()
    if len(old) != len(new):
        return False
    changed = [(a, b) for a, b in zip(old, new) if a != b]
    if len(changed) != 1:
        return False
    a, b = changed[0]
    return b == a + a[-1] or b == a[:-1]


def mcnemar(first, second):
    """Exact two-sided p-value for paired yes/no results."""
    only_first = sum(a and not b for a, b in zip(first, second))
    only_second = sum(b and not a for a, b in zip(first, second))
    n = only_first + only_second
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(only_first, only_second) + 1))
    return min(1.0, 2 * tail / 2 ** n)


def caught(rows, arm):
    return [flags(r, arm)[0] for r in rows]


def plain_number(text):
    """The number without its unit, so '9.2' equals '$9.2 million'."""
    value = _num(str(text))
    return value / 1e6 if value is not None and value >= 1e5 else value


def show(label, rows):
    counts = "  ".join(f"{a}={sum(caught(rows, a)):>2}/{len(rows)}" for a in ARMS)
    p_ab = mcnemar(caught(rows, "A"), caught(rows, "B"))
    p_bc = mcnemar(caught(rows, "B"), caught(rows, "C"))
    print(f"  {label:<34}{counts}   p(A,B)={p_ab:.2g}  p(B,C)={p_bc:.2g}")


def main():
    total = 0
    for model in MODELS:
        rows = load(model)
        total += len(rows) * len(ARMS)
        names = [r for r in rows if r["stratum"] == "entity_swap"]
        sums = [r for r in rows if r["stratum"] == "numeric_composed"]
        clean = [r for r in rows if not r["perturbed"]]
        print(f"\n{model}: {len(rows)} claims")
        show("changed names, all", names)
        show("  spelling edits", [r for r in names if is_spelling_edit(r)])
        show("  different names", [r for r in names if not is_spelling_edit(r)])
        show("wrong arithmetic", sums)
        show("false alarms on true claims", clean)

        every_sum = [r for r in rows if r["predicate"].startswith(("net", "length"))
                     or "combined hardware" in r["predicate"]]
        right = sum(abs(plain_number(r["derived_b"]) - plain_number(r["gold_value"])) < 1e-6
                    for r in every_sum if plain_number(r["derived_b"]) is not None)
        real = sum(abs(plain_number(r["derived_b"]) - plain_number(r["asserted_value"])) > 1e-6
                   for r in sums if plain_number(r["derived_b"]) is not None)
        print(f"  B worked out the right number on {right}/{len(every_sum)} arithmetic claims")
        print(f"  B's number really differed from the claim on {real}/{len(sums)} wrong ones")
        alarms = [r for r in clean if flags(r, "B")[0]]
        units = sum(plain_number(r["derived_b"]) == plain_number(r["gold_value"]) for r in alarms)
        print(f"  B's false alarms: {len(alarms)}, of which {units} are only a missing unit")
    print(f"\nTotal model calls in this run: {total:,}")


if __name__ == "__main__":
    main()
