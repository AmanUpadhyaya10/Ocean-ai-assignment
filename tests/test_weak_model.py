"""Simulates the failure modes of a real ~3B model (seen in a live run): paraphrased 'verbatim' facts, paraphrased
quotes with a wrong verdict, failed rewrites. The factory must still produce >=20 validated cases of every required
type, and the groundability guard must still flag the genuinely unsupported ask (payroll tax) for the HR demo."""
import json, os, re, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from forgeai import factory
from forgeai.llm import LLM, Budget, extract_json
from forgeai.textutil import snap_span, snap_sentence

ROOT = os.path.join(os.path.dirname(__file__), "..")


class WeakLLM(LLM):
    def chat(self, messages, task="misc", **kw):
        out = super().chat(messages, task, **kw)
        o = extract_json(out)
        if task == "evalgen_answerable" and isinstance(o, dict):
            # paraphrase every fact: drop a word, change case, add filler
            def drop_middle(f):                                   # "24 working days" -> "24 days"
                w = str(f).split()
                if len(w) == 1 and w[0].isdigit():
                    return w[0] + " days"                         # "24" -> "24 days" (passage says "24 working days")
                return " ".join(w[:1] + w[2:]) if len(w) >= 3 else str(f)
            o["key_facts"] = [drop_middle(f).upper() for f in o.get("key_facts", [])]
            return json.dumps(o)
        if task == "cap_verify" and isinstance(o, dict):
            o["quote"] = "roughly: " + str(o.get("quote", ""))[:60].lower()          # not verbatim
            if o.get("verdict") == "supported":
                o["verdict"] = "unsupported"                                          # wrong verdict half the time
            return json.dumps(o)
        if task == "evalgen_ambiguous":
            return "{}"
        return out


def test_snap_helpers():
    p = "Staff receive 24 working days of paid annual leave per calendar year, accrued at 2 days per month."
    assert snap_span("24 days", p) == "24 working days"
    assert snap_span("48 days", p) is None                  # a number that is not there is never snapped
    assert snap_span("totally unrelated thing", p) is None
    assert snap_sentence("staff receive 24 working days paid annual leave", [p + " Other text."]).startswith("Staff receive")
    assert snap_sentence("payroll tax filing deadlines", [p]) is None


@pytest.mark.parametrize("demo", ["hr", "ships"])
def test_factory_survives_weak_model_outputs(tmp_path, demo):
    brief = open(os.path.join(ROOT, "demos", demo, "brief.txt")).read().strip()
    docs = os.path.join(ROOT, "demos", demo, "docs")
    b = Budget()
    llm, judge = WeakLLM("mock", budget=b), WeakLLM("mock", budget=b)
    out = str(tmp_path / demo)
    req, g, _ = factory.plan(llm, brief, docs, out, log=lambda *_: None)
    final, ctx = factory.build(llm, judge, brief, docs, out, req, g, n_cases=30, log=lambda *_: None)
    ev = ctx["evalset"]
    types = {c["type"] for c in ev["cases"]}
    assert len(ev["cases"]) >= 20 and {"answerable", "out_of_scope", "ambiguous", "multi_doc"} <= types
    for c in ev["cases"]:                                    # every kept fact is still verbatim in its source passage
        if c["type"] in ("answerable", "multi_doc"):
            from forgeai.textutil import norm
            src = " ".join(p["text"] for p in c["provenance"]["passages"])
            assert all(f" {norm(f)} " in f" {norm(src)} " for f in c["key_facts"])
    if demo == "hr":
        assert any("payroll" in x.lower() for x in req.get("descoped", []) + req.get("must_refuse_topics", []))


# ---------------------------------------------------------------- citation handling (from the first real 3B run)
from forgeai.agent import Agent, load_definition, normalise_sources


class _Chunk:
    def __init__(self, id, text): self.id, self.text = id, text


class _Hit:
    def __init__(self, id, text): self.chunk = _Chunk(id, text)


