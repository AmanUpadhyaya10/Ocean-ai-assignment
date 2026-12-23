import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from forgeai.agent import Agent, load_definition
from forgeai.docs import Doc, Retriever, search_diverse
from forgeai.llm import LLM
from forgeai import doctor, modelcmp, retrieval_report

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _docs():
    a = Doc("travel.md", "text", "\n\n".join(f"Hotel booking rule {i}: employees must book hotel rooms through the portal and hotel receipts are required for hotel claims number {i}." for i in range(6)))
    b = Doc("vehicle.md", "text", "Personal vehicle use for hotel visits is reimbursed at 0.45 per kilometre and hotel parking is not reimbursed.")
    return [a, b]


def test_diverse_search_keeps_a_relevant_second_document():
    ret = Retriever(_docs(), 20, 0)
    plain = [h.chunk.doc for h in ret.search("hotel receipts and vehicle reimbursement per kilometre", 3)]
    div = [h.chunk.doc for h in search_diverse(ret, "hotel receipts and vehicle reimbursement per kilometre", 3, min_cov=0.2)]
    assert "vehicle.md" in div and len(div) == 3
    assert div.count("travel.md") <= plain.count("travel.md")


def test_diverse_search_never_pulls_in_an_irrelevant_document():
    ret = Retriever(_docs(), 20, 0)
    div = [h.chunk.doc for h in search_diverse(ret, "hotel booking receipts portal", 3, min_cov=0.6)]
    assert "vehicle.md" not in div


def test_retrieval_metrics_without_any_llm():
    d = load_definition(os.path.join(ROOT, "runs_offline_mock", "hr", "agent_definition.json"))
    cases = json.load(open(os.path.join(ROOT, "runs_offline_mock", "hr", "eval_set.json")))["cases"]
    ag = Agent(d, LLM("mock"), os.path.join(ROOT, "runs_offline_mock", "hr"))
    m = retrieval_report.retrieval_metrics(ag, cases)
    assert m["n"] > 5 and 0 <= m["mrr"] <= 1 and m["fact_recall@5"] >= m["fact_recall@1"]
    assert "Retrieval quality" in retrieval_report.markdown(m, 4)


def test_doctor_reports_failure_cleanly_when_ollama_is_down():
    lines = []
    import os as _os
    _os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"
    try:
        ok = doctor.run("ollama", None, None, out=lines.append)
    finally:
        _os.environ.pop("OLLAMA_HOST")
    assert ok is False and any("ollama serve" in l for l in lines)


def test_doctor_passes_on_mock_backend():
    assert doctor.run("mock", out=lambda *_: None) is True


def test_compare_models_skips_unavailable_models(tmp_path):
    import shutil
    run = str(tmp_path / "run"); shutil.copytree(os.path.join(ROOT, "runs_offline_mock", "hr"), run)
    os.environ["OLLAMA_HOST"] = "http://127.0.0.1:9"
    try:
        md = modelcmp.compare(run, ["qwen2.5:3b-instruct"], backend="ollama", limit=3, out=lambda *_: None)
    finally:
        os.environ.pop("OLLAMA_HOST")
    assert "Skipped" in md and os.path.exists(os.path.join(run, "model_comparison.md"))
