# Regression report

Old eval set (30 cases) vs changed documents in `/mnt/data/forgeai_changed_hr_docs`.

**Before:** 26/30  **After:** 25/30

**Status counts:** {'stable-pass': 25, 'STALE-EVAL': 1, 'still-failing': 4}

| Case | Type | Status | Why | Question |
|---|---|---|---|---|
| ans-06 | answerable | **STALE-EVAL** | facts no longer in documents: ['24'] (answer legitimately changed) | What does the policy say about meridian maritime services shore staff receive wo |
| mul-01 | multi_doc | **still-failing** |  | What does the policy say about the hotel limit is usd per night and also sick da |
| mul-02 | multi_doc | **still-failing** |  | What does the policy say about overtime must be approved in advance and and also |
| mul-03 | multi_doc | **still-failing** |  | What does the policy say about employees receive paid days of compassionate leav |
| mul-04 | multi_doc | **still-failing** |  | What does the policy say about employee falls ill during a business trip and als |

## Groundability against the new documents
Supported: 100%. Newly unsupported capabilities: none

