# Scorecard

| Stage | Split | Pass | Rate | 95% CI | Answerable | Refusal | Grounded | Contested |
|---|---|---|---|---|---|---|---|---|
| 0: initial (strict_extractive) | dev | 15/20 | 75% | 53%-89% | 67% | 100% | 80% | 4 |
| 1: accepted | dev | 16/20 | 80% | 58%-92% | 73% | 100% | 80% | 6 |
| 2: rolled | dev | 16/20 | 80% | 58%-92% | 73% | 100% | 87% | 5 |
| initial | holdout | 5/9 | 56% | 27%-81% | 67% | 33% | 83% | 1 |
| final | holdout | 6/9 | 67% | 35%-88% | 67% | 67% | 100% | 1 |
| final | all | 22/29 | 76% | 58%-88% | 71% | 88% | 86% | 7 |

_Dev = cases the optimizer was allowed to learn from. Holdout = never used for diagnosis; it is the number to believe._
