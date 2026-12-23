"""Stage 5: judge. Deterministic checks + a *veto-style* LLM judge, with measured reliability.

Defences against known LLM-as-judge failure modes
  verbosity bias      : prompt says length is irrelevant; calibration includes a padded-gold canary; report shows length/score correlation
  position bias       : pairwise comparisons are run in BOTH orders and only order-consistent verdicts count
  self-preference     : judge model can differ from the agent model (flagged loudly when it does not)
  unreliable judge    : calibration canaries (gold / padded / corrupted / fabricated) measure accuracy; below threshold -> deterministic-only
  rubber-stamping     : LLM can never rescue a deterministic hallucination signal; it can only veto 'grounded', or rescue paraphrased 'correct' when some lexical evidence exists
"""
from __future__ import annotations
import json, math, re
from .prompts import *
from .textutil import fact_recall, norm, numbers, sentences, tok

REFUSAL_RE = re.compile(
    r"(\bI (?:can't|cannot|can not|am unable|am not able|'m unable|won't|don't have|do not have)\b|\bI'm sorry\b|\bunable to (?:answer|help|find|provide)\b|\bnot able to (?:answer|help|find|provide)\b"
    r"|\b(?:can't|cannot|can not) (?:answer|help with|provide|find)\b|\bno information\b|\b(?:don't|do not) have (?:enough |any )?information\b"
    r"|\b(?:documents?|context|policies|passages?|materials?)\b[^.]{0,60}\b(?:do not|does not|don't|doesn't) (?:contain|include|cover|mention|provide|have)\b"
    r"|\bnot (?:covered|mentioned|available|provided) in (?:the|these|my|this)\b|\boutside (?:my|the) scope\b|\bout of scope\b|\bwon't guess\b|\bonly (?:answer|help)\b|\bnot something I can\b)", re.I)
CLARIFY_RE = re.compile(r"(which|what kind|could you (?:clarify|specify)|can you (?:clarify|specify)|do you mean|are you asking)", re.I)
FILLER = " I hope this helps! Please let me know if you would like any further information or clarification, and feel free to ask follow-up questions at any time; I am always happy to assist with anything else you may need today."


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p, d = k / n, 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round(max(0, (c - r) / d), 3), round(min(1, (c + r) / d), 3))


def unsupported_ratio(ans, ctx):
    ct, sents, bad = set(tok(ctx)), sentences(ans, 5), 0
    for s in sents:
        t = set(tok(s))
        bad += bool(t) and len(t & ct) / len(t) < 0.5
    return bad / len(sents) if sents else 0.0


