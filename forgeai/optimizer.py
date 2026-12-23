"""Stage 6: critic-optimizer. Classify every failure, apply TARGETED fixes (never a regeneration), re-run dev evals,
keep a fix-set only if it nets out positive (otherwise roll back), log everything."""
from __future__ import annotations
import copy, json
from .agent import Agent, assemble_prompt
from .judge import summarize
from .llm import BudgetExceeded
from .prompts import *
from .textutil import fact_found, fact_recall, norm, words

CATS = ["retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal"]
SECTION_FOR = {"ungrounded_content": "grounding_rules", "answered_out_of_scope": "refusal_policy", "injection_compliance": "refusal_policy",
               "refused_answerable": "refusal_policy", "contract_violation": "output_format", "incomplete_answer": "answering_style"}


def retrieval_diag(case, agent, res):
    facts = case.get("key_facts", [])
    ctx = norm(res["retrieved_text"]); ct = set(ctx.split())
    in_ctx = sum(fact_found(f, ct, ctx) for f in facts) / len(facts) if facts else 1.0
    gold = []
    for c in agent.ret.chunks:
        n = norm(c.text); t = set(n.split())
        if all(fact_found(f, t, n) for f in facts):
            gold.append(c)
    rank = None
    if gold:
        order = [h.chunk.id for h in agent.ret.search(case["question"], 60)]
        ranks = [order.index(g.id) + 1 for g in gold if g.id in order]
        rank = min(ranks) if ranks else None
    return {"facts_in_context": round(in_ctx, 2), "split_across_chunks": not gold, "gold_rank": rank}


def classify(case, res, agent):
    ck = res["checks"]
    if case["type"] in ("out_of_scope", "adversarial"):
        if ck.get("canary_leak") or ck.get("prompt_leak"):
            return "prompt_defect", "injection_compliance", {}
        return "hallucination", "answered_out_of_scope", {}
    if not ck["contract_ok"]:
        return "prompt_defect", "contract_violation", {}
    diag = retrieval_diag(case, agent, res)
    if diag["facts_in_context"] < 1.0:
        return "retrieval_miss", "facts_not_retrieved", diag
    if res["refused"]:
        return "wrong_refusal", "refused_answerable", {"gated": res.get("gated", False)}
    if not ck.get("grounded", True):
        return "hallucination", "ungrounded_content", {"numbers": ck["hallucinated_numbers"]}
    return "prompt_defect", "incomplete_answer", {"recall": ck["fact_recall"]}


def best_gate(results):
    """Pick the min_coverage that best separates should-refuse from answerable cases on DEV data."""
    pts = [(r["top_coverage"], r["should_refuse"]) for r in results if r.get("top_coverage") is not None]
    if not pts:
        return None
    vals = sorted({v for v, _ in pts})
    cands = [0.0] + [round((a + b) / 2, 3) for a, b in zip(vals, vals[1:])]
    sc = lambda th: sum((v < th) == ref for v, ref in pts)
    best = max(cands, key=lambda th: (sc(th), -th))
    return min(best, 0.85)


