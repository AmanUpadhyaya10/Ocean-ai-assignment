# Groundability report

**Score:** 60% of required capabilities supported  |  **Verdict:** OK WITH PARTIAL COVERAGE

| Capability | Verdict | Tool-served | Best coverage | Evidence | Notes |
|---|---|---|---|---|---|
| compares supplier lead times | **partial** | - | 0.02 | catalogue.csv#5, catalogue.csv#6 | terms not found in excerpts |
| payment terms and warranty | **supported** | - | 1.0 | supplier_terms_nordpump_pacific.pdf#0, supplier_terms_helix.pdf#0 |  |
| calculates order totals including volume discounts and freight | **unsupported** | calculator | 0.39 | supplier_terms_helix.pdf#0, supplier_terms_nordpump_pacific.pdf#0 | terms not found in excerpts |
| forecast delivery risk from the weather at the destination port | **unsupported** | open_meteo_weather | 0.22 | procurement_policy.md#1, supplier_terms_helix.pdf#0 | terms not found in excerpts |
| explain the company approval limits | **partial** | - | 0.36 | procurement_policy.md#0, catalogue.csv#7 | terms not found in excerpts |

## Partially supported capabilities
- compares supplier lead times: answer only the details explicitly present in the documents; refuse missing details.
- explain the company approval limits: answer only the details explicitly present in the documents; refuse missing details.
