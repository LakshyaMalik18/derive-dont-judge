# SRP Pilot Report — Anchoring Delta (LIVE)

## gemini-2.5-flash-lite  (5 seeds)

- Fabrication recall — Track A (discriminative): 100.0% (min 100.0%, max 100.0%)
- Fabrication recall — Track B (SRP sealed):     100.0% (min 100.0%, max 100.0%)
- False-flag rate on clean — A: 0.0% (min 0.0%, max 0.0%) | B: 1.2% (min 0.0%, max 6.2%)
- **ANCHORING DELTA (B − A): 0.0% (min 0.0%, max 0.0%)**

| perturbation stratum | n (pooled) | A recall | B recall |
|---|---|---|---|
| entity_swap | 16 | 100.0% | 100.0% |
| numeric_gross | 18 | 100.0% | 100.0% |
| numeric_moderate | 13 | 100.0% | 100.0% |
| numeric_subtle | 16 | 100.0% | 100.0% |

## gemini-2.5-flash  (5 seeds)

- Fabrication recall — Track A (discriminative): 88.7% (min 81.2%, max 100.0%)
- Fabrication recall — Track B (SRP sealed):     100.0% (min 100.0%, max 100.0%)
- False-flag rate on clean — A: 0.0% (min 0.0%, max 0.0%) | B: 28.2% (min 15.4%, max 43.8%)
- **ANCHORING DELTA (B − A): 11.3% (min 0.0%, max 18.8%)**

| perturbation stratum | n (pooled) | A recall | B recall |
|---|---|---|---|
| entity_swap | 16 | 62.5% | 100.0% |
| numeric_gross | 18 | 100.0% | 100.0% |
| numeric_moderate | 13 | 92.3% | 100.0% |
| numeric_subtle | 16 | 93.8% | 100.0% |
