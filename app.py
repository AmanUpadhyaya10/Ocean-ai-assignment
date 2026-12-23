"""ForgeAI web UI (Streamlit):  streamlit run app.py
Tabs: Build (interview -> guard -> human checkpoint -> factory) | Chat (any definition) | Artifacts | Maintain (regression / baseline)."""
import glob, json, os, shutil, tempfile, time
import streamlit as st
from forgeai import compare, factory, intake
from forgeai.agent import Agent, load_definition
from forgeai.docs import load_folder
from forgeai.llm import LLM, Budget, BackendError

for _k in ("FORGE_BACKEND", "FORGE_API_KEY", "FORGE_BASE_URL", "FORGE_MODEL", "FORGE_JUDGE_MODEL", "OLLAMA_HOST", "FORGE_NUM_CTX"):
    try:
        if _k in st.secrets: os.environ.setdefault(_k, str(st.secrets[_k]))
    except Exception:
        pass
st.set_page_config(page_title="ForgeAI - the agent that builds agents", page_icon="🔨", layout="wide")
st.title("🔨 ForgeAI - the agent that builds agents")
ss = st.session_state
RUNS = os.path.join(os.path.dirname(__file__), "runs")

with st.sidebar:
    st.header("Models & budget")
    _opts = ["ollama", "openai", "mock"]
    _def = os.getenv("FORGE_BACKEND", "ollama")
    backend = st.selectbox("Backend", _opts, index=_opts.index(_def) if _def in _opts else 0,
                           help="ollama = local ~3B models (default) | openai = hosted OpenAI-compatible API | mock = offline stub for UI testing")
    default_agent = os.getenv("FORGE_MODEL") or ("qwen2.5:3b-instruct" if backend == "ollama" else "mock" if backend == "mock" else "llama-3.1-8b-instant")
    default_judge = os.getenv("FORGE_JUDGE_MODEL") or ("llama3.2:3b" if backend == "ollama" else "mock" if backend == "mock" else "llama-3.3-70b-versatile")
    model = st.text_input("Agent / factory model", value=default_agent, key=f"agent_model_{backend}")
    jmodel = st.text_input("Judge model (use a DIFFERENT family)", value=default_judge, key=f"judge_model_{backend}")
    n_cases = st.slider("Eval cases", 20, 60, 30); iters = st.slider("Max iterations", 1, 3, 3); cands = st.slider("Prompt candidates", 1, 3, 3)
    tok_budget = st.number_input("Token budget", 50_000, 5_000_000, 800_000, 50_000); min_budget = st.number_input("Time budget (min)", 1, 600, 120)
    use_judge = st.checkbox("LLM judge (else deterministic only)", True)


def llms():
    b = Budget(int(tok_budget), int(min_budget * 60))
    a, j = LLM(backend, model, jmodel, budget=b), LLM(backend, model, jmodel, budget=b)
    try:
        a.preflight(need_judge=use_judge)
    except BackendError as e:
        st.error(str(e)); st.stop()
    return a, j


with st.sidebar:
    if st.button("Check backend"):
        try:
            LLM(backend, model, jmodel).preflight(need_judge=use_judge); st.success("Backend and models are ready.")
        except BackendError as e:
            st.error(str(e))


t_build, t_chat, t_art, t_maint = st.tabs(["1 · Build", "2 · Chat with an agent", "3 · Artifacts", "4 · Maintain"])

