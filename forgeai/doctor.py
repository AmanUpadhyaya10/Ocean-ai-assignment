"""`forge.py doctor`: everything that can go wrong before a 40-minute build, checked in seconds, with the fix for each."""
from __future__ import annotations
import importlib, json, platform, sys, time
from .llm import LLM, BackendError, OLLAMA_DEFAULT_EMBED


def run(backend=None, model=None, judge_model=None, speed_test=True, out=print):
    results = []

    def check(name, ok, detail="", fix=""):
        results.append((name, ok, detail, fix))
        out(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" - {detail}" if detail else "") + (f"\n       fix: {fix}" if not ok and fix else ""))

    check("Python >= 3.10", sys.version_info >= (3, 10), platform.python_version(), "install Python 3.10+")
    for mod, extra in (("pypdf", "PDF documents"), ("docx", "Word documents (python-docx)"), ("streamlit", "web UI")):
        try:
            importlib.import_module(mod); check(f"package {mod}", True, extra)
        except ImportError:
            check(f"package {mod}", False, f"needed for {extra}", "pip install -r requirements.txt")
    llm = LLM(backend, model, judge_model)
    out(f"       backend={llm.backend} agent={llm.model} judge={llm.judge_model} num_ctx={llm.num_ctx}")
    try:
        llm.preflight(need_embedding=llm.backend == "ollama")
        check("backend reachable and models available", True)
    except BackendError as e:
        check("backend reachable and models available", False, str(e), "start the server / run the printed `ollama pull` command")
        return False
    if speed_test and llm.backend != "mock":
        t0 = time.time()
        try:
            o = llm.json([{"role": "user", "content": 'Reply with exactly this JSON: {"ok": true}'}], "doctor", max_tokens=20)
            dt = time.time() - t0
            check("model answers valid JSON", isinstance(o, dict) and o.get("ok") is True, f"{dt:.1f}s for the first call (includes model load)",
                  "the model may be too small/slow; try FORGE_MODEL=qwen2.5:3b-instruct")
            t1 = time.time(); llm.json([{"role": "user", "content": 'Reply with exactly this JSON: {"ok": true}'}], "doctor", max_tokens=20)
            warm = time.time() - t1
            adv = "" if warm < 20 else "slow machine: use --no-llm-judge --n-cases 20 --candidates 2 --max-iters 2"
            check("speed", warm < 60, f"{warm:.1f}s per short call once loaded", adv or "use a smaller model or --no-llm-judge")
            if warm >= 20 and warm < 60:
                out(f"       note: {adv}")
        except Exception as e:                       # noqa: BLE001 - doctor must never crash
            check("model answers valid JSON", False, str(e)[:160], "check the model name and that Ollama is not out of memory")
    bad = [r for r in results if not r[1]]
    out("\nAll checks passed - ready to build." if not bad else f"\n{len(bad)} problem(s) found - fix the items marked FAIL, then re-run `python forge.py doctor`.")
    return not bad
