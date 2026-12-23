"""Orchestrator. Two phases so a UI/human can sit between them (human checkpoint):
   plan()  : interview -> requirements -> groundability guard        (-> requirements.json/.md, groundability.json/.md)
   build() : tools -> eval set -> prompt tournament -> judge calibration -> critic loop -> report"""
from __future__ import annotations
import inspect, json, os, shutil, time
from . import intake, generator, evalgen, report, prompts, retrieval_report
from .agent import Agent
from .docs import load_folder
from .judge import Judge, summarize, bias_diagnostics, calibration_table
from .llm import BudgetExceeded
from .optimizer import optimize


def jdump(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    json.dump(obj, open(path, "w", encoding="utf-8"), indent=2, ensure_ascii=False)


def wtext(path, s):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    open(path, "w", encoding="utf-8").write(s)


def plan(llm, brief, docs_dir, out_dir, answers=None, ask_fn=None, strict=False, log=print, questions=None):
    """answers: None -> auto (requester unavailable, assumptions recorded) | list[str] | callable question->answer."""
    docs = load_folder(docs_dir)
    kdir = os.path.join(out_dir, "knowledge")
    if os.path.abspath(docs_dir) != os.path.abspath(kdir):
        shutil.rmtree(kdir, ignore_errors=True); shutil.copytree(docs_dir, kdir)
    log(f"[1/7] intake: {len(docs)} documents inspected")
    qs = (questions or intake.ask_questions(llm, brief, docs))[:intake.MAX_Q]
    qa = []
    for i, q in enumerate(qs):
        a = ask_fn(q) if ask_fn else (answers[i] if answers and i < len(answers) else "")
        qa.append((q, (a or "").strip()))
    req = intake.make_requirements(llm, brief, docs, qa)
    log("[2/7] groundability guard")
    g = intake.check_groundability(llm, req, docs)
    req = intake.apply_guard(req, g)
    jdump(os.path.join(out_dir, "requirements.json"), req); wtext(os.path.join(out_dir, "requirements.md"), intake.req_markdown(req))
    jdump(os.path.join(out_dir, "groundability.json"), g); wtext(os.path.join(out_dir, "groundability.md"), intake.groundability_markdown(g))
    if g["unsupported"]:
        log(f"      ! GAPS: {g['unsupported']}")
    halted = strict and not g["ok"]
    return req, g, halted


def _stage(name, split, results):
    return {"stage": name, "split": split, "summary": summarize(results)}


def build(llm, judge_llm, brief, docs_dir, out_dir, req, ground, n_cases=30, max_iters=3, candidates=3, use_llm_judge=True,
          roundtrip=True, min_gain=1, log=print):
    if not 20 <= int(n_cases):
        raise ValueError("The assignment requires at least 20 evaluation cases; set n_cases >= 20.")
    if not 0 <= int(max_iters) <= 3:
        raise ValueError("The optimizer is limited to a maximum of 3 iterations.")
    t_start = time.time()
    docs = load_folder(os.path.join(out_dir, "knowledge"))
    # Revalidate the approved requirements at the build boundary. This prevents edits at the
    # human checkpoint from bypassing the groundability guard.
    prior_descoped = [str(x).split("  (")[0] for x in req.get("descoped", [])]
    ground = intake.check_groundability(llm, req, docs, log=log)
    existing_rows = {r["capability"] for r in ground["rows"]}
    for cap in prior_descoped:
        if cap not in existing_rows:
            ground["rows"].append({"capability": cap, "verdict": "unsupported", "tool_supported": None,
                                   "best_coverage": 0.0, "evidence": [], "quote": "", "missing": "Previously descoped during intake",
                                   "notes": ["Preserved from the initial groundability check"]})
    ground["unsupported"] = sorted(set(ground["unsupported"] + prior_descoped))
    ground["ok"] = not ground["unsupported"]
    ground["score"] = round(sum(r["verdict"] == "supported" or bool(r["tool_supported"]) for r in ground["rows"]) / max(1, len(ground["rows"])), 2)
    req = intake.apply_guard(req, ground)
    jdump(os.path.join(out_dir, "requirements.json"), req)
    wtext(os.path.join(out_dir, "requirements.md"), intake.req_markdown(req))
    jdump(os.path.join(out_dir, "groundability.json"), ground)
    wtext(os.path.join(out_dir, "groundability.md"), intake.groundability_markdown(ground))
    name = "".join(ch if ch.isalnum() else "_" for ch in req["title"]).strip("_").lower()[:40] or "agent"
    jdump(os.path.join(out_dir, "run_meta.json"), {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "agent_model": llm.model, "judge_model": judge_llm.model if judge_llm.backend != "mock" else "mock",
                                                   "backend": llm.backend, "n_cases": n_cases, "max_iters": max_iters, "candidates": candidates, "brief": brief})
    log("[3/7] tool selection (two-key gate)")
    tools, tools_audit = generator.select_tools(llm, brief, req, docs)
    selected_names = {x["name"] for x in tools}
    # A capability marked tool-served is only supported if that tool survives the same
    # brief-evidence and necessity gates as every other tool.
    missed_tool_caps = [r["capability"] for r in ground["rows"]
                        if r["tool_supported"] and r["tool_supported"] not in selected_names]
    if missed_tool_caps:
        for cap in missed_tool_caps:
            req["must_refuse_topics"].append(f"{cap} (required tool was not safely selected; refuse rather than guess)")
            req["descoped"].append(f"{cap}  (required tool was not safely selected)")
            req["required_capabilities"] = [x for x in req["required_capabilities"] if x != cap]
            req["must_answer_topics"] = [x for x in req.get("must_answer_topics", []) if x != cap]
        ground["unsupported"] = sorted(set(ground["unsupported"] + missed_tool_caps))
        for row in ground["rows"]:
            if row["capability"] in missed_tool_caps:
                row["tool_supported"] = None
                row["notes"].append("Required tool did not pass the brief-evidence selection gate")
        ground["ok"] = False
        ground["score"] = round(sum(r["verdict"] == "supported" or bool(r["tool_supported"]) for r in ground["rows"]) / max(1, len(ground["rows"])), 2)
        jdump(os.path.join(out_dir, "requirements.json"), req)
        wtext(os.path.join(out_dir, "requirements.md"), intake.req_markdown(req))
        jdump(os.path.join(out_dir, "groundability.json"), ground)
        wtext(os.path.join(out_dir, "groundability.md"), intake.groundability_markdown(ground))
    jdump(os.path.join(out_dir, "tool_audit.json"), tools_audit)
    log(f"      tools: {[t['name'] for t in tools] or 'none'}")

    log("[4/7] eval-set generation + deterministic validation")
    gaps = [c.split("  (")[0] for c in req.get("descoped", [])]
    ev = evalgen.generate(llm, req, docs, n_cases, roundtrip=roundtrip, gaps=gaps, tools=[t["name"] for t in tools])
    jdump(os.path.join(out_dir, "eval_set.json"), ev)
    cases = ev["cases"]; dev = [c for c in cases if c["split"] == "dev"]; hold = [c for c in cases if c["split"] == "holdout"]
    log(f"      {len(cases)} cases ({ev['meta']['by_type']}); dev={len(dev)} holdout={len(hold)}; rejected={ev['meta']['rejected_by_validation']}")
    required_types = {"answerable", "out_of_scope", "ambiguous", "multi_doc"}
    missing_types = sorted(required_types - {c["type"] for c in cases})
    if len(cases) < 20 or missing_types:
        raise RuntimeError(
            f"Evaluation set rejected: {len(cases)} validated cases (minimum 20); "
            f"missing required categories: {missing_types}. Add richer documents or regenerate."
        )

    judge = Judge(judge_llm, use_llm_judge)
    cal = None
    if use_llm_judge:
        log("[5/7] judge calibration canaries")
        cal = judge.calibrate(cases)
        jdump(os.path.join(out_dir, "judge_calibration.json"), cal)
        log(f"      judge accuracy {cal['accuracy']:.0%}; LLM judge {'ON' if judge.use_llm else 'DISABLED (unreliable)'}")

    log("[6/7] prompt tournament + critic loop")
    retrieval, why = generator.retrieval_profile(docs)
    styles = list(prompts.STYLES)[:max(1, candidates)]
    cand, tournament = [], None
    for st in styles:
        if llm.budget.exceeded():
            break
        secs = generator.build_sections(llm, req, tools, st)
        d = generator.make_definition(name, req, secs, tools, retrieval, llm.model, llm.backend, st)
        d["retrieval_rationale"] = why
        res = judge.evaluate(Agent(d, llm, out_dir), dev)
        s = summarize(res)
        cand.append((s["passed"], s["refusal_acc"] or 0, -len(d["system_prompt"].split()), st, d, res))
        log(f"      candidate {st}: {s['passed']}/{s['n']} dev")
    if not cand:
        raise RuntimeError(
            "No prompt candidate could be evaluated (the budget may have been exhausted). "
            "Increase the run budget and retry; no agent definition was released."
        )
    cand.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    best = cand[0]
    tie = "none (clear winner)"
    top = [c for c in cand if c[0] == best[0] and c[1] == best[1]]
    if len(top) > 1 and judge.use_llm and judge.reliability and (judge.reliability["order_consistent_pairwise"] or 0) >= .5:
        tie = f"{len(top)} candidates tied on dev score and refusal accuracy; head-to-head pairwise judging (both orders) on disagreeing cases"
        wins = {c[3]: 0 for c in top}
        cm = {c["id"]: c for c in dev}
        for r1, r2 in zip(top[0][5], top[1][5]):
            if r1["answer"] != r2["answer"] and not r1["should_refuse"]:
                case = cm[r1["case_id"]]
                w = judge.pairwise(case["question"], case.get("key_facts", []), r1["retrieved_text"][:2500], r1["answer"], r2["answer"])
                if w == "A": wins[top[0][3]] += 1
                elif w == "B": wins[top[1][3]] += 1
        order = sorted(top[:2], key=lambda c: -wins[c[3]]); best = order[0]
        tie += f"; pairwise wins {wins}"
    elif len(top) > 1:
        tie = "tie broken by shorter prompt (fewer tokens per call)"
    tournament = {"winner": best[3], "tiebreak": tie, "candidates": [{"style": c[3], "passed": c[0], "n": len(dev), "refusal_acc": c[1], "prompt_words": -c[2]} for c in cand]}
    jdump(os.path.join(out_dir, "tournament.json"), tournament)
    initial, res0 = best[4], best[5]
    jdump(os.path.join(out_dir, "agent_definition.initial.json"), initial)
    hold_init = judge.evaluate(Agent(initial, llm, out_dir), hold) if hold else []

    final, dev_res, iters, stop = optimize(llm, judge, initial, dev, out_dir, res0, max_iters=max_iters, min_gain=min_gain, log=log)
    final["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    jdump(os.path.join(out_dir, "agent_definition.json"), final)
    for r in iters:
        jdump(os.path.join(out_dir, "iterations", f"iter_{r['iteration']}_results.json"), r["results"])
    jdump(os.path.join(out_dir, "iterations", "iter_0_results.json"), res0)
    hold_final = judge.evaluate(Agent(final, llm, out_dir), hold) if hold else []
    final_results = dev_res + hold_final
    jdump(os.path.join(out_dir, "final_results.json"), final_results)

    rows = [_stage("0: initial (" + best[3] + ")", "dev", res0)]
    for r in iters:
        rows.append(_stage(f"{r['iteration']}: {r['decision'].split(' ')[0].lower()}", "dev", r["results"]))
    rows += [_stage("initial", "holdout", hold_init), _stage("final", "holdout", hold_final), _stage("final", "all", final_results)]
    card = {"rows": rows}
    jdump(os.path.join(out_dir, "scorecard.json"), card)
    wtext(os.path.join(out_dir, "scorecard.md"), report.scorecard_md(card))
    jdump(os.path.join(out_dir, "iteration_log.json"), [{k: v for k, v in r.items() if k != "results"} for r in iters] + [{"loop_ended": stop}])
    wtext(os.path.join(out_dir, "iteration_log.md"), report.iteration_log_md(iters, stop))
    log("[7/7] honest report")
    fa = Agent(final, llm, out_dir)
    rq = retrieval_report.retrieval_metrics(fa, cases)
    jdump(os.path.join(out_dir, "retrieval_metrics.json"), rq)
    ctx = {"req": req, "ground": ground, "tools_audit": tools_audit, "evalset": ev, "tournament": tournament, "calibration": cal, "card": card, "iters": iters, "stop": stop,
           "final_results": final_results, "hold_final_s": summarize(hold_final) if hold_final else summarize(dev_res), "hold_init_s": summarize(hold_init) if hold_init else summarize(res0),
           "all_s": summarize(final_results), "failing": report.failing_rows(final_results, cases, fa),
           "bias": bias_diagnostics(final_results), "conf": calibration_table(final_results), "budget": llm.budget.snapshot(),
           "retrieval_q": rq, "top_k": final["retrieval"]["top_k"], "models": {"agent": llm.model, "judge": judge_llm.model if not llm.backend == "mock" else "mock"}}
    wtext(os.path.join(out_dir, "report.md"), report.final_report(ctx))
    wtext(os.path.join(out_dir, "prompts_used.md"), "# Prompts used by ForgeAI\n\nGeneration/eval/judge/optimizer prompts live in `forgeai/prompts.py`; snapshot of this run:\n\n```python\n" + inspect.getsource(prompts) + "\n```\n")
    jdump(os.path.join(out_dir, "budget.json"), {**llm.budget.snapshot(), "wall_seconds": round(time.time() - t_start, 1)})
    return final, ctx
