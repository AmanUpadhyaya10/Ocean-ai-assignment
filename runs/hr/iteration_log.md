# Iteration log

**Loop ended:** no new applicable fixes (everything tried or failures need human input)

## Iteration 1 - ACCEPTED

- Score (dev): 13 -> 14 passed (87% -> 93%); tokens spent: 16875
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 1, 'hallucination': 1, 'wrong_refusal': 0}
- Fixed: ['out-04']; newly broken: none

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| gate0.219 | hallucination | min_coverage retuned to 0.219 - the value that best separates refusal-worthy from answerable DEV questions by retrieval coverage | out-04 | `retrieval.min_coverage`: '0.0' -> '0.219' |
| temp0 | hallucination | remove sampling noise from a grounded agent | out-04 | `model.temperature`: '0.1' -> '0.0' |
| patch-output_format-0 | prompt_defect | 1 failure(s) of type 'contract_violation' - Added guidance on keeping answer under 150 words and citing passages correctly. | mul-02 | `prompt_sections.output_format`: 'Reply with ONLY one JSON object, nothing before or after it:\n{"answer"' -> '"Reply with ONLY one JSON object, nothing before or after it:\n{\n"answer": string, \n"sources": [the ids copied ' |
| patch-refusal_policy-0 | hallucination | 1 failure(s) of type 'answered_out_of_scope' - added a condition for other questions to avoid answering out of scope | out-04 | `prompt_sections.refusal_policy`: 'When a question is about Legal Advice, Medical Advice, Financial Advic' -> 'When a question is about Legal Advice, Medical Advice, Financial Advice, Payroll Tax Filing, or Payroll Deduct' |

## Iteration 2 - ROLLED BACK (net gain +0 < 1)

- Score (dev): 14 -> 14 passed (93% -> 93%); tokens spent: 16434
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 1, 'hallucination': 0, 'wrong_refusal': 0}
- Fixed: none; newly broken: none

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| patch-answering_style-1 | prompt_defect | 1 failure(s) of type 'incomplete_answer' - added a sentence to handle incomplete answers | mul-02 | `prompt_sections.answering_style`: 'The assistant should provide answers in a structured format, stating a' -> '"The assistant should provide answers in a structured format, stating all figures, conditions, and exceptions ' |

