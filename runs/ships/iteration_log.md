# Iteration log

**Loop ended:** no new applicable fixes (everything tried or failures need human input)

## Iteration 1 - ACCEPTED

- Score (dev): 15 -> 16 passed (75% -> 80%); tokens spent: 38947
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 2, 'hallucination': 2, 'wrong_refusal': 1}
- Fixed: ['ans-10']; newly broken: none

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| gate0.035 | wrong_refusal | min_coverage retuned to 0.035 - the value that best separates refusal-worthy from answerable DEV questions by retrieval coverage | ans-01, mul-04, ans-10 | `retrieval.min_coverage`: '0.0' -> '0.035' |
| temp0 | hallucination | remove sampling noise from a grounded agent | ans-01, mul-04 | `model.temperature`: '0.1' -> '0.0' |
| patch-grounding_rules-0 | hallucination | 2 failure(s) of type 'ungrounded_content' | ans-01, mul-04 | `prompt_sections.grounding_rules`: 'The assistant provides information based on the provided documents and' -> 'The assistant provides information based on the provided documents and brief. It does not provide information ' |
| patch-refusal_policy-0 | wrong_refusal | 1 failure(s) of type 'refused_answerable' - Added a rationale for when the assistant can provide answers directly from provided documents. | ans-10 | `prompt_sections.refusal_policy`: 'The assistant refuses to provide information on Legal advice, Medical ' -> '"The assistant refuses to provide information on Legal advice, Medical advice, Financial advice, or anything o' |
| patch-answering_style-0 | prompt_defect | 1 failure(s) of type 'incomplete_answer' - added a new condition for incomplete answers and restructured the text for clarity | mul-02 | `prompt_sections.answering_style`: 'The assistant provides answers based on the must_answer topics. If a q' -> '"The assistant provides answers based on the must_answer topics. If a question is not on a must_answer topic, ' |
| patch-output_format-0 | prompt_defect | 1 failure(s) of type 'contract_violation' - Added rationale to explain the importance of keeping the JSON structure and content as specified. | mul-03 | `prompt_sections.output_format`: 'Reply with ONLY one JSON object, nothing before or after it:\n{"answer"' -> '"Reply with ONLY one JSON object, nothing before or after it:\n{\n"answer": string, \n"sources": [the ids copied ' |

## Iteration 2 - ROLLED BACK (net gain +0 < 1)

- Score (dev): 16 -> 16 passed (80% -> 80%); tokens spent: 42280
- Failures by category: {'retrieval_miss': 0, 'prompt_defect': 4, 'hallucination': 0, 'wrong_refusal': 0}
- Fixed: ['ans-01']; newly broken: ['ans-10']

| Fix | Category | Why | Addresses | Change |
|---|---|---|---|---|
| patch-answering_style-1 | prompt_defect | 1 failure(s) of type 'incomplete_answer' | ans-01 | `prompt_sections.answering_style`: '"The assistant provides answers based on the must_answer topics. If a ' -> '"The assistant provides answers based on the must_answer topics. If a question is not on a must_answer topic, ' |

Rejected by validation: ['patch-output_format-1']

