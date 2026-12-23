# Scorecard

| Stage | Split | Pass | Rate | 95% CI | Answerable | Refusal | Grounded | Contested |
|---|---|---|---|---|---|---|---|---|
| 0: initial (strict_extractive) | dev | 13/15 | 87% | 62%-96% | 90% | 80% | 100% | 1 |
| 1: accepted | dev | 14/15 | 93% | 70%-99% | 90% | 100% | 100% | 1 |
| 2: rolled | dev | 14/15 | 93% | 70%-99% | 90% | 100% | 100% | 1 |
| initial | holdout | 5/7 | 71% | 36%-92% | 50% | 100% | 100% | 2 |
| final | holdout | 6/7 | 86% | 49%-97% | 75% | 100% | 100% | 1 |
| final | all | 20/22 | 91% | 72%-98% | 86% | 100% | 100% | 2 |

_Dev = cases the optimizer was allowed to learn from. Holdout = never used for diagnosis; it is the number to believe._
