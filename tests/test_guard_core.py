import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from forgeai.docs import load_folder
from forgeai.intake import capability_core, check_groundability

ROOT = os.path.join(os.path.dirname(__file__), "..")


@pytest.mark.parametrize("cap,core", [
    ("Provide information on annual leave", "annual leave"),
    ("Answer HR policy questions", ""),
    ("Advise on payroll tax filing", "payroll tax filing"),
    ("Provide information on travel expense rules", "travel expense"),
    ("Answering questions about parental leave entitlements", "parental leave entitlements"),
])
def test_capability_core_strips_boilerplate(cap, core):
    assert capability_core(cap) == core


class UnreliableVerifier:
    """A 3B verifier that says 'unsupported' with no quote for everything."""
    model = "t"
    def json(self, *a, **k):
        return {"verdict": "unsupported", "quote": "", "missing": ""}


def test_guard_does_not_descope_covered_topics_but_still_flags_payroll():
    docs = load_folder(os.path.join(ROOT, "demos", "hr", "docs"))
    req = {"required_capabilities": ["Answer HR policy questions", "Provide information on annual leave", "Advise on payroll tax filing"],
           "must_answer_topics": ["Provide information on sick leave"]}
    g = check_groundability(UnreliableVerifier(), req, docs, log=lambda *_: None)
    verdict = {r["capability"]: r["verdict"] for r in g["rows"]}
    assert verdict["Answer HR policy questions"] == "supported"
    assert verdict["Provide information on annual leave"] in ("supported", "partial")
    assert verdict["Provide information on sick leave"] in ("supported", "partial")
    assert verdict["Advise on payroll tax filing"] == "unsupported"
