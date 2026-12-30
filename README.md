# Derive, Don't Judge

**Asking an AI "is this claim true?" can miss wrong math. Asking it to work out the answer first catches it.**

![Share of made-up claims caught, by question type, for two Gemini models](images/results.png)

A company's report says it earned $5.5 million from hardware and $5.1 million from services. A summary claims the total was **$10.4 million**. The real total is $10.6 million.

I gave the same small AI model the report in two ways:

| Question | Answer |
|---|---|
| "Is this claim true?" | Supported. **It missed the error.** |
| "What was the total?" | 10.6 million. **Simple code compares the two numbers and flags the claim.** |

Same model, same text. Only the question changed.

## Main result

On wrong arithmetic (sums, differences and lengths of time), errors caught:

| Model | Judge | Derive |
|---|---|---|
| Gemini 2.5 Flash-Lite | 11 of 56 (**20%**) | 55 of 56 (**98%**) |
| Gemini 2.5 Flash | 50 of 56 (89%) | 55 of 56 (98%) |

The gain is very large on the smaller model. On the bigger one the difference is small enough to be chance (p = 0.12).

**What it means in practice:** if you use a small, cheap model to check facts, do not ask it to approve a claim. Ask it for the value, then compare with code.

## What did not hold up

My main test, fixed before the run, was about **changed names**, not arithmetic. It passed on both models:

| Model | Judge | Derive | p (Fisher) |
|---|---|---|---|
| Gemini 2.5 Flash-Lite | 67% | 96% | 0.0002 |
| Gemini 2.5 Flash | 60% | 81% | 0.031 |

Later I split those 52 name changes into two kinds, and the story changed:

| Kind of change | Example | Flash-Lite (judge / derive) | Flash (judge / derive) |
|---|---|---|---|
| Different name (34) | Boise, Idaho → Austin, Texas | 33 / 34 | 31 / 29 |
| Spelling edit (18) | Officer → Officerr | 2 / 16 | 0 / 13 |

Almost all of the gain came from one-letter spelling edits. When the name was really different, judging worked just as well. Many people would also call "Officerr" a typo, not a false claim. So I do not claim that deriving is better at catching wrong names.

I also started with a different idea: that **hiding** the claim from the checker was what helped. I tested that with a third setup (C), where the model derives the value but can still see the claim. On arithmetic, it did about as well as hiding it (56 of 56 and 53 of 56). The question mattered, not the hiding.

## How the test worked

1. A script writes short fictional company reports and biographies, with extra numbers to distract the model.
2. About half of the claims are changed to be wrong.
3. Each claim goes to the model three ways: **A** judge, **B** derive without seeing the claim, **C** derive while seeing it.
4. Code compares the derived value with the claim. No AI decides whether they match.

There are 280 claims per model, 2 models and 3 setups: **1,680 model calls**. An earlier pilot used 560 more. Its result turned out to be partly a scoring mistake, which is why I wrote the plan down before this run. The pilot is in [`pilot/`](pilot/).

The plan is in [PREREG.md](PREREG.md). I wrote it before the run, but did not register it with an outside service.

## Limits

- Two models, both from Google.
- All text is fictional and made from templates. Real documents are messier.
- The arithmetic result was a planned secondary measure, not the main test. The spelling split came after I saw the data.
- Deriving had more false alarms on Flash-Lite: 8 of 133 true claims, against 3 for judging. Six of the 8 were only a missing unit ("9.2" instead of "$9.2 million").
- The claims come in groups that share the same text, so the p-values are somewhat optimistic.
- This is a small independent study. It has not been peer reviewed.

## Check it yourself

Every model answer is saved in `v2_runs/`, so you do not need an API key. Python 3.10 or newer, no packages needed.

```sh
python srp_pilot_v2.py --live   # rebuilds v2_report.md from the saved answers
python analysis.py              # the spelling split, paired tests and unit check
python make_chart.py            # redraws the chart (needs matplotlib)
```

The first command only calls the API for saved files that are missing. To run it all again, set `GEMINI_API_KEY` and move `v2_runs/` out of the way.

| File | What it is |
|---|---|
| `PREREG.md` | The plan, written before the run |
| `srp_pilot_v2.py` | Test generator, prompts, comparison code and statistics |
| `v2_runs/` | All 560 rows of saved answers (3 per row) |
| `v2_report.md` | The original report |
| `analysis.py` | The later checks described above |
| `pilot/` | The first pilot and its corrected scoring |

"SRP" in the file names is the project's working title, Sealed Re-derivation Protocol.

## Related work

Checking facts by asking questions is not new. [QAGS](https://arxiv.org/abs/2004.04228) and [QuestEval](https://arxiv.org/abs/2103.12693) compare answers to questions, and [Chain-of-Verification](https://arxiv.org/abs/2309.11495) has a model answer its own checking questions. This study looks at one narrower point: with the model and text kept the same, does the gain come from the type of question or from hiding the claim?

## Author

Lakshya Malik · [lakshyamalik.com](https://lakshyamalik.com) · [LinkedIn](https://www.linkedin.com/in/lakshya-malik-37426627a)

[PolyForm Noncommercial License 1.0.0](LICENSE.md)
