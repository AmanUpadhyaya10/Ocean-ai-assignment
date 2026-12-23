# runs_offline_mock/ - orchestration evidence (NOT model-quality evidence)

These two complete runs (`hr/`, `ships/`) were produced with `--backend mock`, a deterministic offline stand-in
for an LLM. They prove that both factory pipelines run end to end and write the core artifacts (requirements, groundability
report, tool audit, generated eval set, prompt tournament, iteration log, scorecard, honest report and judge
calibration). The HR run additionally includes the human-baseline comparison and regression demonstration.

They do NOT measure how a real small model performs: question phrasing is templated and scores are not meaningful.
Real-model evidence goes in `runs/` - generate it with `./run_demos.sh` (Ollama: qwen2.5:3b-instruct + llama3.2:3b).
