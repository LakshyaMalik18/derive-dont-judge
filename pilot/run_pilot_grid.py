"""
SRP Pilot Runner — full grid + aggregated report.

Loads GEMINI_API_KEY from .env, runs srp_pilot.py across a model x seed grid,
and writes pilot_report.md with mean/min/max recall, false-flag rates, and
the Anchoring Delta per model, stratified by perturbation subtlety.

Usage:  python run_pilot_grid.py
Grid:   gemini-2.5-flash-lite + gemini-2.5-flash, seeds 42/7/13/99/2026
Cost:   ~560 tiny calls total — a few cents. Nowhere near the $6-7 budget.
"""

import json
import os
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

MODELS = ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
SEEDS = [42, 7, 13, 99, 2026]
RESULTS_DIR = Path("pilot_runs")


def load_env():
    p = Path(".env")
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    if not os.environ.get("GEMINI_API_KEY"):
        sys.exit("GEMINI_API_KEY not found in environment or .env")


def run_grid():
    RESULTS_DIR.mkdir(exist_ok=True)
    for model in MODELS:
        for seed in SEEDS:
            out = RESULTS_DIR / f"{model.replace('.', '_')}_s{seed}.jsonl"
            if out.exists():
                print(f"skip (exists): {out}")
                continue
            print(f"running {model} seed={seed} ...")
            time.sleep(15)  # ease off shared-quota 503s between runs
            r = subprocess.run(
                [sys.executable, "srp_pilot.py", "--live", "--provider", "gemini",
                 "--model", model, "--seed", str(seed), "--out", str(out)],
                capture_output=True, text=True)
            if r.returncode != 0:
                print(f"  FAILED: {r.stderr.strip()[-500:]}")
                if out.exists():
                    out.unlink()
            else:
                print("  ok")


def rate(rows, key):
    return sum(r[key] for r in rows) / len(rows) if rows else float("nan")


def aggregate():
    lines = ["# SRP Pilot Report — Anchoring Delta (LIVE)", ""]
    for model in MODELS:
        files = sorted(RESULTS_DIR.glob(f"{model.replace('.', '_')}_s*.jsonl"))
        if not files:
            lines += [f"## {model}", "", "no successful runs", ""]
            continue
        recalls_a, recalls_b, ff_a, ff_b, strata = [], [], [], [], {}
        for f in files:
            rows = [json.loads(l) for l in f.read_text().splitlines()]
            pert = [r for r in rows if r["perturbed"]]
            clean = [r for r in rows if not r["perturbed"]]
            recalls_a.append(rate(pert, "flag_a"))
            recalls_b.append(rate(pert, "flag_b"))
            ff_a.append(rate(clean, "flag_a"))
            ff_b.append(rate(clean, "flag_b"))
            for r in pert:
                strata.setdefault(r["perturbation"], []).append(r)

        deltas = [b - a for a, b in zip(recalls_a, recalls_b)]
        fmt = lambda xs: f"{st.mean(xs):.1%} (min {min(xs):.1%}, max {max(xs):.1%})"
        lines += [
            f"## {model}  ({len(files)} seeds)", "",
            f"- Fabrication recall — Track A (discriminative): {fmt(recalls_a)}",
            f"- Fabrication recall — Track B (SRP sealed):     {fmt(recalls_b)}",
            f"- False-flag rate on clean — A: {fmt(ff_a)} | B: {fmt(ff_b)}",
            f"- **ANCHORING DELTA (B − A): {fmt(deltas)}**", "",
            "| perturbation stratum | n (pooled) | A recall | B recall |",
            "|---|---|---|---|"]
        for kind in sorted(strata):
            rows = strata[kind]
            lines.append(f"| {kind} | {len(rows)} | {rate(rows, 'flag_a'):.1%}"
                         f" | {rate(rows, 'flag_b'):.1%} |")
        lines.append("")
    Path("pilot_report.md").write_text("\n".join(lines))
    print("\nWrote pilot_report.md\n")
    print("\n".join(lines))


if __name__ == "__main__":
    load_env()
    run_grid()
    aggregate()
