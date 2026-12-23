"""Small deterministic text helpers shared by retrieval, eval generation and the judge."""
import re

STOP = set("a an the of to in on for and or is are was were be been it this that with as at by from your you i we they our their what which who how when where do does can may must shall should will not no any all if than then so such there these those about into per me my us have has had".split())
NUM_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def stem(w):
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tok(s):
    return [stem(w) for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", s.lower()) if w not in STOP]


def words(s):
    return len(s.split())


def norm(s):
    """Lowercase, drop thousands commas / $ , number-words -> digits, % -> 'percent'."""
    s = s.lower()
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s)
    s = s.replace("%", " percent ").replace("$", " ")
    s = re.sub(r"[^a-z0-9. ]", " ", s)
    out = []
    for w in s.split():
        w = w.strip(".")
        if w:
            out.append(NUM_WORDS.get(w, w))
    return " ".join(out)


def numbers(s):
    return re.findall(r"\d+(?:\.\d+)?", norm(s))


def fact_found(fact, ans_tokens, ans_norm):
    """Is `fact` present in an answer? Numbers must match exactly; words fuzzily (>=60%)."""
    f = norm(fact)
    if not f:
        return True
    if f" {f} " in f" {ans_norm} ":
        return True
    ft = f.split()
    nums = [t for t in ft if re.search(r"\d", t)]
    oth = [t for t in ft if t not in nums and t not in STOP]
    if nums and not all(n in ans_tokens for n in nums):
        return False
    if oth:
        return sum(t in ans_tokens for t in oth) / len(oth) >= 0.6
    return bool(nums)


def fact_recall(facts, answer):
    if not facts:
        return 1.0, []
    an = norm(answer)
    at = set(an.split())
    found = [f for f in facts if fact_found(f, at, an)]
    return len(found) / len(facts), found


def jaccard(a, b):
    a, b = set(tok(a)), set(tok(b))
    return len(a & b) / len(a | b) if a | b else 0.0


def sentences(t, min_words=4):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t) if len(s.split()) >= min_words]


def _flat(text):
    """[(word_index, normalised_token)] over the original whitespace-split words."""
    out = []
    for i, w in enumerate(text.split()):
        out += [(i, t) for t in norm(w).split()]
    return out


def snap_span(fact, passage, max_extra=3):
    """Small models paraphrase 'verbatim' facts ("24 days" for "24 working days"). Snap such a fact to the tightest
    span that REALLY occurs in the passage (>=80% of its tokens, every number present). Returns the verbatim span or None."""
    ft = norm(fact).split()
    if not ft or len(ft) > 10:
        return None
    fs, nums = set(ft), [t for t in ft if re.search(r"\d", t)]
    toks, words_ = _flat(passage), passage.split()
    best = None
    for st in range(len(toks)):
        if toks[st][1] not in fs:
            continue
        for L in range(len(ft), len(ft) + max_extra + 1):
            win = toks[st:st + L]
            if not win or win[-1][1] not in fs:
                continue
            wt = [t for _, t in win]
            if any(n not in wt for n in nums):
                continue
            hit = sum(t in wt for t in fs) / len(fs)
            if hit < (1.0 if len(fs) == 1 else 0.8):
                continue
            score = hit - 0.02 * (L - len(ft))
            if best is None or score > best[0]:
                best = (score, win[0][0], win[-1][0])
    if not best:
        return None
    span = " ".join(words_[best[1]:best[2] + 1]).strip(".,;:()\"'")
    return span if span and f" {norm(span)} " in f" {norm(passage)} " else None


def snap_sentence(quote, texts, min_frac=0.75):
    """Return the real sentence (from `texts`) that best contains a model-supplied 'verbatim' quote, else None."""
    qt = set(norm(quote).split())
    if len(qt) < 3:
        return None
    best = (0.0, None)
    for t in texts:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", t):
            st = set(norm(sent).split())
            if not st:
                continue
            frac = len(qt & st) / len(qt)
            if frac > best[0]:
                best = (frac, sent.strip())
    return best[1] if best[0] >= min_frac else None


def best_sentence(query, texts):
    """Deterministic extractive evidence: the sentence sharing the most distinctive terms with the query."""
    q = set(tok(query))
    if not q:
        return None, 0.0
    best = (0.0, None)
    for t in texts:
        for sent in re.split(r"(?<=[.!?])\s+|\n+", t):
            if len(sent.split()) < 3:
                continue
            f = len(q & set(tok(sent))) / len(q)
            if f > best[0]:
                best = (f, sent.strip())
    return best[1], best[0]
