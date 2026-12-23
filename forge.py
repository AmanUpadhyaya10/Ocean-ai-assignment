#!/usr/bin/env python3
"""ForgeAI CLI.  python forge.py build|chat|regress|baseline ...   (see README)"""
import argparse, json, os, sys
from forgeai.agent import Agent, load_definition
from forgeai.llm import LLM, Budget, BackendError
from forgeai import factory, intake, compare, doctor, modelcmp


def mk_llms(a):
    b = Budget(a.budget_tokens, int(a.budget_minutes * 60))
    llm = LLM(a.backend, a.model, a.judge_model, budget=b)
    judge = LLM(a.backend, a.model, a.judge_model, budget=b)
    return llm, judge


def common(p):
    p.add_argument("--backend", default=None, help="ollama (local, default) | openai (hosted, OpenAI-compatible) | mock (offline test stub). Default: $FORGE_BACKEND or ollama")
    p.add_argument("--model", default=None, help="agent/factory model (default qwen2.5:3b-instruct on ollama)")
    p.add_argument("--judge-model", default=None, help="DIFFERENT family recommended (default llama3.2:3b on ollama; self-preference defence)")
    p.add_argument("--budget-tokens", type=int, default=800_000)
    p.add_argument("--budget-minutes", type=float, default=120)
    p.add_argument("--no-llm-judge", action="store_true", help="deterministic checks only")


def read_brief(s):
    return open(s[1:], encoding="utf-8").read().strip() if s.startswith("@") else s


def main():
    ap = argparse.ArgumentParser(prog="forge")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="brief + docs -> tested agent + report"); common(b)
    b.add_argument("--brief", required=True, help="text or @file"); b.add_argument("--docs", required=True); b.add_argument("--out", required=True)
    b.add_argument("--interview", choices=["auto", "ask"], default="auto", help="ask = CLI dialogue (max 5 questions); auto = unattended, assumptions recorded")
    b.add_argument("--answers", help="JSON list of answers for a scripted interview")
    b.add_argument("--approve", action="store_true", help="human checkpoint: approve/edit requirements before generation")
    b.add_argument("--strict", action="store_true", help="halt if the guard finds ungroundable asks")
    b.add_argument("--n-cases", type=int, default=30); b.add_argument("--max-iters", type=int, default=3); b.add_argument("--candidates", type=int, default=3)
    b.add_argument("--no-roundtrip", action="store_true")
    c = sub.add_parser("chat", help="chat with any produced definition"); common(c)
    c.add_argument("definition"); c.add_argument("--once", help="ask one question and exit"); c.add_argument("--debug", action="store_true")
    r = sub.add_parser("regress", help="documents changed: re-run old eval set"); common(r)
    r.add_argument("run"); r.add_argument("--new-docs", required=True)
    h = sub.add_parser("baseline", help="factory vs hand-written agent vs extractive floor"); common(h)
    h.add_argument("run"); h.add_argument("--human", required=True)
    dr = sub.add_parser("doctor", help="check Python packages, Ollama, models and speed before a long build"); common(dr)
    dr.add_argument("--no-speed-test", action="store_true")
    mc = sub.add_parser("compare-models", help="same saved agent + frozen eval set, several models (fair model comparison)"); common(mc)
    mc.add_argument("run"); mc.add_argument("--models", required=True, help="comma-separated, e.g. qwen2.5:3b-instruct,llama3.2:3b,phi3:3.8b")
    mc.add_argument("--split", choices=["all", "dev", "holdout"], default="all"); mc.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.cmd == "doctor":
        sys.exit(0 if doctor.run(a.backend, a.model, a.judge_model, speed_test=not a.no_speed_test) else 1)
    if a.cmd == "compare-models":
        print(modelcmp.compare(a.run, [m.strip() for m in a.models.split(",") if m.strip()], a.backend, a.split, a.limit)); return
    llm, judge_llm = mk_llms(a)
    if a.cmd != "chat":                       # chat checks the definition's own model below
        llm.preflight(need_judge=not a.no_llm_judge)

    if a.cmd == "build":
        brief = read_brief(a.brief)
        answers = json.load(open(a.answers)) if a.answers else None
        ask_fn = (lambda q: input(f"\n? {q}\n> ")) if a.interview == "ask" else None
        req, g, halted = factory.plan(llm, brief, a.docs, a.out, answers, ask_fn, a.strict)
        if a.approve:
            while True:
                print("\n" + intake.req_markdown(req) + "\n" + open(os.path.join(a.out, "groundability.md"), encoding="utf-8").read())
                k = input("[a]pprove / [e]dit (opens requirements.json to edit, press Enter after saving) / [q]uit > ").strip().lower()
                if k == "e":
                    input(f"Edit {os.path.join(a.out, 'requirements.json')} then press Enter...")
                    req = json.load(open(os.path.join(a.out, "requirements.json")))
                    factory.wtext(os.path.join(a.out, "requirements.md"), intake.req_markdown(req))
                elif k == "q":
                    sys.exit("aborted at checkpoint")
                else:
                    break
            factory.jdump(os.path.join(a.out, "requirements.approved.json"), req)
        if halted:
            sys.exit(f"HALTED by groundability guard (--strict): {g['unsupported']}. See {a.out}/groundability.md")
        final, ctx = factory.build(llm, judge_llm, brief, a.docs, a.out, req, g, a.n_cases, a.max_iters, a.candidates, not a.no_llm_judge, not a.no_roundtrip)
        print(f"\nDone. Agent: {a.out}/agent_definition.json\nReport: {a.out}/report.md")
    elif a.cmd == "chat":
        d = load_definition(a.definition)
        if a.model:
            d["model"]["name"] = a.model; d["model"]["pin"] = True
        llm.backend = a.backend or os.getenv("FORGE_BACKEND") or d["model"].get("backend") or llm.backend
        if a.model:
            llm.model = a.model
        elif llm.backend == d["model"].get("backend"):
            llm.model = d["model"]["name"]       # same backend the agent was built on -> use its model
        # else: keep the backend's default (e.g. a definition built on a hosted model, now run locally)
        d["model"]["name"] = llm.model
        llm.judge_model = llm.model              # no judge in chat
        llm.preflight(need_embedding=d["retrieval"].get("retriever") == "hybrid", need_judge=False)
        ag = Agent(d, llm, os.path.dirname(os.path.abspath(a.definition)))
        hist = []
        def turn(q):
            r = ag.ask(q, hist)
            print(f"\n{r['answer']}")
            if r["sources"]: print(f"  sources: {', '.join(r['sources'])}   confidence: {r['confidence']}")
            if r["tool_calls"]: print(f"  tools: {r['tool_calls']}")
            if a.debug: print(f"  [coverage={r['top_coverage']} gated={r['gated']} retrieved={r['retrieved_ids']}]")
            hist.extend([{"role": "user", "content": q}, {"role": "assistant", "content": r["answer"]}])
        if a.once: return turn(a.once)
        print(f"{d['requirements']['title']} - type 'exit' to quit")
        while True:
            q = input("\nyou> ").strip()
            if q.lower() in ("exit", "quit", ""): break
            turn(q)
    elif a.cmd == "regress":
        print(compare.regress(llm, judge_llm, a.run, a.new_docs, use_llm_judge=not a.no_llm_judge))
    elif a.cmd == "baseline":
        print(compare.baseline(llm, judge_llm, a.run, a.human, use_llm_judge=not a.no_llm_judge))


if __name__ == "__main__":
    try:
        main()
    except BackendError as e:
        sys.exit(f"ERROR: {e}")