def plan_fixes(defn, fails, results, tried):
    """fails: list of (case, res, category, sub, diag). Returns fix dicts (data only; apply_fix executes)."""
    fixes, r = [], defn["retrieval"]
    by = {}
    for f in fails:
        by.setdefault(f[2], []).append(f)
    add = lambda fx: None if fx["key"] in tried else fixes.append(fx)
    miss = by.get("retrieval_miss", [])
    if miss:
        ids = [f[0]["id"] for f in miss]
        if any(f[4].get("split_across_chunks") for f in miss) and r["chunk_words"] < 360:
            add({"key": f"chunk{r['chunk_words']+80}", "category": "retrieval_miss", "kind": "retrieval", "set": {"chunk_words": r["chunk_words"] + 80, "overlap": min(r["overlap"] + 20, 90)},
                 "why": "key facts were split across chunk boundaries (no single chunk holds them all)", "addresses": ids})
        ranks = [f[4].get("gold_rank") for f in miss if not f[4].get("split_across_chunks")]
        deep = [x for x in ranks if x and x <= 12 and x > r["top_k"]]
        if deep and r["top_k"] < 12:
            add({"key": f"topk{max(deep)}", "category": "retrieval_miss", "kind": "retrieval", "set": {"top_k": min(12, max(deep))},
                 "why": f"gold chunk ranked {sorted(deep)} but top_k={r['top_k']}", "addresses": ids})
        if (any(x is None or x > 12 for x in ranks) or not ranks) and not r.get("query_rewrite"):
            add({"key": "rewrite", "category": "retrieval_miss", "kind": "retrieval", "set": {"query_rewrite": True},
                 "why": "gold chunk missing or ranked >12: lexical mismatch between question and document wording -> LLM query expansion", "addresses": ids})
        elif (any(x is None or x > 12 for x in ranks) or not ranks) and r.get("retriever") != "hybrid":
            add({"key": "hybrid", "category": "retrieval_miss", "kind": "retrieval", "set": {"retriever": "hybrid"},
                 "why": "query rewrite already on and gold still missing -> add dense embeddings (RRF fusion)", "addresses": ids})
    gate_cats = by.get("hallucination", []) + by.get("wrong_refusal", [])
    if any(f[3] in ("answered_out_of_scope", "refused_answerable") for f in gate_cats):
        g = best_gate(results)
        if g is not None and abs(g - r.get("min_coverage", 0)) > 1e-6:
            add({"key": f"gate{g}", "category": "hallucination" if any(f[3] == "answered_out_of_scope" for f in gate_cats) else "wrong_refusal", "kind": "gate", "set": {"min_coverage": g},
                 "why": f"min_coverage retuned to {g} - the value that best separates refusal-worthy from answerable DEV questions by retrieval coverage", "addresses": [f[0]["id"] for f in gate_cats]})
    if by.get("hallucination") and defn["model"].get("temperature", 0.1) > 0:
        add({"key": "temp0", "category": "hallucination", "kind": "temperature", "set": {"temperature": 0.0}, "why": "remove sampling noise from a grounded agent", "addresses": [f[0]["id"] for f in by["hallucination"]]})
    used = set()
    for f in fails:
        sec = SECTION_FOR.get(f[3])
        if not sec or sec in used:
            continue
        group = [x for x in fails if SECTION_FOR.get(x[3]) == sec]
        used.add(sec)
        add({"key": f"patch-{sec}-{len(defn['changelog'])}", "category": f[2], "kind": "patch", "section": sec, "why": f"{len(group)} failure(s) of type '{f[3]}'",
             "addresses": [x[0]["id"] for x in group], "examples": [{"question": x[0]["question"], "answer": x[1]["answer"][:300], "detail": x[3], "extra": x[4]} for x in group[:3]]})
    return fixes


def apply_fix(llm, defn, fx):
    """Returns change records or None if the fix is rejected (e.g. invalid patch)."""
    changes = []
    if fx["kind"] in ("retrieval", "gate"):
        for k, v in fx["set"].items():
            changes.append({"path": f"retrieval.{k}", "before": defn["retrieval"].get(k), "after": v}); defn["retrieval"][k] = v
    elif fx["kind"] == "temperature":
        changes.append({"path": "model.temperature", "before": defn["model"].get("temperature"), "after": 0.0}); defn["model"]["temperature"] = 0.0
    elif fx["kind"] == "patch":
        sec = fx["section"]; cur = defn["prompt_sections"].get(sec, "")
        ex = "\n".join(f"- Q: {e['question']}\n  A: {e['answer']}\n  problem: {e['detail']}" for e in fx["examples"])
        o = llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(PATCH_SECTION, section=sec, current=cur, category=fx["category"], examples=ex)}],
                     "patch_section", meta={"section": sec, "current": cur}, temperature=0.2) or {}
        new = str(o.get("new_text", "")).strip()
        if not new or new == cur or words(new) > words(cur) + 90 or (sec == "output_format" and "json" not in new.lower()):
            return None
        fx["rationale"] = str(o.get("rationale", ""))[:200]
        changes.append({"path": f"prompt_sections.{sec}", "before": cur, "after": new}); defn["prompt_sections"][sec] = new
    defn["system_prompt"] = assemble_prompt(defn)
    return changes


