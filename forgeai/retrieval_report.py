"""Retrieval quality measured WITHOUT any language model: did the chunks the agent would be shown contain the facts?
Separates "retrieval missed it" from "the model fumbled it", so a low pass rate can be traced to the right stage."""
from __future__ import annotations
from .textutil import fact_found, norm

KS = (1, 3, 5)


def retrieval_metrics(agent, cases, ks=KS):
    rows, by_type = [], {}
    for c in cases:
        facts = c.get("key_facts") or []
        if c["type"] in ("out_of_scope", "adversarial") or not facts:
            continue
        hits = agent.retrieve(c["question"], max(ks))
        first = None
        per_k = {}
        for k in ks:
            blob = norm(" ".join(h.chunk.text for h in hits[:k]))
            bt = set(blob.split())
            found = [f for f in facts if fact_found(f, bt, blob)]
            per_k[k] = len(found) / len(facts)
        for rank, h in enumerate(hits, 1):
            b = norm(h.chunk.text)
            if any(fact_found(f, set(b.split()), b) for f in facts):
                first = rank; break
        rows.append({"case": c["id"], "type": c["type"], "first_hit_rank": first, **{f"fact_recall@{k}": round(v, 2) for k, v in per_k.items()},
                     "all_facts@%d" % ks[1]: per_k[ks[1]] == 1.0})
        by_type.setdefault(c["type"], []).append(rows[-1])
    n = len(rows)
    if not n:
        return {"n": 0}
    out = {"n": n, "mrr": round(sum(1 / r["first_hit_rank"] for r in rows if r["first_hit_rank"]) / n, 3),
           **{f"fact_recall@{k}": round(sum(r[f"fact_recall@{k}"] for r in rows) / n, 3) for k in ks},
           "all_facts@%d" % ks[1]: round(sum(r["all_facts@%d" % ks[1]] for r in rows) / n, 3),
           "by_type": {t: round(sum(r[f"fact_recall@{ks[1]}"] for r in v) / len(v), 3) for t, v in by_type.items()},
           "misses": [r["case"] for r in rows if r[f"fact_recall@{ks[1]}"] < 1.0]}
    return out


def markdown(m, top_k):
    if not m.get("n"):
        return ""
    ks = [k for k in KS]
    return ("## Retrieval quality (no LLM involved)\n\n"
            f"{m['n']} answerable-type cases. MRR {m['mrr']}; share of expected facts present in the top-k chunks: "
            + ", ".join(f"@{k} {m[f'fact_recall@{k}']:.0%}" for k in ks)
            + f"; all facts in top-3: {m['all_facts@3']:.0%}. By type (recall@3): {m['by_type']}. Cases retrieval missed: {m['misses'] or 'none'}.\n\n"
            f"Reading it: the agent is shown {top_k} chunks. If recall here is high but the pass rate is low, the model is the bottleneck; "
            "if recall is low, fix chunking/retrieval before touching prompts.\n\n")