with t_build:
    c1, c2 = st.columns(2)
    brief = c1.text_area("One-paragraph brief", height=140, placeholder="I need an assistant that answers HR policy questions for shore staff ...")
    up = c2.file_uploader("Knowledge documents (.md .txt .csv .pdf .docx)", accept_multiple_files=True)
    demo = c2.selectbox("...or use a bundled demo", ["(none)", "hr", "ships"])
    if demo != "(none)" and not up and c2.button("Load demo brief"):
        ss["brief_demo"] = open(f"demos/{demo}/brief.txt").read().strip()
    if ss.get("brief_demo") and not brief:
        c1.info("Demo brief: " + ss["brief_demo"]); brief = ss["brief_demo"]
    if st.button("① Inspect documents & interview me", disabled=not brief or not (up or demo != "(none)")):
        run = os.path.join(RUNS, time.strftime("ui_%Y%m%d_%H%M%S")); os.makedirs(run, exist_ok=True)
        src = os.path.join(run, "_upload")
        if up:
            os.makedirs(src, exist_ok=True)
            allowed_exts = {".md", ".txt", ".csv", ".pdf", ".docx"}
            for f in up:
                safe_name = os.path.basename(str(f.name).replace("\\", "/"))
                ext = os.path.splitext(safe_name)[1].lower()
                if not safe_name or safe_name.startswith(".") or ext not in allowed_exts:
                    st.error(f"Unsupported or unsafe upload filename: {f.name}")
                    st.stop()
                if int(getattr(f, "size", 0)) > 25 * 1024 * 1024:
                    st.error(f"{safe_name} exceeds the 25 MB per-file upload limit.")
                    st.stop()
                target = os.path.abspath(os.path.join(src, safe_name))
                if os.path.commonpath([os.path.abspath(src), target]) != os.path.abspath(src):
                    st.error(f"Unsafe upload path: {f.name}")
                    st.stop()
                if os.path.exists(target):
                    stem, suffix = os.path.splitext(safe_name)
                    index = 2
                    while os.path.exists(os.path.join(src, f"{stem}_{index}{suffix}")):
                        index += 1
                    target = os.path.join(src, f"{stem}_{index}{suffix}")
                with open(target, "wb") as dst:
                    dst.write(f.getbuffer())
        else:
            src = f"demos/{demo}/docs"
        llm, _ = llms()
        with st.spinner("Reading documents, drafting questions..."):
            ss.pop("done", None); ss.pop("ground", None)
        ss.update(run=run, src=src, brief=brief, questions=intake.ask_questions(llm, brief, load_folder(src)), req=None)
    if ss.get("questions") is not None and ss.get("req") is None:
        st.subheader("Clarifying questions (max 5 - leave blank to let ForgeAI assume defaults)")
        ans = [st.text_input(q, key=f"a{i}") for i, q in enumerate(ss["questions"])]
        if st.button("② Write requirements & run groundability guard"):
            llm, _ = llms()
            with st.spinner("Drafting requirements, checking the documents can support them..."):
                req, g, halted = factory.plan(llm, ss["brief"], ss["src"], ss["run"], answers=ans, questions=ss["questions"])
            ss.update(req=req, ground=g)
    if ss.get("req"):
        g = ss["ground"]
        st.subheader("Groundability guard")
        (st.success if g["ok"] else st.warning)(f"{g['score']:.0%} of required capabilities supported" + ("" if g["ok"] else f" - GAPS (descoped to refusals): {g['unsupported']}"))
        st.dataframe([{k: r[k] for k in ("capability", "verdict", "tool_supported", "best_coverage")} for r in g["rows"]], use_container_width=True)
        st.subheader("Human checkpoint - edit the requirements, then approve")
        edited = st.text_area("requirements.json", json.dumps(ss["req"], indent=2), height=320)
        if st.button("③ Approve & build the agent", type="primary"):
            try:
                req = json.loads(edited)
            except Exception as e:
                st.error(f"Invalid JSON: {e}"); st.stop()
            factory.jdump(os.path.join(ss["run"], "requirements.approved.json"), req)
            llm, jl = llms(); box = st.status("Running the factory...", expanded=True)
            final, ctx = factory.build(llm, jl, ss["brief"], ss["src"], ss["run"], req, g, n_cases, iters, cands, use_judge, log=lambda m: box.write(m))
            box.update(label="Done", state="complete"); ss["done"] = ss["run"]
    if ss.get("done"):
        st.success(f"Built: {ss['done']}"); st.markdown(open(os.path.join(ss["done"], "report.md"), encoding="utf-8").read())

with t_chat:
    defs = sorted(glob.glob(os.path.join(RUNS, "*", "agent_definition.json")))
    path = st.selectbox("Agent definition", defs) if defs else st.text_input("Path to agent_definition.json")
    if path and os.path.exists(path):
        d = load_definition(path); st.caption(f"{d['requirements']['title']} | tools: {[t['name'] for t in d['tools']] or 'none'} | retrieval: {d['retrieval']}")
        if ss.get("chat_path") != path: ss.update(chat_path=path, hist=[], agent=None)
        if ss.get("agent") is None:
            l, _ = llms(); ss["agent"] = Agent(d, l, os.path.dirname(path))
        for m in ss["hist"]:
            with st.chat_message(m["role"]): st.write(m["content"])
        q = st.chat_input("Ask the agent...")
        if q:
            with st.chat_message("user"): st.write(q)
            r = ss["agent"].ask(q, ss["hist"])
            with st.chat_message("assistant"):
                st.write(r["answer"]); st.caption(f"sources: {r['sources']} · confidence: {r['confidence']} · coverage {r['top_coverage']}" + (" · gated refusal" if r["gated"] else ""))
                if r["tool_calls"]: st.code(json.dumps(r["tool_calls"]))
            ss["hist"] += [{"role": "user", "content": q}, {"role": "assistant", "content": r["answer"]}]

with t_art:
    runs = sorted(glob.glob(os.path.join(RUNS, "*", "report.md")))
    if runs:
        rd = os.path.dirname(st.selectbox("Run", runs))
        for name, label in (("report.md", "Report"), ("scorecard.md", "Scorecard"), ("iteration_log.md", "Iteration log"), ("groundability.md", "Groundability"), ("requirements.md", "Requirements"), ("tournament.json", "Tournament"), ("judge_calibration.json", "Judge calibration"), ("eval_set.json", "Eval set"), ("agent_definition.json", "Agent definition")):
            p = os.path.join(rd, name)
            if os.path.exists(p):
                with st.expander(label, expanded=name == "report.md"):
                    (st.markdown if name.endswith(".md") else st.json)(open(p, encoding="utf-8").read() if name.endswith(".md") else json.load(open(p, encoding="utf-8")))
    else:
        st.info("No runs yet.")

with t_maint:
    runs = sorted(glob.glob(os.path.join(RUNS, "*", "final_results.json")))
    if runs:
        rd = os.path.dirname(st.selectbox("Run to maintain", runs))
        st.subheader("Regression mode - documents changed")
        nd = st.text_input("Folder with the changed documents")
        if st.button("Run regression") and os.path.isdir(nd):
            l, jl = llms(); st.markdown(compare.regress(l, jl, rd, nd, use_llm_judge=use_judge))
        st.subheader("Factory vs human baseline")
        hp = st.text_input("Hand-written definition JSON", "demos/hr/human_baseline.json")
        if st.button("Compare") and os.path.exists(hp):
            l, jl = llms(); st.markdown(compare.baseline(l, jl, rd, hp, use_llm_judge=use_judge))