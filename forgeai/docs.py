"""Knowledge loading, chunking, BM25 (+ optional dense hybrid) retrieval, document inventory."""
from __future__ import annotations
import csv, math, os, re
from collections import Counter
from dataclasses import dataclass, field
from .textutil import tok, words, stem


@dataclass
class Doc:
    name: str
    kind: str          # text | csv
    text: str
    rows: list = field(default_factory=list)
    path: str = ""


@dataclass
class Chunk:
    id: str
    doc: str
    text: str
    heading: str
    idx: int


@dataclass
class Hit:
    score: float
    chunk: Chunk
    coverage: float
    i: int = 0


def _pdf_text(p):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError("PDF support needs: pip install pypdf")
    return "\n\n".join((pg.extract_text() or "") for pg in PdfReader(p).pages)


def _docx_text(p):
    try:
        import docx
    except ImportError:
        raise RuntimeError("DOCX support needs: pip install python-docx")
    document = docx.Document(p)
    parts = [par.text for par in document.paragraphs if par.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip().replace("\\n", " ") for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\\n\\n".join(parts)


def load_folder(path):
    docs = []
    for root, dirs, filenames in os.walk(path):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fn in sorted(filenames):
            p = os.path.join(root, fn)
            if fn.startswith(".") or os.path.islink(p):
                continue
            ext = os.path.splitext(fn)[1].lower()
            rel_name = os.path.relpath(p, path).replace(os.sep, "/")
            if ext in (".txt", ".md"):
                content = open(p, encoding="utf-8", errors="ignore").read()
                if not content.strip():
                    raise RuntimeError(f"{rel_name} is empty and cannot be indexed.")
                docs.append(Doc(rel_name, "text", content, path=p))
            elif ext == ".csv":
                with open(p, encoding="utf-8-sig", newline="") as src:
                    rows = list(csv.DictReader(src))
                if not rows or not rows[0]:
                    raise RuntimeError(f"{rel_name} has no data rows or headers.")
                docs.append(Doc(rel_name, "csv", "\\n".join("; ".join(f"{k}: {v}" for k, v in r.items()) for r in rows), rows, p))
            elif ext == ".pdf":
                content = _pdf_text(p)
                if len(content.strip()) < 20:
                    raise RuntimeError(f"{rel_name} has no extractable text; it may be scanned. OCR is required before ForgeAI can use it.")
                docs.append(Doc(rel_name, "text", content, path=p))
            elif ext == ".docx":
                content = _docx_text(p)
                if not content.strip():
                    raise RuntimeError(f"{rel_name} contains no extractable paragraph or table text.")
                docs.append(Doc(rel_name, "text", content, path=p))
    if not docs:
        raise RuntimeError(f"no readable documents (.txt .md .csv .pdf .docx) in {path}")
    return docs

def _split_long(p, maxw):
    if words(p) <= maxw:
        return [p]
    out, cur = [], []
    for s in re.split(r"(?<=[.!?])\s+", p):
        if cur and words(" ".join(cur)) + words(s) > maxw:
            out.append(" ".join(cur)); cur = []
        cur.append(s)
    if cur:
        out.append(" ".join(cur))
    return out


def chunk_doc(doc, cw=180, ov=30):
    if doc.kind == "csv":   # one row = one chunk: rows are atomic facts
        return [Chunk(f"{doc.name}#{i}", doc.name, "; ".join(f"{k}: {v}" for k, v in r.items()), "", i)
                for i, r in enumerate(doc.rows)]
    paras, heading = [], ""
    for block in re.split(r"\n\s*\n", doc.text):
        b = block.strip()
        if not b:
            continue
        lines = b.split("\n")
        if lines[0].lstrip().startswith("#"):
            heading = lines[0].lstrip("# ").strip()
            b = "\n".join(lines[1:]).strip()
            if not b:
                continue
        for s in _split_long(b, int(cw * 1.5)):
            paras.append((heading, s))
    chunks, cur, n = [], [], 0

    def mk(cur):
        parts, last = [], None
        for h, p in cur:
            parts.append((f"[{h}] " if h and h != last else "") + p)
            last = h
        i = len(chunks)
        return Chunk(f"{doc.name}#{i}", doc.name, "\n".join(parts), cur[0][0], i)

    for h, p in paras:
        w = words(p)
        if cur and n + w > cw:
            chunks.append(mk(cur))
            keep, k = [], 0
            for hp in reversed(cur):
                if k + words(hp[1]) > ov:
                    break
                keep.insert(0, hp); k += words(hp[1])
            cur, n = keep, k
        cur.append((h, p)); n += w
    if cur:
        chunks.append(mk(cur))
    return chunks


class BM25:
    def __init__(self, texts, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(tok(t)) for t in texts]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / max(1, len(self.len))) or 1
        df = Counter()
        for c in self.tf:
            df.update(c.keys())
        N = len(texts)
        self.N = N
        self.idf = {t: math.log(1 + (N - n + .5) / (n + .5)) for t, n in df.items()}
        self.max_idf = math.log(1 + (N + .5) / .5)

    def scores(self, q):
        qt = set(tok(q))
        out = []
        for c, L in zip(self.tf, self.len):
            s = 0.0
            for t in qt:
                f = c.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * L / self.avg))
            out.append(s)
        return out


