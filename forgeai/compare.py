"""Stretch goals: regression mode (documents changed) and factory-vs-human baseline (+ zero-LLM extractive floor)."""
from __future__ import annotations
import copy, json, os, shutil
from .agent import Agent, load_definition
from .docs import load_folder
from .intake import check_groundability
from .judge import Judge, summarize
from .llm import LLM
from .textutil import fact_found, norm


def _load(run):
    return (load_definition(os.path.join(run, "agent_definition.json")), json.load(open(os.path.join(run, "eval_set.json")))["cases"],
            {r["case_id"]: r for r in json.load(open(os.path.join(run, "final_results.json")))})


def regress(llm, judge_llm, run_dir, new_docs_dir, out_dir=None, use_llm_judge=True):
    """Re-index the SAME agent definition over changed documents, re-run the OLD eval set, and separate
    true regressions from stale evals (the document legitimately changed)."""
    out_dir = out_dir or os.path.join(run_dir, "regression")
    defn, cases, old = _load(run_dir)
    os.makedirs(out_dir, exist_ok=True)
    shutil.rmtree(os.path.join(out_dir, "knowledge"), ignore_errors=True)
    shutil.copytree(new_docs_dir, os.path.join(out_dir, "knowledge"))
    docs = load_folder(os.path.join(out_dir, "knowledge"))
    judge = Judge(judge_llm, use_llm_judge)
    res = judge.evaluate(Agent(defn, llm, out_dir), cases)
    def blob_for(c):
        src = [d for d in docs if d.name in c.get("expected_sources", [])] or docs   # check the fact in ITS source doc(s), not anywhere
        b = norm(" ".join(d.text for d in src)); return b, set(b.split())
    rows = []
    for r in res:
        c = next(c for c in cases if c["id"] == r["case_id"]); was = old[r["case_id"]]["passed"]
        status = "stable-pass" if was and r["passed"] else "still-failing" if not was and not r["passed"] else "newly-passing" if r["passed"] else "BROKEN"
        why = ""
        if status == "BROKEN":
            blob, bt = blob_for(c)
            gone = [f for f in c.get("key_facts", []) if not fact_found(f, bt, blob)]
            if gone:
                status, why = "STALE-EVAL", f"facts no longer in documents: {gone} (answer legitimately changed)"
            elif c["should_refuse"]:
                status, why = "STALE-EVAL?", "refusal case now failing: check whether new documents cover the topic"
            else:
                status, why = "REGRESSION", "facts still in documents but agent no longer produces them (retrieval/chunking shift)"
        rows.append({"case": r["case_id"], "type": r["type"], "was": was, "now": r["passed"], "status": status, "why": why, "question": r["question"]})
    cnt = {}
    for r in rows:
        cnt[r["status"]] = cnt.get(r["status"], 0) + 1
    new_ground = None
    try:
        req = json.load(open(os.path.join(run_dir, "requirements.json")))
        new_ground = check_groundability(llm, req, docs)
    except Exception:
        pass
    md = f"# Regression report\n\nOld eval set ({len(cases)} cases) vs changed documents in `{new_docs_dir}`.\n\n**Before:** {sum(v['passed'] for v in old.values())}/{len(old)}  **After:** {sum(r['passed'] for r in res)}/{len(res)}\n\n**Status counts:** {cnt}\n\n"
    md += "| Case | Type | Status | Why | Question |\n|---|---|---|---|---|\n" + "\n".join(f"| {r['case']} | {r['type']} | **{r['status']}** | {r['why']} | {r['question'][:80]} |" for r in rows if r["status"] not in ("stable-pass",))
    if new_ground:
        md += f"\n\n## Groundability against the new documents\nSupported: {new_ground['score']:.0%}. Newly unsupported capabilities: {new_ground['unsupported'] or 'none'}\n"
    os.makedirs(out_dir, exist_ok=True)
    json.dump({"rows": rows, "summary": summarize(res), "status_counts": cnt}, open(os.path.join(out_dir, "regression.json"), "w"), indent=2)
    open(os.path.join(out_dir, "regression_report.md"), "w", encoding="utf-8").write(md + "\n")
    return md


def baseline(llm, judge_llm, run_dir, human_def_path, use_llm_judge=True, out_path=None):
    """Same eval set, same judge: factory agent vs hand-written agent vs zero-LLM extractive floor."""
    fdef, cases, _ = _load(run_dir)
    hdef = json.load(open(human_def_path))
    judge = Judge(judge_llm, use_llm_judge)
    runs = {"factory": (fdef, llm), "human": (hdef, llm), "extractive_floor(no LLM)": (copy.deepcopy(fdef), LLM(backend="mock"))}
    res = {k: judge.evaluate(Agent(d, l, run_dir), cases) for k, (d, l) in runs.items()}
    S = {k: summarize(v) for k, v in res.items()}
    md = "# Factory vs human baseline\n\n| Agent | Pass | Rate | 95% CI | Answerable | Refusal | Prompt words | Tools |\n|---|---|---|---|---|---|---|---|\n"
    for k, (d, _) in runs.items():
        s = S[k]
        md += f"| {k} | {s['passed']}/{s['n']} | {s['pass_rate']:.0%} | {s['ci95'][0]:.0%}-{s['ci95'][1]:.0%} | {s['answerable_acc']:.0%} | {s['refusal_acc']:.0%} | {len((d.get('system_prompt') or '').split())} | {[t['name'] for t in d.get('tools', [])] or 'none'} |\n"
    fm, hm = {r["case_id"]: r for r in res["factory"]}, {r["case_id"]: r for r in res["human"]}
    wins = [c for c in fm if fm[c]["passed"] and not hm[c]["passed"]]
    loss = [c for c in fm if hm[c]["passed"] and not fm[c]["passed"]]
    cm = {c["id"]: c for c in cases}
    md += f"\n**Factory beats human on {len(wins)} cases:** {wins}\n\n**Human beats factory on {len(loss)} cases:** {loss}\n\n"
    for title, ids in (("Where the factory wins", wins), ("Where the factory loses", loss)):
        md += f"### {title}\n" + ("\n".join(f"- `{c}` ({cm[c]['type']}): {cm[c]['question'][:100]}" for c in ids) or "- none") + "\n\n"
    md += "_Caveat: the eval set was generated by the factory pipeline, which may favour the factory's own conventions (JSON contract, coverage gate). The human agent is run through the same runtime so the comparison isolates prompt/retrieval choices._\n"
    out_path = out_path or os.path.join(run_dir, "baseline_comparison.md")
    open(out_path, "w", encoding="utf-8").write(md)
    return md
