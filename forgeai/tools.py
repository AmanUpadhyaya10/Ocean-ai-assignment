"""Tool registry. Each tool carries `hints` (vocabulary that must appear in the brief for the factory
to attach it) and `precondition` (what the knowledge folder must contain). Used by the two-key gate."""
from __future__ import annotations
import ast, datetime, json, math, operator, re, urllib.parse, urllib.request
from dataclasses import dataclass
from typing import Callable
from .textutil import tok

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"round": round, "abs": abs, "min": min, "max": max, "sum": lambda *a: sum(a)}


def safe_calc(expr):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(b) > 10:
                raise ValueError("exponent too large")
            return _OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
            return _FUNCS[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("unsupported expression")
    expr = str(expr).strip()
    if not expr or len(expr) > 256:
        raise ValueError("expression must contain 1-256 characters")
    tree = ast.parse(expr.replace(",", "").replace("$", "").replace("%", "/100"), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 64:
        raise ValueError("expression is too complex")
    result = ev(tree)
    if isinstance(result, bool) or not isinstance(result, (int, float)):
        raise ValueError("expression must produce a number")
    if not math.isfinite(float(result)) or abs(result) > 1e15:
        raise ValueError("result is outside the supported numeric range")
    return result


@dataclass
class Tool:
    name: str
    description: str
    usage: str                 # shown to the agent
    hints: list                # regex fragments; brief/requirements must contain one near the evidence
    precondition: Callable     # (docs) -> (ok, reason)
    fn: Callable               # (args, ctx) -> str


def _csv_lookup(args, ctx):
    q, col, file = str(args.get("query", "")), args.get("column"), args.get("file")
    qt = set(tok(q))
    hits = []
    for d in ctx["docs"]:
        if d.kind != "csv" or (file and file != d.name):
            continue
        for r in d.rows:
            hay = set(tok(" ".join(str(v) for k, v in r.items() if not col or k == col)))
            if qt and len(qt & hay) >= max(1, (len(qt) + 1) // 2):
                hits.append((len(qt & hay), d.name, r))
    hits.sort(key=lambda x: -x[0])
    return json.dumps([{"file": f, **r} for _, f, r in hits[:5]]) if hits else "no matching rows"


def _calc(args, ctx):
    try:
        v = safe_calc(str(args.get("expression", "")))
        return str(round(v, 4) if isinstance(v, float) else v)
    except Exception as e:
        return f"calculator error: {e}"


def _weather(args, ctx):
    try:
        city = urllib.parse.quote(str(args.get("city", "")))
        g = json.loads(urllib.request.urlopen(f"https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1", timeout=15).read())
        if not g.get("results"):
            return "city not found"
        r = g["results"][0]
        u = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&timezone=auto&forecast_days=3"
             "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,wind_gusts_10m_max" % (r["latitude"], r["longitude"]))
        d = json.loads(urllib.request.urlopen(u, timeout=15).read())["daily"]
        return json.dumps({"place": f"{r['name']}, {r.get('country','')}", **d})
    except Exception as e:
        return f"weather service unavailable: {e}"


def _date(args, ctx):
    n = datetime.date.today()
    return f"{n.isoformat()} ({n.strftime('%A')})"


REGISTRY = {
    "csv_lookup": Tool("csv_lookup", "Exact row lookup in the CSV tables of the knowledge folder (parts, prices, SKUs).",
                       'csv_lookup args: {"query": "words to match in a row", "column": optional column name, "file": optional csv file name}',
                       [r"look ?up", r"catalog", r"price", r"stock", r"\bparts?\b", r"\bsku\b", r"inventory", r"spreadsheet", r"csv", r"table"],
                       lambda docs: (any(d.kind == "csv" and d.rows for d in docs), "no non-empty CSV table in the knowledge folder"), _csv_lookup),
    "calculator": Tool("calculator", "Safe arithmetic (totals, discounts, percentages, conversions).",
                       'calculator args: {"expression": "e.g. 12*412.5*(1-0.05)+350"}',
                       [r"calculat", r"total", r"\bsum\b", r"discount", r"percent", r"convert", r"freight", r"multipl", r"cost of", r"quantit"],
                       lambda docs: (True, ""), _calc),
    "open_meteo_weather": Tool("open_meteo_weather", "3-day weather forecast for a city from the keyless Open-Meteo API.",
                               'open_meteo_weather args: {"city": "Rotterdam"}',
                               [r"weather", r"forecast", r"temperature", r"rain", r"storm", r"wind", r"sea state", r"climate"],
                               lambda docs: (True, ""), _weather),
    "current_date": Tool("current_date", "Today's date and weekday (deadlines, notice periods, 'how many days until').",
                         'current_date args: {}',
                         [r"today", r"current date", r"deadline", r"days until", r"expir", r"due date", r"how long until", r"as of now"],
                         lambda docs: (True, ""), _date),
}


def run_tool(name, args, ctx):
    t = REGISTRY.get(name)
    if not t:
        return f"unknown tool {name}"
    try:
        return t.fn(args if isinstance(args, dict) else {}, ctx)[:2000]
    except Exception as e:
        return f"tool error: {e}"


def hint_match(tool, text):
    m = re.search("|".join(tool.hints), text.lower())
    return m.group(0) if m else None