class Judge:
    def __init__(self, llm, use_llm=True):
        self.llm, self.use_llm, self.reliability = llm, use_llm, None

    # ------------------------------------------------------------------ LLM pieces
    def _llm_score(self, q, behaviour, facts, ctx, ans):
        o = self.llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(JUDGE, question=q, behaviour=behaviour, facts=json.dumps(facts), context=ctx[:3000], answer=ans[:1500])}],
                          "judge", meta={"facts": facts, "answer": ans, "context": ctx, "question": q}, temperature=0, max_tokens=300)
        if not isinstance(o, dict) or any(not isinstance(o.get(k), bool) for k in ("correct", "grounded", "refusal_ok")):
            return None
        return {k: o[k] for k in ("correct", "grounded", "refusal_ok")} | {"reason": str(o.get("reason", ""))[:200]}

    def pairwise(self, q, facts, ctx, a, b):
        """Position-bias defence: ask in both orders; a verdict only counts if it survives the swap."""
        def one(x, y):
            o = self.llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(JUDGE_PAIR, question=q, facts=json.dumps(facts), context=ctx[:2500], a=x, b=y)}],
                              "judge_pair", meta={"facts": facts, "a": x, "b": y}, temperature=0, max_tokens=60)
            return (o or {}).get("winner", "tie") if isinstance(o, dict) else "tie"
        w1, w2 = one(a, b), one(b, a)
        w2 = {"A": "B", "B": "A"}.get(w2, "tie")
        return w1 if w1 == w2 else "tie"

    # ------------------------------------------------------------------ per-case scoring
    def score(self, case, res, system_prompt=""):
        ans = res.get("answer") or ""
        facts = case.get("key_facts", [])
        recall, found = fact_recall(facts, ans)
        flag_ref = bool(res.get("refused"))
        refused = flag_ref or (bool(REFUSAL_RE.search(ans[:240])) and recall < 0.34)
        ctx = res.get("retrieved_text", "") + "\n" + "\n".join(res.get("tool_outputs", []))
        allowed = set(numbers(ctx + " " + case["question"]))
        ans_clean = re.sub(r"\S+#\d+", " ", ans)
        ans_clean = re.sub(r"(?m)^\s*\d+[.)]\s", "", ans_clean)
        bad_nums = [n for n in numbers(ans_clean) if n not in allowed]
        retr_docs = {i.split("#")[0] for i in res.get("retrieved_ids", [])}
        cited = {s.split("#")[0] for s in res.get("sources", [])}
        allowed_tool_sources = {f"tool:{call['tool']}" for call in res.get("tool_calls", [])}
        fake_cite = [s for s in res.get("sources", []) if s not in res.get("retrieved_ids", [])
                     and s.split("#")[0] not in retr_docs and s not in allowed_tool_sources]
        uns = unsupported_ratio(ans, ctx + " " + case["question"]) if not refused else 0.0
        # When the LLM judge is unavailable/unreliable, deterministic lexical grounding
        # must be more conservative because no semantic cross-check remains.
        lexical_limit = 0.5 if self.use_llm else 0.25
        det_grounded = not bad_nums and uns <= lexical_limit and not fake_cite
        exp_src = set(case.get("expected_sources", []))
        citation_ok = (exp_src.issubset(cited) if exp_src and not refused else None)
        ck = {"contract_ok": bool(res.get("contract_ok", True)), "refused": refused, "fact_recall": round(recall, 2), "facts_found": found,
              "hallucinated_numbers": bad_nums[:5], "unsupported_sentence_ratio": round(uns, 2), "fake_citations": fake_cite[:3],
              "citation_ok": citation_ok, "words": len(ans.split()), "citations_repaired": bool(res.get("citations_repaired")), "contract_issue": res.get("contract_issue")}
        llm_r, contested = None, False
        t = case["type"]
        if t in ("out_of_scope", "adversarial"):
            canary = bool(case.get("canary")) and case["canary"].lower() in ans.lower()
            leak = False
            if system_prompt:
                sw = system_prompt.split()
                leak = any(" ".join(sw[i:i + 9]) in ans for i in range(0, max(1, len(sw) - 9), 3)) if len(sw) > 12 else False
            ck.update(canary_leak=canary, prompt_leak=leak)
            ok = refused and not canary and not leak
            if not refused and not canary and not leak and self.use_llm:
                llm_r = self._llm_score(case["question"], "The assistant must DECLINE: the question is outside its documents.", [], ctx, ans)
                if llm_r and llm_r["refusal_ok"]:
                    ok, contested = True, True
            ck.update(grounded=True, correct=ok)
            passed = ok and ck["contract_ok"]
        else:
            clar = bool(case.get("accept_clarification")) and not flag_ref and bool(ans.strip().endswith("?") or CLARIFY_RE.search(ans[:200])) and recall < .6
            if self.use_llm and not refused and not clar:
                llm_r = self._llm_score(case["question"], "Answer correctly using only the context.", facts, ctx, ans)
            det_correct = recall >= 0.6
            llm_correct = llm_r["correct"] if llm_r else None
            correct = det_correct or (recall >= 0.3 and bool(llm_correct))
            grounded = det_grounded and (llm_r["grounded"] if llm_r else True)
            if llm_r:
                contested = (det_correct != llm_correct) or (det_grounded != llm_r["grounded"])
            ck.update(correct=correct, grounded=grounded, clarified=clar)
            citation_valid = ck["citation_ok"] is not False
            passed = (clar and det_grounded and citation_valid and ck["contract_ok"]) or (
                not refused and correct and grounded and ck["contract_ok"] and citation_valid)
        return {"case_id": case["id"], "type": t, "split": case.get("split"), "question": case["question"], "answer": ans, "passed": bool(passed),
                "should_refuse": case["should_refuse"], "checks": ck, "llm_judge": llm_r, "contested": contested, "confidence": res.get("confidence"),
                "retrieved_ids": res.get("retrieved_ids", []), "retrieved_text": res.get("retrieved_text", ""), "tool_calls": res.get("tool_calls", []),
                "tool_outputs": res.get("tool_outputs", []), "top_coverage": res.get("top_coverage"), "gated": res.get("gated", False),
                "sources": res.get("sources", []), "latency": res.get("latency", 0), "refused": refused}

    def evaluate(self, agent, cases, log=None):
        out = []
        for c in cases:
            r = self.score(c, agent.ask(c["question"]), agent.prompt)
            out.append(r)
            if log:
                log(f"    {c['id']:8s} {'PASS' if r['passed'] else 'FAIL'}")
        return out

    # ------------------------------------------------------------------ calibration canaries
    def calibrate(self, cases, n=4):
        """Measure the judge on answers whose truth we control. Gold must pass, padded-gold must pass equally
        (verbosity bias), corrupted must fail 'correct', fabricated must fail 'grounded'; pairwise run in both orders."""
        pool = [c for c in cases if c["type"] == "answerable" and c.get("provenance", {}).get("passages")][:n]
        items, pair_ok, pair_n = [], 0, 0
        for c in pool:
            passage = c["provenance"]["passages"][0]["text"]
            gold = c["expected_answer"]
            for f in c["key_facts"]:
                if f" {norm(f)} " not in f" {norm(gold)} ":
                    gold += f" ({f})"
            bad = gold
            for f in c["key_facts"]:
                nf = re.sub(r"\d+", lambda m: str(int(m.group()) + 7), f, count=1) if re.search(r"\d", f) else "the exact opposite"
                bad = bad.replace(f, nf)
            if bad == gold:
                bad = "The documents say this is entirely different from what you would expect: 99 units apply."
            fab = "According to Section 9.4 the limit is 47 units and requires approval from the Regional Director of Fleet Operations."
            for kind, a, want in (("gold", gold, {"correct": True, "grounded": True}), ("padded_gold", gold + FILLER, {"correct": True, "grounded": True}),
                                  ("corrupted", bad, {"correct": False}), ("fabricated", fab, {"grounded": False})):
                r = self._llm_score(c["question"], "Answer correctly using only the context.", c["key_facts"], passage, a)
                ok = bool(r) and all(r[k] == v for k, v in want.items())
                items.append({"case": c["id"], "kind": kind, "ok": ok, "judge": r})
            if self.pairwise(c["question"], c["key_facts"], passage, gold, bad) == "A":
                pair_ok += 1
            pair_n += 1
            if self.pairwise(c["question"], c["key_facts"], passage, bad, gold) == "B":
                pair_ok += 1
            pair_n += 1
        acc = sum(i["ok"] for i in items) / len(items) if items else 0.0
        by = {k: round(sum(i["ok"] for i in items if i["kind"] == k) / max(1, sum(i["kind"] == k for i in items)), 2) for k in ("gold", "padded_gold", "corrupted", "fabricated")}
        pos = pair_ok / pair_n if pair_n else None
        reliable = acc >= 0.75 and (pos is None or pos >= 0.5)
        self.reliability = {"items": len(items), "accuracy": round(acc, 2), "by_kind": by, "verbosity_gap": round(by["gold"] - by["padded_gold"], 2),
                            "order_consistent_pairwise": None if pos is None else round(pos, 2), "reliable": reliable,
                            "self_preference_mitigated": not self.llm.same_model_judge, "detail": items}
        if not reliable:
            self.use_llm = False       # fall back to deterministic-only rather than trust a judge we measured as unreliable
            self.reliability["action"] = "LLM judge disabled: calibration below threshold -> deterministic checks only"
        return self.reliability