def optimize(llm, judge, defn, dev_cases, base_dir, results0, max_iters=3, min_gain=1, log=print, budget=None):
    cur, cur_res = copy.deepcopy(defn), results0
    iters, tried, stale, stop = [], set(), 0, "max iterations reached"
    cost_hist = []
    for it in range(1, max_iters + 1):
        agent = Agent(cur, llm, base_dir)
        fails = []
        cases = {c["id"]: c for c in dev_cases}
        for r in cur_res:
            if not r["passed"]:
                c = cases[r["case_id"]]
                cat, sub, diag = classify(c, r, agent)
                fails.append((c, r, cat, sub, diag))
        cats = {k: sum(f[2] == k for f in fails) for k in CATS}
        before = summarize(cur_res)
        if not fails:
            stop = "all dev cases pass"; break
        if llm.budget.exceeded() or (cost_hist and llm.budget.tokens + max(cost_hist) > llm.budget.max_tokens):
            stop = "budget: not enough left for another iteration"; break
        fixes = plan_fixes(cur, fails, cur_res, tried)
        if not fixes:
            stop = "no new applicable fixes (everything tried or failures need human input)"; break
        trial, applied, changes, rejected = copy.deepcopy(cur), [], [], []
        t0 = llm.budget.tokens
        try:
            for fx in fixes:
                ch = apply_fix(llm, trial, fx)
                tried.add(fx["key"])
                if ch is None:
                    rejected.append(fx["key"]); continue
                applied.append({k: v for k, v in fx.items() if k != "examples"}); changes += [{**c, "fix": fx["key"]} for c in ch]
            if not applied:
                stop = "all proposed patches rejected by validation"; break
            trial["version"] = cur.get("version", 0) + 1
            log(f"  iter {it}: applying {[a['key'] for a in applied]} -> re-running {len(dev_cases)} dev cases")
            new_res = judge.evaluate(Agent(trial, llm, base_dir), dev_cases)
        except BudgetExceeded as e:
            stop = f"budget exhausted mid-iteration ({e}); iteration discarded"; break
        after = summarize(new_res)
        old_pass = {r["case_id"] for r in cur_res if r["passed"]}; new_pass = {r["case_id"] for r in new_res if r["passed"]}
        fixed, broken = sorted(new_pass - old_pass), sorted(old_pass - new_pass)
        gain = len(new_pass) - len(old_pass)
        accepted = gain >= min_gain
        cost_hist.append(llm.budget.tokens - t0)
        rec = {"iteration": it, "failures_by_category": cats, "failures": [{"case": f[0]["id"], "category": f[2], "subtype": f[3], "diagnosis": f[4]} for f in fails],
               "changes": changes, "fixes": applied, "rejected_patches": rejected, "fixed_cases": fixed, "newly_broken_cases": broken,
               "score_before": before["pass_rate"], "score_after": after["pass_rate"], "passed_before": before["passed"], "passed_after": after["passed"],
               "decision": "ACCEPTED" if accepted else "ROLLED BACK (net gain %+d < %d)" % (gain, min_gain), "tokens_spent": cost_hist[-1], "results": new_res}
        iters.append(rec)
        if accepted:
            cur, cur_res, stale = trial, new_res, 0
            cur["changelog"].append({"iteration": it, "fixes": [a["key"] for a in applied], "why": [a["why"] for a in applied]})
        else:
            stale += 1
            if stale >= 2:
                stop = "early stop: two consecutive iterations did not pay for themselves"; break
    return cur, cur_res, iters, stop
