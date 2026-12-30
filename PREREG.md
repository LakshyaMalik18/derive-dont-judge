# PRE-REGISTRATION — SRP Pilot v2 (Confirmatory)

Frozen BEFORE any live API call. No analysis change, comparator change,
prompt change, or added runs after data collection begins. The paper
reports these endpoints regardless of direction.

## Design

Three arms, identical model, per-claim isolated calls:
- **Arm A (discriminative, symmetric):** sees claim + span; verdict
  SUPPORTED / UNSUPPORTED / CANNOT_DETERMINE.
- **Arm B (SRP sealed):** value-masked query + span; best-effort
  derivation; UNDERIVABLE only if the span offers no basis.
- **Arm C (generative, unblinded):** identical to B, except the
  asserted value is visible in the prompt. B vs C isolates blinding;
  A vs C isolates task framing (judge vs derive).

Dataset: programmatically generated multi-sentence spans (financial +
biographical templates) with distractor figures; claims include
verbatim values, composed values (sums/differences not stated verbatim),
dates, and a deliberately large entity near-miss stratum. Perturbation
rate 0.5. Models: gemini-2.5-flash-lite, gemini-2.5-flash.
Seeds: 42, 7, 13, 99, 2026 (fresh generated items per seed).

## Scoring (frozen)

Comparator: match_v3 semantics (token-sequence matching, typed
date/numeric normalization, 0.5% numeric tolerance). Flags per arm are
split by cause:
- **committed catch** — A: UNSUPPORTED; B/C: derived value mismatches
  asserted (per comparator).
- **abstain catch** — A: CANNOT_DETERMINE; B/C: UNDERIVABLE.
Clean-claim false flags split identically.

## Endpoints

- **PRIMARY:** pooled entity-stratum committed-catch recall, Arm B vs
  Arm A. Test: two-sided Fisher exact on the 2x2 (caught/missed).
  Success criterion: B > A with p < 0.05.
- **SECONDARY (reported, no success claim):** committed-catch recall
  per stratum for all arm pairs (A/B, B/C, A/C) with Fisher p-values;
  abstention rates per arm on perturbed and clean claims; clean-claim
  committed false-flag rates; bootstrap 95% CIs (percentile, 5000
  resamples over claims) for all recall differences.
- **MECHANISM CHECK:** entity-stratum committed recall B vs C. If B > C
  (p < 0.05), the effect is attributable to blinding; if B ≈ C > A,
  it is attributable to generative task framing.

## Decision rule

- Primary succeeds → entity-anchoring finding is confirmed at pilot
  scale; paper proceeds as stratum-specific analysis with the B-vs-C
  mechanism attribution.
- Primary fails → the entity signal from pilot v1 is reported as not
  replicating; paper proceeds as a negative/analysis result or is
  shelved. No further reruns to "find" the effect on this design.

Deviations from this document, if any become unavoidable (e.g., API
model unavailability), are logged in DEVIATIONS.md with justification
and disclosed in the paper.
