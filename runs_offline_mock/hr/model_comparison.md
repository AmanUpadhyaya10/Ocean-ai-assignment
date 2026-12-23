# Model comparison on `runs_offline_mock/hr`

Same agent definition, same 8 frozen cases (split: all), deterministic scoring. Only the model differs.

| Model | Passed | Pass rate (95% CI) | Answerable | Refusal | Contract | Citation | Avg s/case | Tokens |
|---|---|---|---|---|---|---|---|---|
| mock | 8/8 | 100% (68%-100%) | 100% | 100% | 100% | 100% | 0.0 | 5972 |

Caveat: with this few cases, differences of one or two cases are noise; compare the confidence intervals, not the point estimates.
