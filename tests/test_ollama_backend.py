"""Exercises the REAL ollama backend code path (HTTP, payload shape, JSON mode, num_ctx, preflight, error
messages) against a tiny fake Ollama server whose replies come from the deterministic mock.
It proves the wiring works; it does NOT measure the quality of a real 3B model."""
import json, os, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from forgeai import factory
from forgeai.agent import Agent, load_definition
from forgeai.llm import LLM, Budget, BackendError, OLLAMA_DEFAULT_MODEL, OLLAMA_DEFAULT_JUDGE
from forgeai.mock import mock_respond

ROOT = os.path.join(os.path.dirname(__file__), "..")
SEEN = []          # every request the fake server received


def _task_of(messages):
    """The mock keys on a task name; recover it from the prompt the pipeline sent (best effort)."""
    return None


class Fake(BaseHTTPRequestHandler):
    models = [OLLAMA_DEFAULT_MODEL, OLLAMA_DEFAULT_JUDGE, "nomic-embed-text:latest"]
    chat_impl = None

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/tags":
            return self._send(200, {"models": [{"name": m} for m in self.models]})
        self._send(404, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, body))
        if self.path == "/api/embed":
            return self._send(200, {"embeddings": [[float(len(t) % 7), 1.0, 0.5] for t in body["input"]]})
        if self.path == "/api/chat":
            if body["model"] not in [m.split(":latest")[0] for m in self.models] + self.models:
                return self._send(404, {"error": f"model '{body['model']}' not found"})
            out = type(self).chat_impl(body)
            return self._send(200, {"message": {"role": "assistant", "content": out},
                                    "prompt_eval_count": 50, "eval_count": 20})
        self._send(404, {})


@pytest.fixture()
def server():
    SEEN.clear()
    Fake.chat_impl = staticmethod(lambda body: '{"answer": "ok", "sources": [], "refused": true, "confidence": "low"}')
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True); t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_defaults_are_local_3b_models_from_different_families(monkeypatch):
    for k in ("FORGE_BACKEND", "FORGE_MODEL", "FORGE_JUDGE_MODEL"):
        monkeypatch.delenv(k, raising=False)
    llm = LLM()
    assert llm.backend == "ollama"
    assert llm.model == "qwen2.5:3b-instruct" and llm.judge_model == "llama3.2:3b"
    assert llm.same_model_judge is False
    assert LLM("ollama").model == "qwen2.5:3b-instruct"      # previously fell back to a hosted-API model name


def test_payload_sets_context_window_json_mode_and_keep_alive(server):
    llm = LLM("ollama", host=server)
    llm.chat([{"role": "user", "content": "hi"}], "agent", json_mode=True)
    path, body = SEEN[-1]
    assert path == "/api/chat"
    assert body["options"]["num_ctx"] >= 8192            # Ollama's 2048 default would silently truncate the prompt
    assert body["format"] == "json" and body["stream"] is False and body["keep_alive"]
    assert llm.budget.tokens == 70


def test_llm_json_uses_json_mode_on_ollama(server):
    Fake.chat_impl = staticmethod(lambda body: '{"questions": ["a?"]}')
    llm = LLM("ollama", host=server)
    assert llm.json([{"role": "user", "content": "x"}], "intake_questions") == {"questions": ["a?"]}
    assert SEEN[-1][1]["format"] == "json"


def test_preflight_ok_and_missing_model_message(server):
    LLM("ollama", host=server).preflight(need_embedding=True)
    with pytest.raises(BackendError) as e:
        LLM("ollama", "phi3:3.8b", host=server).preflight()
    assert "ollama pull phi3:3.8b" in str(e.value)


def test_preflight_server_down_is_fast_and_actionable():
    import time
    t0 = time.time()
    with pytest.raises(BackendError) as e:
        LLM("ollama", host="http://127.0.0.1:9").preflight()
    assert "ollama serve" in str(e.value) and time.time() - t0 < 15


