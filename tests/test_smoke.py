"""Offline end-to-end test: runs the whole factory on BOTH demos with the deterministic mock backend.
This validates orchestration, artifacts and safety gates - not model quality (that needs a real run)."""
import json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from forgeai import factory
from forgeai.llm import LLM, Budget
from forgeai.tools import safe_calc

ROOT = os.path.join(os.path.dirname(__file__), "..", "demos")
ARTIFACTS = ["requirements.json", "requirements.md", "groundability.json", "groundability.md", "tool_audit.json", "eval_set.json", "tournament.json",
             "agent_definition.initial.json", "agent_definition.json", "iteration_log.md", "iteration_log.json", "scorecard.json", "scorecard.md", "report.md", "final_results.json", "prompts_used.md"]


def run(demo, out):
    b = Budget()
    llm = LLM("mock", budget=b)
    brief = open(os.path.join(ROOT, demo, "brief.txt")).read().strip()
    docs = os.path.join(ROOT, demo, "docs")
    req, g, _ = factory.plan(llm, brief, docs, out, log=lambda *_: None)
    final, ctx = factory.build(llm, LLM("mock", budget=b), brief, docs, out, req, g, n_cases=30, log=lambda *_: None)
    return req, g, final, ctx


def test_json_shape_normalisation():
    from forgeai.llm import as_dict, extract_json
    assert as_dict(extract_json('[{"question": "q?"}]')) == {"question": "q?"}
    assert as_dict(extract_json('Sure! ```json\n[{"a": 1}, {"a": 2}]\n```'))["a"] == 1
    assert as_dict(["x?", "y?"])["questions"] == ["x?", "y?"]
    assert as_dict("nope") is None and as_dict([]) is None and as_dict([1, 2]) is None


def test_calc():
    assert safe_calc("12*412.5*(1-5%)+350") == 5052.5
    try:
        safe_calc("__import__('os').system('ls')"); assert False
    except Exception:
        pass


def test_hr():
    out = tempfile.mkdtemp()
    req, g, final, ctx = run("hr", out)
    assert all(os.path.exists(os.path.join(out, a)) for a in ARTIFACTS), [a for a in ARTIFACTS if not os.path.exists(os.path.join(out, a))]
    assert any("payroll" in c.lower() for c in g["unsupported"]), g          # groundability guard flags the gap
    assert not final["tools"], final["tools"]                                 # HR agent must not get weather/calculator tools
    ev = json.load(open(os.path.join(out, "eval_set.json")))
    assert len(ev["cases"]) >= 20 and {"answerable", "out_of_scope", "ambiguous"} <= set(c["type"] for c in ev["cases"])
    assert len(json.load(open(os.path.join(out, "requirements.json")))["interview"]) <= 5
    assert any("payroll" in m.lower() for m in req["must_refuse_topics"])


def test_ships():
    out = tempfile.mkdtemp()
    req, g, final, ctx = run("ships", out)
    names = {t["name"] for t in final["tools"]}
    assert "open_meteo_weather" in names and "calculator" in names and "csv_lookup" in names, names
    assert "current_date" not in names, names


if __name__ == "__main__":
    test_json_shape_normalisation(); test_calc(); test_hr(); test_ships(); print("ALL SMOKE TESTS PASSED")