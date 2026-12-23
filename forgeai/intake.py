"""Stage 1 (interviewer) and stage 2 (groundability guard)."""
from __future__ import annotations
import json, re
from .docs import Retriever, inventory
from .prompts import *
from .tools import REGISTRY, hint_match
from .textutil import tok, snap_sentence, best_sentence

MAX_Q = 5
# Behaviour requirements ("escalate to HR when unsure") are not facts a document can support; do not descope them.
BEHAVIOURAL = re.compile(r"^\s*(escalat|refer |redirect|hand ?off|signpost|politely|decline|refuse|be |maintain |keep |always |never |ask )", re.I)
UNANSWERED = "UNANSWERED (requester unavailable - assume a sensible default and record the assumption)"


def _as_list(value, limit=None):
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        values = []
    clean = [str(x).strip() for x in values if str(x).strip()]
    return clean[:limit] if limit is not None else clean


def inv_text(inv):
    return "\n".join(f"- {i['name']} ({i['kind']}, {i['words']} words" + (f", {i['rows']} rows, columns: {', '.join(i['columns'])}" if i['kind'] == 'csv' else "")
                     + f"): headings={i['headings'][:6]} key terms={i['top_terms'][:8]} preview=\"{i['preview'][:160]}\"" for i in inv)


def ask_questions(llm, brief, docs):
    inv = inventory(docs)
    o = llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(INTAKE_QUESTIONS, brief=brief, inventory=inv_text(inv), max_q=MAX_Q)}], "intake_questions")
    qs = (o or {}).get("questions", []) if isinstance(o, dict) else []
    return _as_list(qs, MAX_Q)          # hard cap enforced in code, not by prompt


def make_requirements(llm, brief, docs, qa):
    inv = inventory(docs)
    qa_text = "\n".join(f"Q: {q}\nA: {a or UNANSWERED}" for q, a in qa) or "(no questions asked)"
    kw = sorted({t for i in inv for t in i["top_terms"][:6]})[:10]
    o = llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(REQUIREMENTS, brief=brief, inventory=inv_text(inv), qa=qa_text)}],
                 "requirements", meta={"brief": brief, "keywords": kw})
    o = o if isinstance(o, dict) else {}
    req = {"brief": brief, "title": str(o.get("title") or "Assistant"), "scope": str(o.get("scope") or brief),
           "audience": str(o.get("audience") or "end users"), "tone": str(o.get("tone") or "professional, concise"),
           "language": str(o.get("language") or "English"),
           "must_answer_topics": _as_list(o.get("must_answer_topics", []), 10),
           "must_refuse_topics": _as_list(o.get("must_refuse_topics", [])),
           "required_capabilities": _as_list(o.get("required_capabilities", [])) or [brief],
           "assumptions": _as_list(o.get("assumptions", [])), "interview": [{"q": q, "a": a or "UNANSWERED"} for q, a in qa]}
    return req


def req_markdown(req):
    L = lambda xs: "\n".join(f"- {x}" for x in xs) or "- (none)"
    md = f"# Requirements - {req['title']}\n\n**Brief:** {req['brief']}\n\n## Scope\n{req['scope']}\n\n**Audience:** {req['audience']}  \n**Tone:** {req['tone']}  \n**Language:** {req['language']}\n\n"
    md += f"## Must answer\n{L(req['must_answer_topics'])}\n\n## Must refuse\n{L(req['must_refuse_topics'])}\n\n## Required capabilities (from the brief)\n{L(req['required_capabilities'])}\n\n## Assumptions\n{L(req['assumptions'])}\n\n## Interview\n"
    md += "\n".join(f"- **Q:** {i['q']}  \n  **A:** {i['a']}" for i in req["interview"]) or "- (none)"
    if req.get("descoped"):
        md += "\n\n## Descoped by the groundability guard\n" + L(req["descoped"])
    return md + "\n"


_LEAD_VERB = re.compile(r"^\s*(?:providing|provide|giving|give|offering|offer|answering|answer|advising|advise|explaining|explain|assisting|assist|helping|help|"
                        r"supporting|support|guiding|guide|informing|inform|handling|handle|responding|respond|clarifying|clarify|describing|describe|telling|tell|sharing|share|"
                        r"finding|find|comparing|compare|checking|check|looking up|look up|searching|search|locating|locate|identifying|identify|listing|list|showing|show|"
                        r"calculating|calculate|forecasting|forecast|computing|compute|summarising|summarizing|summarise|summarize|retrieving|retrieve|getting|get)\b", re.I)
