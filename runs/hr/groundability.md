# Groundability report

**Score:** 73% of required capabilities supported  |  **Verdict:** GAPS FOUND - requester decision needed

| Capability | Verdict | Tool-served | Best coverage | Evidence | Notes |
|---|---|---|---|---|---|
| Answer HR policy questions about annual and sick leave | **supported** | - | 1.0 | leave_policy.md#0, leave_policy.md#1 |  |
| Provide advice on the code of conduct | **supported** | - | 1.0 | code_of_conduct.md#0, code_of_conduct.md#1 |  |
| Advise on travel expense rules | **supported** | - | 1.0 | travel_and_expenses.md#0, travel_and_expenses.md#1 |  |
| Escalate questions that exceed its capabilities | **supported** | - | 0.0 | - | behavioural requirement (handled by the prompt/refusal policy), not a document fact |
| Annual Leave | **supported** | - | 1.0 | leave_policy.md#0, leave_policy.md#1 | near-verbatim quote snapped to the exact sentence in the document |
| Sick Leave | **supported** | - | 1.0 | leave_policy.md#0, leave_policy.md#1 |  |
| Parental Leave | **supported** | - | 1.0 | leave_policy.md#1, leave_policy.md#0 | near-verbatim quote snapped to the exact sentence in the document |
| Compassionate Leave | **supported** | - | 1.0 | leave_policy.md#1, leave_policy.md#0 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (1.00); model verdict was unreliable |
| Public Holidays | **supported** | - | 1.0 | leave_policy.md#1 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (1.00); model verdict was unreliable |
| Code of Conduct | **supported** | - | 1.0 | code_of_conduct.md#0, code_of_conduct.md#1 |  |
| Travel Expense Rules | **supported** | - | 1.0 | travel_and_expenses.md#0, travel_and_expenses.md#1 |  |
| Offer guidance on payroll tax filing | **unsupported** | - | 0.0 | - | Preserved from the initial groundability check |
| Provide information on payroll deductions | **unsupported** | - | 0.0 | - | Preserved from the initial groundability check |
| Payroll Tax Filing | **unsupported** | - | 0.0 | - | Preserved from the initial groundability check |
| Payroll Deductions | **unsupported** | - | 0.0 | - | Preserved from the initial groundability check |

## Flagged gaps (descoped into must-refuse)
- Offer guidance on payroll tax filing
- Payroll Deductions
- Payroll Tax Filing
- Provide information on payroll deductions

The factory will NOT generate an agent that answers these; add documents or change the brief.
