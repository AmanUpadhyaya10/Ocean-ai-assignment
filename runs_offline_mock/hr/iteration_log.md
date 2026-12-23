# Iteration log

**Loop ended:** no new applicable fixes (everything tried or failures need human input)

## Iteration 1 - ROLLED BACK (net gain +0 < 1)

- Score (dev): 18 -> 18 passed (86% -> 86%); tokens spent: 26719
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 2, 'hallucination': 0, 'wrong_refusal': 1}
- Fixed: none; newly broken: none

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| gate0.265 | wrong_refusal | min_coverage retuned to 0.265 - the value that best separates refusal-worthy from answerable DEV questions by retrieval coverage | mul-01 | `retrieval.min_coverage`: '0.0' -> '0.265' |
| patch-refusal_policy-0 | wrong_refusal | 1 failure(s) of type 'refused_answerable' - mock patch | mul-01 | `prompt_sections.refusal_policy`: 'Decline anything outside the documents and tell the user what you can ' -> 'Decline anything outside the documents and tell the user what you can help with. If the CONTEXT does not conta' |
| patch-answering_style-0 | prompt_defect | 2 failure(s) of type 'incomplete_answer' - mock patch | mul-02, mul-03 | `prompt_sections.answering_style`: 'State every figure and condition given in the context.' -> 'State every figure and condition given in the context. Include every figure and condition from the CONTEXT.' |