HITS = [_Hit("leave_policy.md#1", "Employees receive 10 days of fully paid sick leave per calendar year."),
        _Hit("leave_policy.md#2", "Annual leave is 24 working days. Up to 5 unused days may be carried over."),
        _Hit("travel.md#0", "Flights must be booked 14 days before departure through the Navis portal.")]


@pytest.mark.parametrize("raw,expected", [
    (["[leave_policy.md#1]"], ["leave_policy.md#1"]),                  # brackets
    (["LEAVE_POLICY.MD#1"], ["leave_policy.md#1"]),                    # case
    (["leave_policy.md"], ["leave_policy.md#1"]),                      # doc only -> chunk that supports the answer
    (["leave_policy.md#9"], ["leave_policy.md#1"]),                    # wrong chunk number, right document
    (["source: travel.md#0"], ["travel.md#0"]),
])
def test_sloppy_citations_are_mapped_to_real_chunks(raw, expected):
    src, repaired = normalise_sources(raw, "Employees get 10 days of fully paid sick leave per calendar year.", HITS, False)
    assert src == expected


def test_missing_citation_is_repaired_only_when_chunk_verifiably_supports_answer():
    src, rep = normalise_sources([], "Employees get 10 days of fully paid sick leave per calendar year.", HITS, False)
    assert rep and src[0] == "leave_policy.md#1"
    src, rep = normalise_sources([], "Employees get 99 days of paid sick leave.", HITS, False)   # number not in any chunk
    assert src == [] and not rep


def test_invented_citation_replaced_only_if_answer_is_verifiably_supported():
    src, rep = normalise_sources(["hr_handbook_2031.pdf#4"], "Employees get 10 days of fully paid sick leave per calendar year.", HITS, False)
    assert rep and src == ["leave_policy.md#1"]                       # answer verified in a retrieved chunk -> valid pointer
    src, rep = normalise_sources(["hr_handbook_2031.pdf#4"], "Employees get 77 days of sabbatical.", HITS, False)
    assert src == ["hr_handbook_2031.pdf#4"] and not rep              # unsupported claim + invented id -> failure stays visible


def test_typo_in_document_name_maps_to_the_retrieved_document():
    src, _ = normalise_sources(["leave-policy.md#1"], "Employees get 10 days of fully paid sick leave per calendar year.", HITS, False)
    assert src == ["leave_policy.md#1"]


def test_refusal_is_never_given_citations():
    assert normalise_sources([], "I can't answer that.", HITS, True) == ([], False)


def test_agent_contract_passes_with_sloppy_citation_format(tmp_path):
    d = load_definition(os.path.join(ROOT, "runs_offline_mock", "hr", "agent_definition.json"))
    base = os.path.join(ROOT, "runs_offline_mock", "hr")

    class Sloppy:
        model, backend = "t", "mock"
        def embedder(self, *a): return None
        def chat(self, *a, **k):
            return json.dumps({"answer": "Employees receive 24 working days of annual leave.", "sources": [], "refused": "false", "confidence": "High"})
    ag = Agent(d, Sloppy(), base)
    r = ag.ask("How many days of annual leave do I get?")
    assert r["contract_ok"] and r["sources"] and r.get("citations_repaired")


def test_template_placeholder_citation_is_treated_as_uncited():
    for ph in ("file.md#0", "document.pdf#3", "[source#1]"):
        src, rep = normalise_sources([ph], "Employees get 10 days of fully paid sick leave per calendar year.", HITS, False)
        assert src == ["leave_policy.md#1"] and rep


def test_prompt_no_longer_contains_a_copyable_example_id():
    from forgeai.agent import contract_text
    assert "file.md" not in contract_text({"max_words": 120})


def test_arithmetic_and_garbled_ambiguous_cases_are_filtered(tmp_path):
    from forgeai.evalgen import ARITH
    assert ARITH.search("What is the total number of paid days available?") and not ARITH.search("How many days of sick leave are paid?")
