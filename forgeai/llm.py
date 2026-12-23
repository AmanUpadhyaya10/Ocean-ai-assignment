"""LLM access: Ollama / OpenAI-compatible / offline mock. Budget tracking, JSON repair, per-role models."""
from __future__ import annotations
import json, os, re, time, urllib.request


class BudgetExceeded(Exception):
    pass


class BackendError(RuntimeError):
    """Backend unreachable / model missing. The message tells the user exactly what to do."""


# Local-first defaults: two ~3B models from DIFFERENT families (judge != generator -> no self-preference).
OLLAMA_DEFAULT_MODEL = "qwen2.5:3b-instruct"
OLLAMA_DEFAULT_JUDGE = "llama3.2:3b"
OLLAMA_DEFAULT_EMBED = "nomic-embed-text"
HOSTED_DEFAULT_MODEL = "llama-3.1-8b-instant"
HOSTED_DEFAULT_JUDGE = "llama-3.3-70b-versatile"


class Budget:
    def __init__(self, max_tokens=800_000, max_seconds=7200):
        self.max_tokens, self.max_seconds = max_tokens, max_seconds
        self.tokens = self.calls = 0
        self.t0 = time.time()
        self.by_task = {}

    def add(self, task, n):
        self.tokens += n
        self.calls += 1
        self.by_task[task] = self.by_task.get(task, 0) + n

    @property
    def elapsed(self):
        return time.time() - self.t0

    def exceeded(self):
        return self.tokens >= self.max_tokens or self.elapsed >= self.max_seconds

    def snapshot(self):
        return {"tokens": self.tokens, "calls": self.calls, "seconds": round(self.elapsed, 1),
                "max_tokens": self.max_tokens, "max_seconds": self.max_seconds, "by_task": self.by_task}


def _post(url, payload, headers=None, timeout=300, retries=6):
    """POST JSON; backs off on 429/5xx (free API tiers rate-limit by tokens/minute)."""
    import urllib.error
    data = json.dumps(payload).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data, {"Content-Type": "application/json",
                                                 "User-Agent": "forgeai/1.0", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = float(e.headers.get("retry-after") or 0) or min(2 ** attempt * 3, 60)
                time.sleep(wait + 0.5)
                continue
            raise RuntimeError(f"HTTP {e.code} from {url}: {e.read()[:300].decode(errors='ignore')}") from None
        except urllib.error.URLError as e:
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8)); continue
            raise BackendError(f"Cannot reach {url}: {e.reason}") from None