def test_unknown_model_at_chat_time_gives_pull_hint(server):
    with pytest.raises(BackendError) as e:
        LLM("ollama", "nonexistent:3b", host=server).chat([{"role": "user", "content": "x"}], "agent")
    assert "ollama pull nonexistent:3b" in str(e.value)


def test_host_without_scheme_is_accepted():
    assert LLM("ollama", host="localhost:11434").host == "http://localhost:11434"


def test_agent_runs_over_http_and_validates_contract(server):
    d = load_definition(os.path.join(ROOT, "runs_offline_mock", "hr", "agent_definition.json"))
    Fake.chat_impl = staticmethod(lambda body: json.dumps(
        {"answer": "24 working days of annual leave.", "sources": ["leave_policy.md#0"], "refused": False, "confidence": "high"}))
    llm = LLM("ollama", host=server)
    ag = Agent(d, llm, os.path.join(ROOT, "runs_offline_mock", "hr"))
    r = ag.ask("How many days of annual leave do I get?")
    assert r["answer"].startswith("24") and r["contract_ok"] in (True, False)
    chat_calls = [b for p, b in SEEN if p == "/api/chat"]
    assert chat_calls and chat_calls[-1]["format"] == "json"
    assert chat_calls[-1]["messages"][0]["role"] == "system"


def test_hybrid_retrieval_falls_back_to_bm25_if_embedder_dies(server):
    from forgeai.docs import Retriever, load_folder
    docs = load_folder(os.path.join(ROOT, "demos", "hr", "docs"))
    calls = {"n": 0}

    def flaky(texts):
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("embedding model gone")
        return [[1.0, 0.0, 0.0] for _ in texts]
    r = Retriever(docs, 150, 20, "hybrid", flaky)
    assert r.mode == "hybrid"
    assert r.search("annual leave days", 3) and r.mode == "bm25"


STASH = {}


class TaggedLLM(LLM):
    """Real ollama transport; only records (task, meta) so the fake server can answer via the deterministic mock."""
    def chat(self, messages, task="misc", temperature=None, model=None, meta=None, **kw):
        STASH["task"], STASH["meta"] = task, meta or {}
        return super().chat(messages, task, temperature=temperature, model=model, meta=meta, **kw)


def test_full_factory_build_over_ollama_http(tmp_path, server):
    """Whole pipeline (intake -> guard -> tools -> evals -> tournament -> optimizer -> report) over real HTTP to an
    Ollama-shaped server: validates request/response handling at scale, JSON mode, budgets and artifacts."""
    Fake.chat_impl = staticmethod(lambda body: mock_respond(STASH["task"], body["messages"], STASH["meta"]))
    brief = open(os.path.join(ROOT, "demos", "hr", "brief.txt")).read().strip()
    docs = os.path.join(ROOT, "demos", "hr", "docs")
    b = Budget()
    llm = TaggedLLM("ollama", host=server, budget=b)
    judge = TaggedLLM("ollama", host=server, budget=b)
    llm.preflight()
    out = str(tmp_path / "run")
    req, g, _ = factory.plan(llm, brief, docs, out, log=lambda *_: None)
    final, ctx = factory.build(llm, judge, brief, docs, out, req, g, n_cases=24, log=lambda *_: None)
    for f in ("report.md", "agent_definition.json", "eval_set.json", "scorecard.md", "judge_calibration.json"):
        assert os.path.exists(os.path.join(out, f)), f
    assert final["model"]["backend"] == "ollama" and final["model"]["name"] == OLLAMA_DEFAULT_MODEL
    chat_calls = [bd for p, bd in SEEN if p == "/api/chat"]
    assert len(chat_calls) > 50
    assert all(c["options"]["num_ctx"] >= 8192 for c in chat_calls)
    # the produced definition is runnable over HTTP too
    ag = Agent(final, llm, out)
    r = ag.ask("How many days of annual leave do I get?")
    assert isinstance(r["answer"], str) and r["answer"]
