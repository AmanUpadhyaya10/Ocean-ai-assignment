# ForgeAI quality report - HR Policy Assistant

**Headline (held-out cases, never used by the optimizer):** 6/7 = 86% (95% CI 49%-97%); initial agent scored 5/7 = 71%. All cases: 91% (20/22).

## What still fails, and why

| Case | Type | Category | Diagnosis | Question | Agent answer (truncated) |
|---|---|---|---|---|---|
| mul-02 (dev) | multi_doc | **prompt_defect** | incomplete_answer | What is the policy for claiming expenses if a staff member has to work on a public holiday | If a staff member has to work on a public holiday, they receive a day off in lieu within 30 days. Accommodatio |
| mul-01 (holdout) | multi_doc | **prompt_defect** | incomplete_answer | How is reimbursement calculated for personal vehicle use during a business trip, and what  | For personal vehicle use during a business trip, reimbursement is calculated at USD 0.45 per kilometre, with a |

**Root-cause summary:** prompt_defect: 2.

- *prompt_defect* - model ignored format/completeness instructions; small models do this - a larger model or constrained decoding would help.

## Iterations

| Stage | Dev passed | Rate |
|---|---|---|
| 0: initial (strict_extractive) | 13/15 | 87% |
| 1: accepted | 14/15 | 93% |
| 2: rolled | 14/15 | 93% |

Loop ended: **no new applicable fixes (everything tried or failures need human input)**. Full per-fix log: `iteration_log.md`.

## Prompt tournament

| Candidate | Dev passed | Refusal acc | Prompt words | |
|---|---|---|---|---|
| helpful_concise | 13/15 | 80% | 265 |  |
| strict_extractive | 13/15 | 80% | 308 | **winner** |
| verify_then_answer | 13/15 | 80% | 325 |  |

Tie-break: 3 candidates tied on dev score and refusal accuracy; head-to-head pairwise judging (both orders) on disagreeing cases; pairwise wins {'helpful_concise': 0, 'strict_extractive': 2, 'verify_then_answer': 0}

## How far to trust the judge

- Calibration canaries (16 items): accuracy **100%** (gold 100%, padded-gold 100%, corrupted-rejected 100%, fabricated-rejected 100%).
- Verbosity-bias gap (gold vs padded): +0.00. Order-consistent pairwise verdicts: 1.0.
- Self-preference mitigated by a different judge model: **yes**.
- Length vs judged-correct correlation: r = 0.0 (n=14); near 0 is good.
- Contested cases (deterministic and LLM disagreed): 2.
- Agent confidence calibration: {'high': {'pass': 20, 'n': 22, 'acc': 0.91}}

## Retrieval quality (no LLM involved)

14 answerable-type cases. MRR 1.0; share of expected facts present in the top-k chunks: @1 92%, @3 100%, @5 100%; all facts in top-3: 100%. By type (recall@3): {'ambiguous': 1.0, 'answerable': 1.0, 'multi_doc': 1.0}. Cases retrieval missed: none.

Reading it: the agent is shown 4 chunks. If recall here is high but the pass rate is low, the model is the bottleneck; if recall is low, fix chunking/retrieval before touching prompts.

## Groundability

73% of required capabilities are supported. Unsupported (descoped to refusals): ['Offer guidance on payroll tax filing', 'Payroll Deductions', 'Payroll Tax Filing', 'Provide information on payroll deductions']. Partially supported: none.

## Tool audit

- `csv_lookup`: not attached - rejected: no non-empty CSV table in the knowledge folder
- `calculator`: not attached - rejected: LLM says not needed
- `open_meteo_weather`: not attached - rejected: LLM says not needed
- `current_date`: not attached - rejected: LLM says not needed

## Eval-set integrity

22 cases ({'adversarial': 3, 'ambiguous': 4, 'answerable': 8, 'multi_doc': 2, 'out_of_scope': 5}); split {'dev': 15, 'holdout': 7}. Candidate cases rejected by deterministic validation: {'fact_not_verbatim': 101, 'roundtrip_failed': 14, 'duplicate': 21, 'fact_snapped_to_source': 2, 'ambiguous_rewrite_failed->deterministic': 3, 'multi_rejected': 8, 'oos_answerable_by_docs': 5}.

## Limits of this evidence

- n is small: differences of one or two cases are noise (see CIs).
- Eval questions come from the same documents (and model family) as the agent's context - generated != independent. Human spot-checks of `eval_set.json` are still advisable.
- Citation ids were normalised/attached deterministically for 4% of answers (the runtime maps sloppy ids to really-retrieved chunks, or attaches the chunk that verifiably contains the answer's numbers and terms). Fabricated citations are never repaired.
- Numeric grounding is lexical: a correct derived number (e.g. a sum) not present in context is flagged unless the calculator tool produced it or the LLM judge confirms it.
- Dev scores after optimisation are optimistic by construction; trust the holdout column.

## Budget

213,700 tokens / 397 calls / 1946.2s (limits 800,000 tokens, 7200s). Models: agent `qwen2.5:3b-instruct`, judge `qwen2.5:3b-instruct`.