def extract_json(text):
    """Tolerant JSON extraction for small models (fences, preamble, trailing chatter)."""
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\{\[]", t):
        try:
            obj, _ = dec.raw_decode(t[m.start():])
            return obj
        except Exception:
            continue
    return None


def as_dict(obj):
    """Small models often wrap the requested object in a list or return a bare list of strings.
    Every pipeline stage expects a JSON object, so normalise here (None = unusable -> caller retries)."""
    if isinstance(obj, dict):
        return obj
    if isinstance(obj, list):
        dicts = [x for x in obj if isinstance(x, dict)]
        if dicts:                                   # [{...}] or [{...},{...}] -> first object
            return dicts[0]
        strs = [x for x in obj if isinstance(x, str) and x.strip()]
        if strs:                                    # ["q1","q2"] -> usable under the keys stages look for
            return {"questions": strs, "items": strs}
    return None


class LLM:
    """Roles: `model` (factory + agent) and `judge_model` (tasks starting with 'judge').
    Using a different judge family defends against self-preference bias."""

    def __init__(self, backend=None, model=None, judge_model=None, host=None, budget=None,
                 temperature=0.2, timeout=None, seed=7, num_ctx=None, keep_alive=None):
        self.backend = backend or os.getenv("FORGE_BACKEND", "ollama")
        # Never label deterministic mock output as if a real model generated it.
        if self.backend == "mock":
            self.model = self.judge_model = "mock"
        elif self.backend == "ollama":
            self.model = model or os.getenv("FORGE_MODEL") or OLLAMA_DEFAULT_MODEL
            self.judge_model = judge_model or os.getenv("FORGE_JUDGE_MODEL") or OLLAMA_DEFAULT_JUDGE
        else:
            self.model = model or os.getenv("FORGE_MODEL") or HOSTED_DEFAULT_MODEL
            self.judge_model = judge_model or os.getenv("FORGE_JUDGE_MODEL") or HOSTED_DEFAULT_JUDGE
        self.host = host or os.getenv("OLLAMA_HOST", "http://localhost:11434")
        if not self.host.startswith("http"):
            self.host = "http://" + self.host            # OLLAMA_HOST=0.0.0.0:11434 style values
        self.base_url = os.getenv("FORGE_BASE_URL", "https://api.groq.com/openai/v1")
        self.api_key = os.getenv("FORGE_API_KEY", "")
        self.budget = budget or Budget()
        # Ollama's default context is only 2048 tokens: it would SILENTLY cut the system prompt off the
        # front of a RAG prompt. 8192 fits system prompt + top-k chunks + history on a 3B model.
        self.num_ctx = int(num_ctx or os.getenv("FORGE_NUM_CTX", 8192))
        self.keep_alive = keep_alive or os.getenv("FORGE_KEEP_ALIVE", "30m")
        self.temperature, self.seed = temperature, seed
        # CPU inference of a 3B model can be slow; give local runs a generous per-call timeout.
        self.timeout = timeout or int(os.getenv("FORGE_TIMEOUT", 900 if self.backend == "ollama" else 300))
        self.calls_log = []

    # ---- local-server helpers -------------------------------------------------------------------
    def _ollama_models(self):
        try:
            req = urllib.request.Request(self.host.rstrip("/") + "/api/tags", headers={"User-Agent": "forgeai/1.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                return [m.get("name", "") for m in json.loads(r.read()).get("models", [])]
        except Exception as e:
            raise BackendError(f"Ollama is not reachable at {self.host} ({e}). Start it with `ollama serve` "
                               f"(or open the Ollama app), then retry.") from None

    def preflight(self, need_embedding=False, need_judge=True):
        """Fail fast with an actionable message instead of 60s of retries deep inside a build."""
        if self.backend != "ollama":
            if self.backend == "openai" and not self.api_key:
                raise BackendError("FORGE_API_KEY is not set for the hosted backend (or use --backend ollama).")
            return True
        have = self._ollama_models()
        norm = lambda n: n if ":" in n else n + ":latest"
        haveset = {norm(h) for h in have}
        wanted = [self.model] + ([self.judge_model] if need_judge else []) + ([OLLAMA_DEFAULT_EMBED] if need_embedding else [])
        missing = [m for m in dict.fromkeys(wanted) if m and norm(m) not in haveset]
        if missing:
            raise BackendError("Missing Ollama model(s): " + ", ".join(missing) + ". Run: "
                               + " && ".join(f"ollama pull {m}" for m in missing))
        return True

    @staticmethod
    def _model_family(name):
        n = (name or "").lower().split("/")[-1]
        for family in ("llama", "qwen", "gemma", "mistral", "mixtral", "deepseek", "phi", "command-r", "gpt", "claude"):
            if n.startswith(family):
                return family
        # Unknown providers are conservatively treated as their own family only when identical.
        return n.split(":")[0].split("-")[0]

    @property
    def same_model_judge(self):
        return self.backend == "mock" or not self.judge_model or self._model_family(self.judge_model) == self._model_family(self.model)

    def chat(self, messages, task="misc", temperature=None, model=None, meta=None, max_tokens=900, json_mode=False):
        if self.budget.exceeded():
            raise BudgetExceeded(f"budget exhausted ({self.budget.tokens} tokens, {self.budget.elapsed:.0f}s)")
        is_judge = task.startswith("judge")
        model = model or (self.judge_model if is_judge and self.judge_model else self.model)
        temp = self.temperature if temperature is None else temperature
        t0 = time.time()
        if self.backend == "mock":
            from .mock import mock_respond
            out = mock_respond(task, messages, meta or {})
            toks = sum(len(m["content"]) for m in messages) // 4 + len(out) // 4
        elif self.backend == "ollama":
            payload = {"model": model, "messages": messages, "stream": False, "keep_alive": self.keep_alive,
                       "options": {"temperature": temp, "num_predict": max_tokens, "seed": self.seed,
                                   "num_ctx": self.num_ctx}}
            if json_mode:
                payload["format"] = "json"      # grammar-constrained JSON: the biggest reliability win for 3B models
            try:
                j = _post(self.host.rstrip("/") + "/api/chat", payload, timeout=self.timeout, retries=2)
            except RuntimeError as e:
                if "HTTP 404" in str(e):
                    raise BackendError(f"Ollama has no model '{model}'. Run: ollama pull {model}") from None
                raise
            out = j["message"]["content"]
            toks = j.get("prompt_eval_count", 0) + j.get("eval_count", 0)
        elif self.backend == "openai":
            payload = {"model": model, "messages": messages, "temperature": temp, "max_tokens": max_tokens, "seed": self.seed}
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            j = _post(self.base_url.rstrip("/") + "/chat/completions", payload,
                      {"Authorization": f"Bearer {self.api_key}"}, self.timeout)
            out = j["choices"][0]["message"]["content"] or ""
            out = re.sub(r"<think>.*?</think>", "", out, flags=re.S).strip()
            toks = j.get("usage", {}).get("total_tokens", 0)
        else:
            raise ValueError(f"unknown backend {self.backend}")
        self.budget.add(task, toks)
        self.calls_log.append({"task": task, "model": model, "tokens": toks, "sec": round(time.time() - t0, 2)})
        return out

    def json(self, messages, task, meta=None, retries=2, **kw):
        """Ask for JSON; on parse failure show the model its own output and ask again."""
        kw.setdefault("json_mode", self.backend == "ollama")
        for _ in range(retries + 1):
            raw = self.chat(messages, task, meta=meta, **kw)
            obj = as_dict(extract_json(raw))
            if obj is not None:
                return obj
            messages = messages + [{"role": "assistant", "content": raw},
                                   {"role": "user", "content": "That was not valid JSON. Reply again with ONLY the JSON, no prose, no code fences."}]
        return None

    def embedder(self, model=None):
        if self.backend != "ollama":
            return None
        model = model or os.getenv("FORGE_EMBED_MODEL", OLLAMA_DEFAULT_EMBED)

        def embed(texts):
            out = []
            for i in range(0, len(texts), 32):
                j = _post(self.host.rstrip("/") + "/api/embed", {"model": model, "input": texts[i:i + 32],
                                                                   "keep_alive": self.keep_alive},
                          timeout=self.timeout, retries=1)
                out += j["embeddings"]
            return out
        return embed
