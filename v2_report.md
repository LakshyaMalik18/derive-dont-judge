# SRP Pilot v2 Report

mode: LIVE
endpoints per PREREG.md

## gemini-2_5-flash — 280 claims (147 perturbed, 133 clean)

**PRIMARY — entity_swap committed recall (n=52):**
A=59.6%  B=80.8%  diff=+21.2% [95% CI +3.8%, +38.5%]  Fisher p=0.0312
Pre-registered success (B>A, p<0.05): MET

| stratum | n | A commit | B commit | C commit | A abst | B abst | C abst | p(A,B) | p(B,C) |
|---|---|---|---|---|---|---|---|---|---|
| date_adjacent | 25 | 100% | 100% | 100% | 0% | 0% | 0% | 1.000 | 1.000 |
| entity_swap | 52 | 60% | 81% | 69% | 23% | 15% | 27% | 0.031 | 0.257 |
| numeric_composed | 56 | 89% | 98% | 95% | 4% | 0% | 5% | 0.113 | 0.618 |
| numeric_verbatim | 14 | 100% | 100% | 100% | 0% | 0% | 0% | 1.000 | 1.000 |

| clean claims | committed FF | abstain rate |
|---|---|---|
| Arm A | 0.0% | 7.5% |
| Arm B | 0.0% | 8.3% |
| Arm C | 0.0% | 13.5% |

## gemini-2_5-flash-lite — 280 claims (147 perturbed, 133 clean)

**PRIMARY — entity_swap committed recall (n=52):**
A=67.3%  B=96.2%  diff=+28.8% [95% CI +15.4%, +42.3%]  Fisher p=0.0002
Pre-registered success (B>A, p<0.05): MET

| stratum | n | A commit | B commit | C commit | A abst | B abst | C abst | p(A,B) | p(B,C) |
|---|---|---|---|---|---|---|---|---|---|
| date_adjacent | 25 | 100% | 100% | 100% | 0% | 0% | 0% | 1.000 | 1.000 |
| entity_swap | 52 | 67% | 96% | 96% | 0% | 0% | 0% | 0.000 | 1.000 |
| numeric_composed | 56 | 20% | 98% | 100% | 0% | 0% | 0% | 0.000 | 1.000 |
| numeric_verbatim | 14 | 100% | 100% | 100% | 0% | 0% | 0% | 1.000 | 1.000 |

| clean claims | committed FF | abstain rate |
|---|---|---|
| Arm A | 2.3% | 0.0% |
| Arm B | 6.0% | 0.0% |
| Arm C | 5.3% | 0.0% |
