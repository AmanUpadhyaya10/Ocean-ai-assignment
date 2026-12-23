# ForgeAI quality report - I need an assistant that answers HR

**Headline (held-out cases, never used by the optimizer):** 8/9 = 89% (95% CI 56%-98%); initial agent scored 8/9 = 89%. All cases: 87% (26/30).

## What still fails, and why

| Case | Type | Category | Diagnosis | Question | Agent answer (truncated) |
|---|---|---|---|---|---|
| mul-01 (dev) | multi_doc | **wrong_refusal** | refused_answerable | What does the policy say about the hotel limit is usd per night and also sick days beyond  | I can't find that in the documents I have, so I won't guess. |
| mul-02 (dev) | multi_doc | **prompt_defect** | incomplete_answer | What does the policy say about overtime must be approved in advance and and also sick days | Sick days beyond the first 10 are paid at 50% of salary for up to 60 further days. Employees receive 10 days o |
| mul-03 (dev) | multi_doc | **prompt_defect** | incomplete_answer | What does the policy say about employees receive paid days of compassionate leave and also | Employees receive 5 paid days of compassionate leave on the death of a spouse, child, parent or sibling. Emplo |
| mul-04 (holdout) | multi_doc | **wrong_refusal** | refused_answerable | What does the policy say about employee falls ill during a business trip and also sick day | I can't find that in the documents I have, so I won't guess. |

**Root-cause summary:** wrong_refusal: 2, prompt_defect: 2.

- *wrong_refusal* - the coverage gate or refusal policy is too cautious for some in-scope phrasing.
- *prompt_defect* - model ignored format/completeness instructions; small models do this - a larger model or constrained decoding would help.

## Iterations

| Stage | Dev passed | Rate |
|---|---|---|
| 0: initial (strict_extractive) | 18/21 | 86% |
| 1: rolled | 18/21 | 86% |

Loop ended: **no new applicable fixes (everything tried or failures need human input)**. Full per-fix log: `iteration_log.md`.

## Prompt tournament

| Candidate | Dev passed | Refusal acc | Prompt words | |
|---|---|---|---|---|
| strict_extractive | 18/21 | 100% | 181 | **winner** |
| helpful_concise | 18/21 | 100% | 183 |  |
| verify_then_answer | 18/21 | 100% | 183 |  |

Tie-break: 3 candidates tied on dev score and refusal accuracy; head-to-head pairwise judging (both orders) on disagreeing cases; pairwise wins {'strict_extractive': 0, 'helpful_concise': 0, 'verify_then_answer': 0}

## How far to trust the judge

- Calibration canaries (16 items): accuracy **100%** (gold 100%, padded-gold 100%, corrupted-rejected 100%, fabricated-rejected 100%).
- Verbosity-bias gap (gold vs padded): +0.00. Order-consistent pairwise verdicts: 1.0.
- Self-preference mitigated by a different judge model: **NO - same model judges itself; deterministic checks carry the verdict**.
- Length vs judged-correct correlation: r = 0.18 (n=20); near 0 is good.
- Contested cases (deterministic and LLM disagreed): 0.
- Agent confidence calibration: {'high': {'pass': 8, 'n': 10, 'acc': 0.8}, 'medium': {'pass': 18, 'n': 20, 'acc': 0.9}}

## Groundability

75% of required capabilities are supported. Unsupported (descoped to refusals): ['advise staff on payroll tax filing and deductions']. Partially supported: none.

## Tool audit

- `csv_lookup`: not attached - rejected: no non-empty CSV table in the knowledge folder
- `calculator`: not attached - rejected: LLM says not needed
- `open_meteo_weather`: not attached - rejected: LLM says not needed
- `current_date`: not attached - rejected: LLM says not needed

## Eval-set integrity

30 cases ({'adversarial': 3, 'ambiguous': 4, 'answerable': 14, 'multi_doc': 4, 'out_of_scope': 5}); split {'holdout': 9, 'dev': 21}. Candidate cases rejected by deterministic validation: none.

## Limits of this evidence

- n is small: differences of one or two cases are noise (see CIs).
- Eval questions come from the same documents (and model family) as the agent's context - generated != independent. Human spot-checks of `eval_set.json` are still advisable.
- Numeric grounding is lexical: a correct derived number (e.g. a sum) not present in context is flagged unless the calculator tool produced it or the LLM judge confirms it.
- Dev scores after optimisation are optimistic by construction; trust the holdout column.

## Budget

169,805 estimated character-based tokens (mock backend) / 262 calls / 0.1s (limits 800,000 tokens, 7200s). Models: agent `mock`, judge `mock`.