class Retriever:
    def __init__(self, docs, chunk_words=180, overlap=30, retriever="bm25", embed=None):
        self.chunks = [c for d in docs for c in chunk_doc(d, chunk_words, overlap)]
        # index the file name too: "travel_and_expenses.md" makes questions about "travel expenses" findable
        itext = [c.doc.rsplit(".", 1)[0].replace("_", " ") + " " + c.text for c in self.chunks]
        self.bm = BM25(itext)
        self.tokset = [set(tok(t)) for t in itext]
        self.vecs, self.mode, self.embed = None, "bm25", embed
        if retriever == "hybrid" and embed:
            try:
                self.vecs = embed([c.text for c in self.chunks]); self.mode = "hybrid"
            except Exception:
                self.vecs = None

    def coverage(self, q, i):
        """IDF-weighted share of query terms present in chunk i. Terms unseen anywhere in the corpus
        get maximum weight: asking about 'Berlin parking' when no doc says so should score LOW."""
        qt = {t for t in tok(q) if t not in QUESTION_WORDS}
        if not qt:
            return 0.0
        w = lambda t: self.bm.idf.get(t, self.bm.max_idf)
        tot = sum(w(t) for t in qt)
        return sum(w(t) for t in qt & self.tokset[i]) / tot if tot else 0.0

    def search(self, q, k=5):
        s = self.bm.scores(q)
        order = sorted(range(len(s)), key=lambda i: -s[i])
        if self.mode == "hybrid":
            try:
                qv = self.embed([q])[0]
            except Exception:                      # embedding server/model unavailable -> degrade to BM25, never crash
                self.mode = "bm25"
                return self.search(q, k)
            cos = lambda a, b: sum(x * y for x, y in zip(a, b)) / ((sum(x * x for x in a) ** .5) * (sum(y * y for y in b) ** .5) or 1)
            dense = sorted(range(len(s)), key=lambda i: -cos(qv, self.vecs[i]))
            rrf = Counter()
            for r, i in enumerate(order[:50]):
                rrf[i] += 1 / (60 + r)
            for r, i in enumerate(dense[:50]):
                rrf[i] += 1 / (60 + r)
            order = [i for i, _ in rrf.most_common()]
        return [Hit(s[i], self.chunks[i], self.coverage(q, i), i) for i in order[:k] if s[i] > 0 or self.mode == "hybrid"]


# Words that shape a question ("how MANY days do I GET") but never occur in the answer text ("24 working days"). Unseen terms carry maximum
# weight in coverage, so counting them made casual phrasing of a covered question fall below the refusal gate.
QUESTION_WORDS = {stem(w) for w in "many much get gets got getting long often tell know please help".split()}


def search_diverse(ret, q, k=4, min_cov=0.4):
    """Top-k where a *relevant* document is never crowded out by another document's near-duplicate chunks.
    Decided only from the query and corpus (no knowledge of expected sources): a document that is absent from the top-k but has
    a chunk covering >= min_cov of the query's terms takes the slot of the lowest-ranked chunk from an over-represented document."""
    cands = ret.search(q, k * 3)
    picked = cands[:k]
    for c in cands[k:]:
        docs_in = [h.chunk.doc for h in picked]
        if c.chunk.doc in docs_in or c.coverage < min_cov:
            continue
        over = [j for j in range(len(picked) - 1, -1, -1) if docs_in.count(picked[j].chunk.doc) >= 2]
        if over:
            picked[over[0]] = c
    return sorted(picked, key=lambda h: cands.index(h))


def inventory(docs):
    """Compact description of the folder for the interviewer (names, size, headings, salient terms)."""
    N = len(docs)
    dfc = Counter()
    toks = {d.name: Counter(tok(d.text)) for d in docs}
    for c in toks.values():
        dfc.update(c.keys())
    out = []
    for d in docs:
        sc = {t: f * math.log(1 + N / dfc[t]) for t, f in toks[d.name].items() if len(t) > 3}
        heads = re.findall(r"^#+\s*(.+)$", d.text, flags=re.M)[:10]
        out.append({"name": d.name, "kind": d.kind, "words": words(d.text), "rows": len(d.rows),
                    "columns": list(d.rows[0].keys()) if d.rows else [],
                    "headings": heads, "top_terms": [t for t, _ in sorted(sc.items(), key=lambda x: -x[1])[:12]],
                    "preview": " ".join(d.text.split()[:60])})
    return out
