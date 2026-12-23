import json
import os
import pytest

from forgeai import factory, compare
from forgeai.agent import Agent
from forgeai.docs import load_folder
from forgeai.judge import Judge
from forgeai.llm import LLM


class ToolRequestLLM:
    model = "test"

    def chat(self, *args, **kwargs):
        return json.dumps({"tool": "not_attached", "args": {}})


class CalculatorLLM:
    model = "test"

    def __init__(self):
        self.calls = 0

    def chat(self, *args, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return json.dumps({"tool": "calculator", "args": {"expression": "2+2"}})
        return json.dumps({"answer": "The total is 4.", "sources": ["tool:calculator"],
                           "refused": False, "confidence": "high"})


def test_factory_rejects_less_than_20_cases_and_more_than_three_iterations():
    with pytest.raises(ValueError, match="at least 20"):
        factory.build(None, None, "", "", "", {}, {}, n_cases=19)
    with pytest.raises(ValueError, match="maximum of 3"):
        factory.build(None, None, "", "", "", {}, {}, n_cases=20, max_iters=4)


def test_invalid_tool_call_is_not_returned_as_a_valid_answer():
    definition = {
        "retrieval": {"chunk_words": 100, "overlap": 0, "retriever": "bm25", "top_k": 3,
                      "query_rewrite": False, "min_coverage": 0},
        "model": {"temperature": 0.1},
        "tools": [],
        "prompt_sections": {},
        "system_prompt": "You are a test agent.",
        "output_contract": {"max_words": 120},
    }
    agent = Agent(definition, ToolRequestLLM(), docs=[])
    result = agent.ask("Please look up a part.")
    assert result["refused"] is True
    assert result["contract_ok"] is False
    assert "safely" in result["answer"]


def test_answer_without_required_source_citation_fails():
    case = {
        "id": "ans-01", "type": "answerable", "question": "How much annual leave?",
        "should_refuse": False, "key_facts": ["24 working days"],
        "expected_sources": ["leave_policy.md"],
    }
    result = {
        "answer": "Staff receive 24 working days of annual leave.",
        "sources": [], "refused": False, "contract_ok": True,
        "retrieved_ids": ["leave_policy.md#0"],
        "retrieved_text": "Staff receive 24 working days of annual leave.",
        "tool_outputs": [], "tool_calls": [], "confidence": "high",
    }
    scored = Judge(LLM("mock"), use_llm=False).score(case, result)
    assert scored["checks"]["citation_ok"] is False
    assert scored["passed"] is False


def test_same_family_judge_is_not_reported_as_independent():
    same = LLM("ollama", "llama3.1:8b", "llama3.2:3b")
    different = LLM("ollama", "qwen2.5:3b", "llama3.2:3b")
    assert same.same_model_judge is True
    assert different.same_model_judge is False


def test_nested_documents_are_loaded(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "policy.md").write_text("# Leave\\n\\nAnnual leave is 24 days.", encoding="utf-8")
    docs = load_folder(str(tmp_path))
    assert len(docs) == 1
    assert docs[0].name == "nested/policy.md"


def test_regression_mode_creates_output_parent_directory(tmp_path):
    root = os.path.dirname(os.path.dirname(__file__))
    run_dir = os.path.join(root, "runs_offline_mock", "hr")
    docs_dir = os.path.join(root, "demos", "hr", "docs")
    out_dir = tmp_path / "fresh_regression_output"
    llm = LLM("mock")
    report = compare.regress(llm, llm, run_dir, docs_dir, out_dir=str(out_dir), use_llm_judge=False)
    assert "Regression report" in report
    assert (out_dir / "regression.json").exists()



def test_tool_result_can_be_cited_as_a_source():
    definition = {
        "retrieval": {"chunk_words": 100, "overlap": 0, "retriever": "bm25", "top_k": 3,
                      "query_rewrite": False, "min_coverage": 0.99},
        "model": {"temperature": 0.1},
        "tools": [{"name": "calculator"}],
        "prompt_sections": {},
        "system_prompt": "You are a test agent.",
        "output_contract": {"max_words": 120},
    }
    agent = Agent(definition, CalculatorLLM(), docs=[])
    result = agent.ask("Calculate two plus two.")
    assert result["tool_calls"][0]["tool"] == "calculator"
    assert result["sources"] == ["tool:calculator"]
    assert result["contract_ok"] is True



def test_calculator_rejects_non_finite_and_excessive_results():
    from forgeai.tools import safe_calc
    with pytest.raises(ValueError):
        safe_calc("1e309")
    with pytest.raises(ValueError):
        safe_calc("999999999999999999999999999999")
    with pytest.raises(ValueError):
        safe_calc(" + ".join(["1"] * 40))



def test_unrelated_attached_tool_does_not_bypass_refusal_gate():
    definition = {
        "retrieval": {"chunk_words": 100, "overlap": 0, "retriever": "bm25", "top_k": 3,
                      "query_rewrite": False, "min_coverage": 0.99},
        "model": {"temperature": 0.1},
        "tools": [{"name": "calculator"}],
        "prompt_sections": {},
        "system_prompt": "You are a test agent.",
        "output_contract": {"max_words": 120},
    }
    agent = Agent(definition, ToolRequestLLM(), docs=[])
    result = agent.ask("Who won the football world cup?")
    assert result["gated"] is True
    assert result["refused"] is True



def test_requirements_string_fields_are_normalized_to_single_items():
    from forgeai.intake import make_requirements
    from forgeai.docs import Doc

    class RequirementsLLM:
        def json(self, *args, **kwargs):
            return {
                "title": "HR", "scope": "HR leave", "audience": "staff",
                "must_answer_topics": "annual leave",
                "must_refuse_topics": "payroll tax",
                "required_capabilities": "annual leave",
                "assumptions": "assume English",
            }

    req = make_requirements(RequirementsLLM(), "HR leave", [Doc("policy.md", "text", "Annual leave is 24 days.")], [])
    assert req["must_answer_topics"] == ["annual leave"]
    assert req["must_refuse_topics"] == ["payroll tax"]
    assert req["required_capabilities"] == ["annual leave"]


def test_tool_selection_rejects_string_false_boolean():
    """Malformed booleans from the model are never coerced: the string "true" must not attach a tool on its own."""
    from forgeai.generator import select_tools

    class MalformedToolLLM:
        def json(self, *args, **kwargs):
            return {"needed": "true", "evidence": "summarise", "why": "malformed boolean"}

    tools, audit = select_tools(MalformedToolLLM(), "Please summarise the policy for staff.", {
        "required_capabilities": ["summarise policy"], "must_answer_topics": [], "scope": "policy"
    }, [])
    assert tools == []
    assert all(not item["attached"] for item in audit)


def test_groundability_rejects_unknown_verdict_values():
    from forgeai.intake import check_groundability
    from forgeai.docs import Doc

    class InvalidVerdictLLM:
        def json(self, *args, **kwargs):
            return {"verdict": "maybe", "quote": "Annual leave is 24 days.", "missing": ""}

    result = check_groundability(
        InvalidVerdictLLM(),
        {"required_capabilities": ["annual leave"], "must_answer_topics": [], "must_refuse_topics": []},
        [Doc("policy.md", "text", "Annual leave is 24 days.")],
        log=lambda *_: None,
    )
    assert result["unsupported"] == ["annual leave"]
