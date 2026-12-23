# Iteration log

**Loop ended:** no new applicable fixes (everything tried or failures need human input)

## Iteration 1 - ROLLED BACK (net gain +0 < 1)

- Score (dev): 20 -> 20 passed (95% -> 95%); tokens spent: 30994
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 1, 'hallucination': 0, 'wrong_refusal': 0}
- Fixed: none; newly broken: none

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| patch-answering_style-0 | prompt_defect | 1 failure(s) of type 'incomplete_answer' - mock patch | mul-03 | `prompt_sections.answering_style`: 'State every figure and condition given in the context.' -> 'State every figure and condition given in the context. Include every figure and condition from the CONTEXT.' |

