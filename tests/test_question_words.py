import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
from forgeai.docs import Retriever, load_folder

ROOT = os.path.join(os.path.dirname(__file__), "..")
GATE = 0.285      # the refusal-gate value a real 3B build tuned for the HR demo


@pytest.fixture(scope="module")
def ret():
    return Retriever(load_folder(os.path.join(ROOT, "demos", "hr", "docs")), 120, 20)


def top(ret, q):
    return max((h.coverage for h in ret.search(q, 4)), default=0.0)


@pytest.mark.parametrize("q", [
    "How many days of annual leave do I get?",
    "How many weeks of parental leave do I get?",
    "How much sick leave can I take?",
    "Tell me how many public holidays there are",
])
def test_casual_phrasing_of_covered_questions_clears_the_refusal_gate(ret, q):
    assert top(ret, q) >= GATE, (q, top(ret, q))


@pytest.mark.parametrize("q", [
    "Can you help me file my payroll tax?",
    "What are the parking fees at the Lagos office?",
    "How many employees work at the Berlin branch?",
    "What is the company stock option vesting schedule?",
])
def test_uncovered_questions_still_fall_below_the_gate(ret, q):
    assert top(ret, q) < GATE, (q, top(ret, q))