_FILLER = set("information info guidance advice details detail answers answer questions question queries query on about regarding with related relating to for of the a an and or "
              "employees employee staff users user policy policies hr company rules rule procedures procedure matters topics topic support help clear accurate any all "
              "catalogue catalog document documents file files database knowledge base provided provide given available relevant requests request related internal "
              "in from by at into via using per within across between over under as is are be that this these those it its their our your".split())


def capability_core(cap):
    """The topic words of a capability, without the boilerplate ("Provide information on ...", "Answer ... questions").
    Words absent from the corpus carry maximum weight in the coverage score, so boilerplate would dilute a perfectly covered topic."""
    words_ = re.findall(r"[A-Za-z0-9][A-Za-z0-9'&/-]*", _LEAD_VERB.sub("", cap))
    return " ".join(w for w in words_ if w.lower() not in _FILLER)


def check_groundability(llm, req, docs, log=print):
    """For every capability the brief demands: retrieve evidence, ask a verifier for a VERBATIM quote,
    then verify the quote really exists in the evidence. A claim with no verifiable quote is downgraded.
    Capabilities that no document supports but a registry tool can serve are marked tool_supported."""
    ret = Retriever(docs, 150, 20)
    rows = []
    capabilities = list(dict.fromkeys(req.get("required_capabilities", []) + req.get("must_answer_topics", [])))
    for cap in capabilities:
        core = capability_core(cap)
        if not core:                                  # purely generic ("Answer HR policy questions"): nothing document-specific to verify
            rows.append({"capability": cap, "verdict": "supported", "tool_supported": None, "best_coverage": 1.0, "evidence": [],
                         "quote": "", "missing": "", "notes": ["generic capability: covered by the topic-specific capabilities"]})
            continue
        hits = ret.search(core, 4)                    # search and score the topic words only
        best_cov = max((h.coverage for h in hits), default=0.0)
        exc = "\n\n".join(f"[{h.chunk.id}] {h.chunk.text[:900]}" for h in hits) or "(nothing retrieved)"
        o = llm.json([{"role": "system", "content": SYS_JSON}, {"role": "user", "content": fill(CAP_VERIFY, capability=cap, excerpts=exc)}],
                     "cap_verify", meta={"capability": cap, "chunks": [(h.chunk.id, h.chunk.text) for h in hits]})
        o = o if isinstance(o, dict) else {}
        verdict, quote = str(o.get("verdict", "unsupported")).strip().lower(), str(o.get("quote", ""))
        valid_verdict = verdict in ("supported", "partial", "unsupported")
        if not valid_verdict:
            verdict = "unsupported"
        norm_q = re.sub(r"\s+", " ", quote).strip().lower()
        verified = bool(norm_q) and any(norm_q in re.sub(r"\s+", " ", h.chunk.text).lower() for h in hits)
        notes = []
        if BEHAVIOURAL.match(cap):
            rows.append({"capability": cap, "verdict": "supported", "tool_supported": None, "best_coverage": round(best_cov, 2),
                         "evidence": [h.chunk.id for h in hits[:3]], "quote": "", "missing": "",
                         "notes": ["behavioural requirement (handled by the prompt/refusal policy), not a document fact"]})
            continue
        if quote and not verified:                   # small models paraphrase quotes: snap to the real sentence if it is clearly the same
            snapped = snap_sentence(quote, [h.chunk.text for h in hits])
            if snapped:
                quote, verified = snapped, True
                notes.append("near-verbatim quote snapped to the exact sentence in the document")
        if verdict in ("supported", "partial") and not verified:
            verdict, notes = "unsupported", notes + ["verifier's quote not found in evidence -> downgraded"]
        # Deterministic second opinion. A 3B verifier often fails the quote format even when the documents clearly cover
        # the topic; strong lexical coverage (IDF-weighted, unseen terms count fully) is independent evidence.
        if valid_verdict and verdict != "supported" and best_cov >= 0.6:   # a malformed verdict is never upgraded
            sent, _ = best_sentence(cap, [h.chunk.text for h in hits])
            if sent:
                verdict, quote, verified = "supported", sent, True
                notes.append(f"verified by deterministic lexical coverage ({best_cov:.2f}); model verdict was unreliable")
        elif valid_verdict and verdict == "unsupported" and best_cov >= 0.4:
            sent, _ = best_sentence(cap, [h.chunk.text for h in hits])
            if sent:
                verdict, quote, verified = "partial", sent, True
                notes.append(f"moderate lexical coverage ({best_cov:.2f}) -> partial")
        if verdict == "supported" and best_cov < 0.35:
            verdict, notes = "partial", notes + [f"weak lexical coverage ({best_cov:.2f}) -> downgraded to partial"]
        tool = None
        if verdict != "supported":
            tool = next((t.name for t in REGISTRY.values() if hint_match(t, cap)
                         and t.precondition(docs)[0] and t.name != "csv_lookup"), None)
            if tool is None and hint_match(REGISTRY["csv_lookup"], cap):
                # Catalogue-style capability: supported by a non-empty CSV table that actually mentions at least one of its topic words
                # ("salary table" on a parts catalogue stays a gap).
                core_terms = set(tok(core))
                if any(d.kind == "csv" and d.rows and core_terms & set(tok(d.text)) for d in docs):
                    tool = "csv_lookup"
                    notes.append("supported by the CSV table via csv_lookup (a topic word occurs in the table)")
        rows.append({"capability": cap, "verdict": verdict, "tool_supported": tool, "best_coverage": round(best_cov, 2),
                     "evidence": [h.chunk.id for h in hits[:3]], "quote": quote if verified else "", "missing": o.get("missing", ""), "notes": notes})
    unsup = [r for r in rows if r["verdict"] == "unsupported" and not r["tool_supported"]]
    part = [r for r in rows if r["verdict"] == "partial" and not r["tool_supported"]]
    return {"rows": rows, "unsupported": [r["capability"] for r in unsup], "partial": [r["capability"] for r in part],
            "ok": not unsup, "score": round(sum(r["verdict"] == "supported" or bool(r["tool_supported"]) for r in rows) / max(1, len(rows)), 2)}


