#!/usr/bin/env bash
# Reproduce both committed demo runs with real local models (WSL2 + Ollama). ~20-60 min on a laptop CPU/GPU.
set -euo pipefail
cd "$(dirname "$0")"
OLLAMA_URL=${OLLAMA_HOST:-http://localhost:11434}
case "$OLLAMA_URL" in http*) ;; *) OLLAMA_URL="http://$OLLAMA_URL";; esac
if ! curl -fsS "$OLLAMA_URL/api/tags" >/dev/null 2>&1; then
  echo "ERROR: Ollama is not running at $OLLAMA_URL. Start it with 'ollama serve' (or the Ollama app) and re-run." >&2
  exit 1
fi
AGENT=${AGENT_MODEL:-qwen2.5:3b-instruct}      # small imperfect open model, as the brief intends
JUDGE=${JUDGE_MODEL:-llama3.2:3b}              # different family -> defends against self-preference bias
ollama pull "$AGENT"; ollama pull "$JUDGE"; ollama pull nomic-embed-text   # embeddings only used if the optimizer escalates to hybrid retrieval
for demo in hr ships; do
  python forge.py build --backend ollama --model "$AGENT" --judge-model "$JUDGE" \
     --brief @demos/$demo/brief.txt --docs demos/$demo/docs --out runs/$demo --n-cases 30 --max-iters 3
done
python forge.py baseline runs/hr --human demos/hr/human_baseline.json --backend ollama --model "$AGENT" --judge-model "$JUDGE"
mkdir -p /tmp/hr_changed && cp demos/hr/docs/* /tmp/hr_changed/ && sed -i 's/24 working days/28 working days/' /tmp/hr_changed/leave_policy.md
python forge.py regress runs/hr --new-docs /tmp/hr_changed --backend ollama --model "$AGENT" --judge-model "$JUDGE"
echo "Done. Read runs/hr/report.md and runs/ships/report.md, then commit runs/."