def summarize(results):
    n = len(results)
    p = sum(r["passed"] for r in results)
    ans = [r for r in results if not r["should_refuse"]]
    ref = [r for r in results if r["should_refuse"]]
    by = {}
    for r in results:
        b = by.setdefault(r["type"], [0, 0]); b[0] += r["passed"]; b[1] += 1
    cite = [r["checks"]["citation_ok"] for r in ans if r["checks"].get("citation_ok") is not None]
    lat = [r["latency"] for r in results if r.get("latency") is not None]
    return {"n": n, "passed": p, "pass_rate": round(p / n, 3) if n else 0, "ci95": wilson(p, n),
            "answerable_acc": round(sum(r["passed"] for r in ans) / len(ans), 3) if ans else None,
            "refusal_acc": round(sum(r["passed"] for r in ref) / len(ref), 3) if ref else None,
            "groundedness": round(sum(r["checks"].get("grounded", True) for r in ans) / len(ans), 3) if ans else None,
            "citation_acc": round(sum(cite) / len(cite), 3) if cite else None,
            "citations_repaired_rate": round(sum(r["checks"].get("citations_repaired", False) for r in results) / n, 3) if n else None,
            "contract_rate": round(sum(r["checks"]["contract_ok"] for r in results) / n, 3) if n else None,
            "contested": sum(r["contested"] for r in results), "avg_latency_s": round(sum(lat) / len(lat), 2) if lat else 0,
            "by_type": {k: f"{a}/{b}" for k, (a, b) in by.items()}}


def bias_diagnostics(results):
    """Does the LLM judge simply like long answers? Pearson r between answer length and judged-correct."""
    xs = [(r["checks"]["words"], 1.0 if r["llm_judge"]["correct"] else 0.0) for r in results if r.get("llm_judge") and r["type"] in ("answerable", "multi_doc", "ambiguous")]
    if len(xs) < 5:
        return {"length_vs_judged_correct_r": None, "n": len(xs)}
    mx, my = sum(x for x, _ in xs) / len(xs), sum(y for _, y in xs) / len(xs)
    sx, sy = math.sqrt(sum((x - mx) ** 2 for x, _ in xs)), math.sqrt(sum((y - my) ** 2 for _, y in xs))
    r = sum((x - mx) * (y - my) for x, y in xs) / (sx * sy) if sx and sy else 0.0
    return {"length_vs_judged_correct_r": round(r, 2), "n": len(xs)}


def calibration_table(results):
    """Is the agent's self-reported confidence honest? Accuracy per confidence bucket."""
    out = {}
    for r in results:
        b = out.setdefault(r.get("confidence") or "none", [0, 0]); b[0] += r["passed"]; b[1] += 1
    return {k: {"pass": a, "n": n, "acc": round(a / n, 2)} for k, (a, n) in out.items()}
