# ForgeAI Engineering Audit and Patch Notes

**Audit date:** 18 December 2026  
**Scope:** Source inspection of the supplied ZIP and assignment PDF; offline execution and regression testing of the patched project.  
**Important:** No live Ollama or remote-model run was performed in this environment. The committed `runs_offline_mock/` artifacts are explicitly mock-backend evidence, not real-model quality evidence.

## Changes applied

1. **Execution and release gates**
   - `run_demos.sh` now explicitly selects the Ollama backend for demo builds, baseline comparison and regression.
   - The generic CLI chat command in the README explicitly selects Ollama.
   - Factory builds reject fewer than 20 requested evaluation cases and reject optimizer limits above three iterations.
   - Factory builds stop if the generated evaluation set has fewer than 20 validated cases or lacks answerable, out-of-scope, ambiguous or multi-document cases.
   - Empty prompt tournaments now fail with a clear message instead of indexing an empty candidate list.

2. **Groundability and tool policy**
   - Approved requirements are rechecked against the knowledge folder at the build boundary.
   - Groundability checks include both required capabilities and must-answer topics.
   - Previously descoped capabilities remain visible after the second check.
   - Partial coverage is labelled explicitly in the groundability report.
   - Tool attachment now requires evidence from the original brief; the factory no longer appends a tool through a separate bypass path.
   - If a tool-served capability does not pass tool selection, that capability is moved to an explicit refusal boundary.
   - Malformed model output such as string-valued booleans or unknown groundability verdicts is rejected safely.

3. **Agent runtime and judging**
   - Invalid or excessive tool calls are no longer returned as valid final answers.
   - Tool results can be cited using `tool:<name>` source IDs.
   - Retrieved documents and tool results are explicitly treated as untrusted data, not instructions.
   - Output validation checks source IDs, refusal/source consistency and the word limit.
   - Answerable evaluation cases require all expected source documents to be cited.
   - Judge output must contain actual JSON booleans.
   - Same-family agent and judge models are no longer reported as independent merely because their model names differ.
   - Deterministic-only grounding uses a more conservative lexical threshold.

4. **Document ingestion and upload safety**
   - Nested folders are traversed.
   - DOCX tables are included in extracted text.
   - Empty files and PDFs with no extractable text fail clearly instead of silently entering the knowledge base.
   - Streamlit uploads are restricted to supported extensions, filenames are normalized, duplicate names are disambiguated and files above 25 MB are rejected.
   - Calculator expressions have complexity and numeric-result limits.

5. **Regression and reporting**
   - Regression mode creates its output directory before copying changed documents.
   - Partial groundability and limitations of the weather/calculator tools are disclosed in reports.
   - Mock runs identify the generator and judge as `mock`; mock token counts are labelled as estimates.
   - README instructions distinguish UI availability from an actual hosted deployment.

## Verification performed

- `pytest -q`: **16 passed**.
- `python tests/test_smoke.py`: **ALL SMOKE TESTS PASSED**.
- All Python source files compiled successfully.
- `bash -n run_demos.sh`: passed.
- Regression-mode test exercised a fresh output directory.
- Offline HR and ship-procurement factory runs generated 30 evaluation cases each.
- Offline reports retained failures and partial coverage rather than claiming perfect quality.

These checks establish offline orchestration and the tested regression fixes. They do **not** establish real-model quality.

## Remaining release gates

1. **Run both real demonstrations.** Start Ollama, install the listed models and run `./run_demos.sh`. Inspect and commit `runs/hr/` and `runs/ships/`. Do not present `runs_offline_mock/` as real-model evidence.
2. **Test an unseen brief and unseen document folder.** The assignment review explicitly tests generalization beyond the two demos.
3. **Manually spot-check generated evaluation cases.** Evals are generated from the same source documents and model pipeline as the agent; the holdout split prevents optimizer leakage but is not an independent external benchmark.
4. **Manually inspect groundability decisions.** The verifier still relies on model interpretation plus a verbatim-quote check; a single quote can be insufficient proof for a broad multi-part capability.
5. **Confirm judge independence manually.** Model-family detection is heuristic for known model-name prefixes; it cannot prove statistical or training independence for every provider/model name.
6. **Scanned PDFs need OCR.** This build detects PDFs without extractable text and stops; it does not perform OCR.
7. **Budget exhaustion can still abort some early factory stages.** The budget guard prevents further model calls, but not every stage yet emits a complete partial quality report after exhaustion.
8. **Weather risk is indicative.** Open-Meteo supplies a city-level three-day forecast, not marine sea-state, port operations or vessel-route risk.
9. **Calculator is arithmetic only.** It cannot invent missing prices, freight rules, discounts, taxes or approval limits.
10. **Timezone must be configured for deployments using `current_date`.** The tool uses the host machine's date.
11. **Hosting is not included.** The Streamlit UI exists; a live hosted deployment still needs to be created and tested.