def apply_guard(req, g):
    """Never generate an agent that will hallucinate the gap away: unsupported asks become explicit refusals."""
    req = json.loads(json.dumps(req))
    req["descoped"] = list(req.get("descoped", []))
    for cap in g["unsupported"]:
        item = f"{cap}  (documents contain no support)"
        if item not in req["descoped"]:
            req["descoped"].append(item)
        refusal = f"{cap} (not covered by the knowledge base - refuse and explain)"
        if refusal not in req["must_refuse_topics"]:
            req["must_refuse_topics"].append(refusal)
        req["required_capabilities"] = [c for c in req["required_capabilities"] if c != cap]
        req["must_answer_topics"] = [c for c in req.get("must_answer_topics", []) if c != cap]
    for cap in g["partial"]:
        refusal = f"details of '{cap}' beyond what the documents state (only partially covered)"
        if refusal not in req["must_refuse_topics"]:
            req["must_refuse_topics"].append(refusal)
    return req


def groundability_markdown(g):
    md = f"# Groundability report\n\n**Score:** {g['score']:.0%} of required capabilities supported  |  **Verdict:** {'OK' if g['ok'] and not g['partial'] else 'OK WITH PARTIAL COVERAGE' if g['ok'] else 'GAPS FOUND - requester decision needed'}\n\n"
    md += "| Capability | Verdict | Tool-served | Best coverage | Evidence | Notes |\n|---|---|---|---|---|---|\n"
    for r in g["rows"]:
        md += f"| {r['capability']} | **{r['verdict']}** | {r['tool_supported'] or '-'} | {r['best_coverage']} | {', '.join(r['evidence'][:2]) or '-'} | {'; '.join(r['notes']) or r['missing'] or ''} |\n"
    if g["partial"]:
        md += "\n## Partially supported capabilities\n" + "\n".join(f"- {c}: answer only the details explicitly present in the documents; refuse missing details." for c in g["partial"]) + "\n"
    if g["unsupported"]:
        md += "\n## Flagged gaps (descoped into must-refuse)\n" + "\n".join(f"- {c}" for c in g["unsupported"]) + "\n\nThe factory will NOT generate an agent that answers these; add documents or change the brief.\n"
    return md
