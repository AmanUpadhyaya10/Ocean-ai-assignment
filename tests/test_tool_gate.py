import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from forgeai.docs import load_folder
from forgeai.generator import select_tools
from forgeai.intake import capability_core, check_groundability

ROOT = os.path.join(os.path.dirname(__file__), "..")


class SaysNotNeeded:
    """A 3B model that vetoes every tool."""
    model = "t"
    def json(self, *a, **k):
        return {"needed": False, "evidence": "", "why": ""}


def _run(demo):
    brief = open(os.path.join(ROOT, "demos", demo, "brief.txt")).read()
    docs = load_folder(os.path.join(ROOT, "demos", demo, "docs"))
    req = {"scope": "", "must_answer_topics": [], "required_capabilities": []}
    return select_tools(SaysNotNeeded(), brief, req, docs)


def test_brief_that_plainly_asks_for_tools_overrides_a_veto():
    chosen, audit = _run("ships")
    assert {c["name"] for c in chosen} >= {"csv_lookup", "calculator", "open_meteo_weather"}
    assert all("overridden" in a["reason"] for a in audit if a["attached"])


def test_no_tools_attached_when_brief_does_not_mention_them():
    chosen, _ = _run("hr")
    assert chosen == []


def test_precondition_still_required(tmp_path):
    (tmp_path / "a.md").write_text("Some policy text about leave. " * 20)
    docs = load_folder(str(tmp_path))
    chosen, audit = select_tools(SaysNotNeeded(), "look up parts in the catalogue price list", {"scope": "", "must_answer_topics": [], "required_capabilities": []}, docs)
    assert "csv_lookup" not in {c["name"] for c in chosen}          # no CSV in the folder -> never attached


@pytest.mark.parametrize("cap,core", [
    ("Find spare parts in the catalogue", "spare parts"),
    ("Handle requests for parts from the provided catalogue", "parts"),
    ("Compare supplier lead times and payment terms", "supplier lead times payment terms"),
])
def test_more_boilerplate_is_stripped(cap, core):
    assert capability_core(cap) == core


class UnreliableVerifier:
    model = "t"
    def json(self, *a, **k):
        return {"verdict": "unsupported", "quote": "", "missing": ""}


def test_ships_guard_does_not_flag_catalogue_or_supplier_terms():
    docs = load_folder(os.path.join(ROOT, "demos", "ships", "docs"))
    req = {"required_capabilities": ["Find spare parts in the catalogue", "Compare supplier lead times and payment terms",
                                     "Handle requests for parts from the provided catalogue"], "must_answer_topics": []}
    g = check_groundability(UnreliableVerifier(), req, docs, log=lambda *_: None)
    assert g["unsupported"] == [], g["rows"]


def test_csv_capability_needs_a_topic_word_in_the_table():
    docs = load_folder(os.path.join(ROOT, "demos", "ships", "docs"))
    req = {"required_capabilities": ["Look up the employee salary table"], "must_answer_topics": []}
    g = check_groundability(UnreliableVerifier(), req, docs, log=lambda *_: None)
    assert g["unsupported"] == ["Look up the employee salary table"]     # CSV exists, but nothing about salaries in it