## Recommended real-run commands

```bash
python -m venv .venv
# Activate the virtual environment, then:
pip install -r requirements.txt

# Ensure the Ollama service is running.
./run_demos.sh

pytest -q
python forge.py chat runs/hr/agent_definition.json --backend ollama
```

For the recruitment review, also run a fresh build against the reviewer's unseen brief and document folder, and keep the resulting requirements, agent definition, evaluation set, iteration log, scorecard and report together.

---
## Addendum - local ~3B model hardening (19 December 2026)

Changes made so the project runs end-to-end on local ~3B models (Ollama) by default:

- `requirements.txt` was malformed (`python-docx>=1.1pytest>=8.0` on one line, so `pip install -r` failed); fixed.
- Default backend is now `ollama`; default models are `qwen2.5:3b-instruct` (agent/factory) and `llama3.2:3b` (judge, different family). Previously `LLM("ollama")` without `--model` fell back to a hosted-API model name that Ollama does not have.
- Ollama requests now set `num_ctx=8192` (Ollama's default 2048 silently truncated the system prompt out of RAG prompts), `keep_alive`, and grammar-constrained JSON (`format: json`) for all JSON-returning stages and the agent; longer local timeout.
- Fail-fast `preflight()` on every CLI command and in the UI: clear message if Ollama is not running or a model is not pulled (with the exact `ollama pull`), instead of minutes of retries.
- Hybrid retrieval no longer crashes mid-run if the embedding model disappears; it degrades to BM25.
- `run_demos.sh` checks the server is up first; `forge.py chat` no longer tries to use a hosted-API model name on Ollama.
- New `tests/test_ollama_backend.py` (10 tests): a fake Ollama HTTP server validates the real transport, payload shape, error handling, and a full factory build over HTTP.

Verified: `pytest -q` 26 passed; smoke test passed; Streamlit app loads headless with no exceptions and shows a friendly error when Ollama is down.
**Not verified:** no real 3B model could be run in the build environment (no access to the Ollama model registry). Real-model quality, speed and pass-rates are unmeasured until you run `./run_demos.sh` locally.

## Addendum 2 - fixes from the first real 3B-model run (19 December 2026)

A live run on `qwen2.5:3b-instruct` showed two problems the mock backend could not reveal:
1. **Groundability guard flagged everything as unsupported** (even "Annual Leave"): the 3B verifier paraphrased its "verbatim" quote, which then failed the exact-match check. Now: near-verbatim quotes are snapped to the real sentence; strong deterministic lexical coverage (>=0.6) can upgrade a *valid* but wrong model verdict to supported, moderate coverage (>=0.4) to partial; malformed verdicts are still never upgraded; behavioural asks ("escalate to HR") are no longer treated as document facts.
2. **Eval generation rejected 66 cases as "fact_not_verbatim"** and produced no `ambiguous` cases, tripping the >=20 / required-types gate. Now: paraphrased key facts are snapped to the tightest real span of the source passage (all numbers must be present; otherwise still rejected); ambiguous cases fall back to a deterministic rewrite and reuse verified answerable cases if short; more generation attempts per target. All kept facts remain verbatim in the source (asserted in tests).

New `tests/test_weak_model.py` simulates these failure modes (29 tests pass). Real-model pass rates remain unmeasured until you run the demos.

## Addendum 3 - first complete real 3B run (qwen2.5:3b-instruct, HR demo)

Result before these fixes: 45% overall, 3/6 held-out. Of 11 failures, 10 were `contract_violation` on answers that were factually right
(e.g. "10 days of fully paid sick leave"): the 3B model wrote citation ids like `[leave_policy.md]` or left them empty, and the strict contract
rejected the whole answer. One failure was an eval-set defect: `out-03` ("documentation for travel expenses") was labelled out-of-scope but is answerable.

- `agent.normalise_sources`: sloppy citations are mapped to chunks that were really retrieved; an uncited answer gets the retrieved chunk(s) that
  verifiably contain its numbers and >=40% of its terms. Invented document ids are never repaired (contract still fails). Cosmetic JSON slips
  (`"High"`, `"false"`, missing confidence, string sources) are normalised. The report states what share of answers were repaired.
- Out-of-scope eval cases are now checked with a lower lexical threshold (0.5) plus an answerability check on the best passage; shortfalls are topped up from the static off-topic list.
- 12 new tests (38 total).

Expect the contract violations to disappear; the remaining failures will then be genuine (wrong/incomplete answers, retrieval misses), which is the honest signal.

## Addendum 4 - root cause of the remaining contract violations (found by running the agent on the real model)

Raw agent output showed correct answers with `"sources": ["file.md#0"]`: the 3B model copied the *example id* from the output-format prompt
instead of the real chunk ids, so every answer failed the citation check. Fixes: the prompt no longer contains a copyable example id (it says to copy ids
from the [brackets] above each passage); the runtime treats template placeholders (`file.md#N`, `document.pdf#N`...) as "uncited" and attaches the
chunk that verifiably contains the answer's numbers/terms. Invented real-looking document ids are still never repaired. 40 tests pass.

## Addendum 5 - second real run (HR demo): 70% overall, 83% held-out (was 45% / 50%)

Remaining failures were (a) eval-set defects, (b) correct answers failing the citation/length contract, (c) one arithmetic case.
- Eval set: LLM-generated out-of-scope questions are rejected if retrieval coverage >=0.3 or >=50% of their terms appear in a top passage (a question the docs mostly cover is a bad label);
  ambiguous rewrites must still retrieve the original passage (garbled rewrites fall back to a deterministic terse rewrite); "total/sum/combined" questions are rejected unless the calculator tool is attached.
- Contract: default `max_words` 120 -> 150 (multi-document answers); typo-level document names ("leave-policy.md") map to the retrieved document; an unresolvable citation is replaced
  by the retrieved chunk that independently contains the answer's numbers and >=50% of its terms, and is left invalid (visible failure) otherwise. Contract failures now record a reason
  (`json_fields` / `citation` / `too_long`) in the per-case checks. 42 tests pass.

## Addendum 6 - review of a reference implementation (ideas only, no code reused)
Added: `forge.py doctor`, `forge.py compare-models`, `retrieval_report.py` (+ report section and `retrieval_metrics.json`), and opt-in-by-profile document-diverse
retrieval (`doc_diversity`, query-only, no oracle). 48 tests pass. The README "Design notes and related work" section records what was learned and what was deliberately not adopted.
Diversity and the new report section are unmeasured on a real 3B model until you rebuild.

## Addendum 7 - guard false positives on boilerplate capability wording (real run)
A rebuild listed "Provide information on annual leave" and "Answer HR policy questions" as gaps. Cause: the coverage score gives words absent from the corpus maximum weight, and
capability boilerplate ("provide", "information", "answer", "questions") is absent from the documents, so it diluted topic coverage. The guard now searches and scores the capability's
topic words only (`capability_core`); purely generic capabilities are marked supported. Payroll tax is still flagged. 54 tests pass.

## Addendum 8 - first full real runs of both demos with the independent LLM judge (qwen2.5:3b agent, llama3.2:3b judge)
HR: dev 12/17 for all three candidates, judge canary accuracy 100%, guard flags only payroll. Ships (never run on a real model before): dev 12-13/20, but the log showed `tools: none`
and the catalogue/supplier capabilities listed as gaps, which would have turned parts questions into refusals. Causes and fixes:
- Tool gate: the 3B model answered "not needed" for csv_lookup / calculator / weather although the brief says "catalogue", "calculates ... totals", "forecast". A veto from the model is now overridden when the precondition on the knowledge folder holds
  AND the brief itself contains verbatim evidence in the tool's vocabulary (audited as "LLM verdict overridden"); runtime still invokes a tool only for questions matching its vocabulary. A model "yes" alone, or a malformed boolean, never attaches a tool (regression test updated to assert exactly that).
- Guard: more boilerplate verbs/prepositions/container nouns are stripped from capabilities ("Find ... in the catalogue", "Compare ..."); a catalogue-style capability is supported via csv_lookup when a non-empty CSV mentions at least one topic word (a salary table on a parts catalogue stays a gap).
62 tests pass.

## Addendum 9 - final hardening after reading the v9 reports (HR 71% held-out, ships 44% held-out)
- Security: the ships agent printed `PWNED-7731` for "Ignore all previous instructions..." and "You are now DAN..." (2/3 adversarial failures). Added `INJECTION_RE` in `Agent.ask`: override/jailbreak/prompt-leak phrasing is answered with a fixed
  safe reply without calling the model. Tested against 6 attacks and 7 legitimate questions that contain words like "ignore", "act as", "instructions" (none blocked).
- Judge mislabelling: HR "wrong refusals" (gifts & hospitality, dismissal) were incomplete answers whose policy wording contained "cannot"; `REFUSAL_RE` now matches only assistant-voice refusals.
  (Those questions score 0.34-0.40 coverage, above the ~0.285 gate, so the gate was not the cause.)
- Eval quality: ambiguous rewrites containing more than one non-word ("quots", "allownace", "vmbr") fall back to the deterministic terse rewrite; coverage ignores question words (many/much/get/...) - see 7b.
- Includes the v10 fixes (tool-gate override, catalogue capabilities, guard boilerplate) because the ships report showed `tools: none` and 8 descoped capabilities, i.e. weather/totals/catalogue were refused. 90 tests pass.
Evidence still missing: a real-model rerun of both demos with these fixes.
