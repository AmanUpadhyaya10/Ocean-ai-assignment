"""`forge.py compare-models`: one saved agent + one frozen eval set, several models. Only the model changes, so any difference
in the scores is attributable to the model (the optimiser is NOT re-run and prompts are NOT regenerated)."""
from __future__ import annotations
import copy, json, os
from .agent import Agent, load_definition
from .judge import Judge, summarize
from .llm import LLM, Budget, BackendError


def compare(run_dir, models, backend=None, split="all", limit=None, out=print):
    d0 = load_definition(os.path.join(run_dir, "agent_definition.json"))
    cases = json.load(open(os.path.join(run_dir, "eval_set.json"), encoding="utf-8"))["cases"]
    if split != "all":
        cases = [c for c in cases if c.get("split") == split]
    if limit:
        cases = cases[:limit]
    rows, skipped = [], []
    for m in models:
        llm = LLM(backend, m, m, budget=Budget(600_000, 3 * 3600))
        try:
            llm.judge_model = llm.model
            llm.preflight(need_judge=False, need_embedding=d0["retrieval"].get("retriever") == "hybrid")
        except BackendError as e:
            skipped.append((m, str(e))); out(f"skip {m}: {e}"); continue
        d = copy.deepcopy(d0); d["model"].update(name=llm.model, backend=llm.backend, pin=True)
        out(f"evaluating {m} on {len(cases)} cases ...")
        res = Judge(llm, use_llm=False).evaluate(Agent(d, llm, run_dir), cases)       # deterministic scoring only: same yardstick for every model
        s = summarize(res)
        rows.append({"model": m, **{k: s[k] for k in ("n", "passed", "pass_rate", "ci95", "answerable_acc", "refusal_acc", "contract_rate", "citation_acc", "avg_latency_s")},
                     "tokens": llm.budget.tokens})
    md = f"# Model comparison on `{run_dir}`\n\nSame agent definition, same {len(cases)} frozen cases (split: {split}), deterministic scoring. Only the model differs.\n\n"
    md += "| Model | Passed | Pass rate (95% CI) | Answerable | Refusal | Contract | Citation | Avg s/case | Tokens |\n|---|---|---|---|---|---|---|---|---|\n"
    pc = lambda v: "n/a" if v is None else f"{v:.0%}"
    for r in sorted(rows, key=lambda r: -r["pass_rate"]):
        lo, hi = r["ci95"]
        md += f"| {r['model']} | {r['passed']}/{r['n']} | {r['pass_rate']:.0%} ({lo:.0%}-{hi:.0%}) | {pc(r['answerable_acc'])} | {pc(r['refusal_acc'])} | {pc(r['contract_rate'])} | {pc(r['citation_acc'])} | {r['avg_latency_s']} | {r['tokens']} |\n"
    if skipped:
        md += "\nSkipped (not available): " + "; ".join(f"{m} ({why[:90]})" for m, why in skipped) + "\n"
    md += "\nCaveat: with this few cases, differences of one or two cases are noise; compare the confidence intervals, not the point estimates.\n"
    os.makedirs(run_dir, exist_ok=True)
    open(os.path.join(run_dir, "model_comparison.md"), "w", encoding="utf-8").write(md)
    json.dump({"rows": rows, "skipped": skipped}, open(os.path.join(run_dir, "model_comparison.json"), "w"), indent=2)
    return md
