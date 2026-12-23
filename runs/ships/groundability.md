# Groundability report

**Score:** 92% of required capabilities supported  |  **Verdict:** GAPS FOUND - requester decision needed

| Capability | Verdict | Tool-served | Best coverage | Evidence | Notes |
|---|---|---|---|---|---|
| Find spare parts in the catalogue | **unsupported** | csv_lookup | 0.01 | supplier_terms_helix.pdf#0, catalogue.csv#5 | verifier's quote not found in evidence -> downgraded; supported by the CSV table via csv_lookup (a topic word occurs in the table) |
| Compare supplier lead times, payment terms, and warranty | **supported** | - | 0.64 | supplier_terms_nordpump_pacific.pdf#0, supplier_terms_helix.pdf#0 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (0.64); model verdict was unreliable |
| Calculate order totals including volume discounts and freight | **supported** | - | 0.49 | supplier_terms_helix.pdf#0, supplier_terms_nordpump_pacific.pdf#0 |  |
| Forecast delivery risk from weather at the destination port | **partial** | open_meteo_weather | 0.27 | procurement_policy.md#1, supplier_terms_helix.pdf#0 | weak lexical coverage (0.27) -> downgraded to partial |
| Explain the company approval limits | **supported** | - | 1.0 | procurement_policy.md#0, catalogue.csv#7 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (1.00); model verdict was unreliable |
| Handle parts from multiple suppliers | **unsupported** | calculator | 0.02 | catalogue.csv#5, catalogue.csv#6 | verifier's quote not found in evidence -> downgraded |
| Prioritize parts based on specific industries or vessel types | **unsupported** | csv_lookup | 0.01 | catalogue.csv#5, catalogue.csv#6 | verifier's quote not found in evidence -> downgraded; supported by the CSV table via csv_lookup (a topic word occurs in the table) |
| Approval Limits | **supported** | - | 1.0 | procurement_policy.md#0, catalogue.csv#7 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (1.00); model verdict was unreliable |
| Supplier Selection | **supported** | - | 1.0 | procurement_policy.md#0, procurement_policy.md#1 |  |
| Urgent and AOG Orders | **supported** | - | 1.0 | procurement_policy.md#1, supplier_terms_helix.pdf#0 | verifier's quote not found in evidence -> downgraded; verified by deterministic lexical coverage (1.00); model verdict was unreliable |
| Receiving and Claims | **supported** | - | 1.0 | procurement_policy.md#1 | near-verbatim quote snapped to the exact sentence in the document |
| Communicate in a preferred tone | **unsupported** | - | 0.0 | - | Preserved from the initial groundability check |

## Flagged gaps (descoped into must-refuse)
- Communicate in a preferred tone

The factory will NOT generate an agent that answers these; add documents or change the brief.
