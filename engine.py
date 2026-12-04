"""Flowline engine: the node types, {{ templates }} and the executor that runs a workflow graph.

A workflow is {id, name, active, nodes: [{id, type, label, x, y, params}], edges: [{from, port, to}]}.
Items are plain dicts. Every node takes the items arriving on its input and returns items per output port.
"""
import copy
import csv
import io
import json
import re
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
OUTPUT = ROOT / "output"
STATE = ROOT / "state"
OLLAMA = "http://localhost:11434"
MAX_ITEMS = 5000


class FlowError(Exception):
    """A problem the user can fix; shown on the node as-is."""


# ---------------------------------------------------------------- templates

TAG = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def lookup(data, path):
    """'response.body.0.name' -> value, or None if any step is missing."""
    cur = data
    for part in re.findall(r"[^.\[\]]+", str(path)):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and re.fullmatch(r"-?\d+", part):
            i = int(part)
            cur = cur[i] if -len(cur) <= i < len(cur) else None
        else:
            return None
    return cur


def _truncate(v, a):
    s, n = str(v if v is not None else ""), int(a or 80)
    return s if len(s) <= n else s[:max(n - 1, 0)] + "…"


FILTERS = {
    "upper": lambda v, a: str(v if v is not None else "").upper(),
    "lower": lambda v, a: str(v if v is not None else "").lower(),
    "trim": lambda v, a: str(v if v is not None else "").strip(),
    "json": lambda v, a: json.dumps(v, ensure_ascii=False),
    "length": lambda v, a: len(v) if isinstance(v, (str, list, dict)) else 0,
    "truncate": _truncate,
    "default": lambda v, a: a if v in (None, "", [], {}) else v,
    "strip_html": lambda v, a: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(v or ""))).strip(),
    "first": lambda v, a: v[0] if isinstance(v, list) and v else v,
    "join": lambda v, a: (a or ", ").join(map(str, v)) if isinstance(v, list) else v,
    "number": lambda v, a: float(v) if str(v).strip() not in ("", "None") else None,
}


def render(template, item, ctx):
    """Fill {{ path | filter:arg }} tags. A template that is exactly one tag keeps the value's own type."""
    if not isinstance(template, str) or "{{" not in template:
        return template
    scope = {**ctx, **item}

    def ev(expr):
        name, *filters = [p.strip() for p in expr.split("|")]
        v = lookup(scope, name)
        for f in filters:
            fname, _, arg = f.partition(":")
            fn = FILTERS.get(fname.strip())
            if not fn:
                raise FlowError(f"Unknown filter '{fname.strip()}'. Try one of: {', '.join(FILTERS)}")
            try:
                v = fn(v, arg.strip().strip("'\""))
            except (ValueError, TypeError) as e:
                raise FlowError(f"Filter '{fname.strip()}' failed on {v!r}: {e}")
        return v

    whole = TAG.fullmatch(template.strip())
    if whole:
        return ev(whole.group(1))

    def text(m):
        v = ev(m.group(1))
        return "" if v is None else json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
    return TAG.sub(text, template)


def set_path(d, path, value):
    """Set a dotted key, copying nested dicts on the way so other items aren't changed."""
    parts = path.split(".")
    for part in parts[:-1]:
        nxt = d.get(part)
        d[part] = dict(nxt) if isinstance(nxt, dict) else {}
        d = d[part]
    d[parts[-1]] = value


# ---------------------------------------------------------------- node registry

NODES = {}
GROUPS = ["Triggers", "Web", "AI", "Data", "Logic", "Files"]


def P(key, label, kind="text", default="", **extra):
    """A parameter. kind: text | template | code | number | select | bool | model"""
    return {"key": key, "label": label, "kind": kind, "default": default, **extra}


def node(type_, label, group, icon, desc, params=(), outputs=("out",), inputs=1, summary=""):
    def wrap(fn):
        NODES[type_] = {"type": type_, "label": label, "group": group, "icon": icon, "desc": desc, "params": list(params),
                        "outputs": list(outputs), "inputs": inputs, "summary": summary, "run": fn}
        return fn
    return wrap


def catalog():
    return [{k: v for k, v in spec.items() if k != "run"} for spec in NODES.values()]


def fetch_text(url, timeout=30):
    if not re.match(r"https?://", str(url or "")):
        raise FlowError(f"'{url}' isn't a web address (it should start with http:// or https://)")
    req = urllib.request.Request(url, headers={"User-Agent": "Flowline/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(10_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise FlowError(f"{url} answered {e.code} {e.reason}")
    except (urllib.error.URLError, OSError) as e:
        raise FlowError(f"Couldn't reach {url}: {getattr(e, 'reason', e)}")


# ---- triggers

@node("manual", "Manual trigger", "Triggers", "play", "Starts the workflow when you press Run", inputs=0, summary="When you press Run")
def _manual(p, items, ctx):
    return [{"triggered_at": ctx["$now"]}]


@node("schedule", "Schedule", "Triggers", "clock", "Runs the workflow every few minutes while it's switched on",
      [P("every", "Every (minutes)", "number", 60, min=1)], inputs=0, summary="Every {every} min")
def _schedule(p, items, ctx):
    return [{"triggered_at": ctx["$now"]}]


@node("webhook", "Webhook", "Triggers", "plug", "Runs when something sends a request to its local address",
      [P("path", "Path", "text", "inbox", help="Listens on http://127.0.0.1:8705/hook/<path> while the workflow is on"),
       P("sample", "Test data", "code", '{"message": "Printer is out of toner", "priority": "high"}',
         help="Used when you press Run, so you can test without sending a real request")],
      inputs=0, summary="/hook/{path}")
def _webhook(p, items, ctx):
    data = ctx.get("payload")
    if data is None:
        try:
            data = json.loads(p["sample"] or "{}")
        except ValueError as e:
            raise FlowError(f"Test data isn't valid JSON: {e}")
    data = data if isinstance(data, list) else [data]
    return [d if isinstance(d, dict) else {"body": d} for d in data]


# ---- web

@node("http", "HTTP request", "Web", "globe", "Calls a URL once per item and stores the response on the item",
      [P("method", "Method", "select", "GET", options=["GET", "POST", "PUT", "PATCH", "DELETE"]),
       P("url", "URL", "template", "https://api.github.com/repos/ollama/ollama/releases?per_page=5"),
       P("headers", "Headers", "code", "", help="One per line, like  Accept: application/json"),
       P("body", "Body", "code", "", help="Sent with POST, PUT and PATCH"),
       P("field", "Store response in", "text", "response"),
       P("fail", "Stop on 4xx and 5xx answers", "bool", True)],
      summary="{method} {url}")
def _http(p, items, ctx):
    out = []
    for it in items:
        url = str(render(p["url"], it, ctx) or "")
        if not re.match(r"https?://", url):
            raise FlowError(f"'{url}' isn't a web address (it should start with http:// or https://)")
        headers = {"User-Agent": "Flowline/1.0", "Accept": "application/json, text/plain, */*"}
        for line in str(render(p["headers"], it, ctx) or "").splitlines():
            k, sep, v = line.partition(":")
            if sep and k.strip():
                headers[k.strip()] = v.strip()
        data = None
        if p["method"] in ("POST", "PUT", "PATCH"):
            body = render(p["body"], it, ctx)
            body = body if isinstance(body, str) else json.dumps(body)
            data = (body or "").encode()
            headers.setdefault("Content-Type", "application/json" if (body or "").strip()[:1] in "[{" else "text/plain")
        req = urllib.request.Request(url, data=data, headers=headers, method=p["method"])
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                status, raw, ctype = r.status, r.read(5_000_000), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            status, raw, ctype = e.code, e.read(1_000_000), e.headers.get("Content-Type", "")
            if p["fail"]:
                raise FlowError(f"{p['method']} {url} answered {e.code} {e.reason}")
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise FlowError(f"{p['method']} {url} failed: {getattr(e, 'reason', e)}")
        text = raw.decode("utf-8", "replace")
        try:
            body = json.loads(text) if "json" in ctype or text.lstrip()[:1] in ("[", "{") else text
        except ValueError:
            body = text
        out.append({**it, (p["field"] or "response"): {"status": status, "body": body}})
    return out


def parse_feed(text):
    try:
        root = ET.fromstring(text.encode() if isinstance(text, str) else text)
    except ET.ParseError as e:
        raise FlowError(f"That isn't an RSS or Atom feed ({e})")
    tag = lambda el: el.tag.split("}")[-1]
    out = []
    for el in root.iter():
        if tag(el) not in ("item", "entry"):
            continue
        kids = list(el)

        def get(*names):
            for c in kids:
                if tag(c) in names and (c.text or "").strip():
                    return c.text.strip()
            return ""
        link = ""
        for c in kids:
            if tag(c) == "link":
                href = c.get("href")
                if href and c.get("rel", "alternate") == "alternate":
                    link = href
                    break
                if (c.text or "").strip():
                    link = c.text.strip()
                    break
        summary = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", get("description", "summary", "content"))).strip()
        out.append({"title": get("title"), "link": link, "published": get("pubDate", "published", "updated", "date"),
                    "summary": summary[:2000], "id": get("guid", "id") or link})
    return out


@node("rss", "Read RSS feed", "Web", "rss", "Turns each post in an RSS or Atom feed into an item",
      [P("url", "Feed URL", "template", "https://hnrss.org/frontpage")], summary="{url}")
def _rss(p, items, ctx):
    out = []
    for it in items or [{}]:
        out += parse_feed(fetch_text(str(render(p["url"], it, ctx))))
    return out


# ---- AI

@node("ollama", "Ask a local model", "AI", "message", "Sends a prompt to a model running in Ollama, once per item",
      [P("model", "Model", "model", "qwen2.5:7b"),
       P("prompt", "Prompt", "code", "In one plain sentence, what is this about?\n\n{{ title }}"),
       P("field", "Store answer in", "text", "ai"),
       P("json", "Ask for a JSON answer", "bool", False),
       P("temperature", "Temperature", "number", 0.3, min=0, max=2, step=0.1)],
      summary="{model}")
def _ollama(p, items, ctx):
    out = []
    for it in items:
        body = {"model": p["model"], "prompt": str(render(p["prompt"], it, ctx)), "stream": False,
                "options": {"temperature": float(p["temperature"])}}
        if p["json"]:
            body["format"] = "json"
        req = urllib.request.Request(OLLAMA + "/api/generate", json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                text = json.load(r).get("response", "").strip()
        except urllib.error.HTTPError as e:
            raise FlowError(f"Ollama said: {e.read().decode('utf-8', 'replace')[:200]}")
        except OSError as e:
            raise FlowError(f"Couldn't reach Ollama at {OLLAMA}. Is it running? ({e})")
        val = text
        if p["json"]:
            try:
                val = json.loads(text)
            except ValueError:
                pass
        out.append({**it, (p["field"] or "ai"): val})
    return out


# ---- data

@node("set", "Set fields", "Data", "pencil", "Adds or replaces fields on every item",
      [P("fields", "Fields", "code", "headline = {{ title | upper }}", help="One per line: name = value. Dots make nested fields."),
       P("keep", "Keep the other fields", "bool", True)], summary="{fields}")
def _set(p, items, ctx):
    pairs = []
    for line in str(p["fields"]).splitlines():
        if not line.strip():
            continue
        k, sep, v = line.partition("=")
        if not sep or not k.strip():
            raise FlowError(f"Can't read '{line.strip()}'. Write it as  name = value")
        pairs.append((k.strip(), v.strip()))
    out = []
    for it in items:
        new = dict(it) if p["keep"] else {}
        for k, v in pairs:
            set_path(new, k, render(v, it, ctx))
        out.append(new)
    return out


@node("split", "Split list", "Data", "list-tree", "Turns a list inside each item into separate items",
      [P("path", "List field", "text", "response.body"),
       P("keep", "Copy the parent's other fields", "bool", False)], summary="{path}")
def _split(p, items, ctx):
    out, top = [], p["path"].split(".")[0]
    for it in items:
        lst = lookup(it, p["path"])
        if lst is None:
            continue
        if not isinstance(lst, list):
            raise FlowError(f"'{p['path']}' holds a {type(lst).__name__}, not a list")
        base = {k: v for k, v in it.items() if k != top} if p["keep"] else {}
        out += [{**base, **el} if isinstance(el, dict) else {**base, "value": el} for el in lst]
    return out


@node("limit", "Limit", "Data", "list-end", "Keeps only the first or last few items",
      [P("count", "Keep", "number", 10, min=0), P("from", "Take from the", "select", "start", options=["start", "end"])],
      summary="Keep {count} from the {from}")
def _limit(p, items, ctx):
    n = max(int(float(p["count"])), 0)
    return items[:n] if p["from"] == "start" else items[len(items) - n:]


@node("sort", "Sort", "Data", "arrow-up-down", "Orders items by a field",
      [P("field", "Field", "text", "score"), P("order", "Order", "select", "descending", options=["ascending", "descending"]),
       P("numeric", "Compare as numbers", "bool", True)], summary="By {field}, {order}")
def _sort(p, items, ctx):
    def key(v):
        if v in (None, ""):
            return None
        if p["numeric"]:
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        return str(v).lower()
    keyed = [(key(lookup(it, p["field"])), it) for it in items]
    good = sorted((x for x in keyed if x[0] is not None), key=lambda x: x[0], reverse=p["order"] == "descending")
    return [it for _, it in good] + [it for k, it in keyed if k is None]  # items without the field go last


@node("dedupe", "Remove duplicates", "Data", "copy", "Drops items whose key was already seen, in this run or earlier runs",
      [P("key", "Key", "template", "{{ id }}"),
       P("remember", "Remember between runs", "bool", True, help="Then only items never seen before get through, which is how 'new posts only' works")],
      summary="By {key}")
def _dedupe(p, items, ctx):
    path = STATE / f"{ctx['workflow_id']}-{ctx['node_id']}.json"
    seen = set(json.loads(path.read_text())) if p["remember"] and path.exists() else set()
    out = []
    for it in items:
        k = str(render(p["key"], it, ctx))
        if k not in seen:
            seen.add(k)
            out.append(it)
    if p["remember"]:
        STATE.mkdir(exist_ok=True)
        path.write_text(json.dumps(sorted(seen)[-20000:]))
    return out


@node("aggregate", "Combine items", "Data", "layers", "Merges all items into one, as joined text or as a list",
      [P("mode", "Combine as", "select", "text", options=["text", "list"]),
       P("template", "Each item as", "template", "- {{ title }}", help="Used when combining as text"),
       P("separator", "Between items", "text", "\\n"),
       P("field", "Store in", "text", "combined")], summary="Into {field}")
def _aggregate(p, items, ctx):
    if p["mode"] == "list":
        val = items
    else:
        sep = str(p["separator"]).replace("\\n", "\n").replace("\\t", "\t")
        val = sep.join(str(render(p["template"], it, ctx)) for it in items)
    return [{(p["field"] or "combined"): val, "count": len(items)}]


@node("extract", "Extract with regex", "Data", "scan", "Pulls text out of a field with a regular expression",
      [P("source", "Text to search", "template", "{{ summary }}"), P("pattern", "Pattern", "text", r"(\d+) points"),
       P("field", "Store in", "text", "match"), P("all", "Every match, as a list", "bool", False)], summary="/{pattern}/")
def _extract(p, items, ctx):
    try:
        rx = re.compile(p["pattern"])
    except re.error as e:
        raise FlowError(f"That pattern doesn't work: {e}")
    grab = lambda m: m.group(1) if rx.groups == 1 else list(m.groups()) if rx.groups else m.group(0)
    out = []
    for it in items:
        text = str(render(p["source"], it, ctx) or "")
        if p["all"]:
            val = [grab(m) for m in rx.finditer(text)]
        else:
            m = rx.search(text)
            val = grab(m) if m else None
        out.append({**it, (p["field"] or "match"): val})
    return out


# ---- logic

def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        raise FlowError(f"'{x}' isn't a number")


def _regex(a, b):
    try:
        return re.search(str(b), str(a)) is not None
    except re.error as e:
        raise FlowError(f"That pattern doesn't work: {e}")


OPS = {
    "equals": lambda a, b: str(a).strip() == str(b).strip(),
    "does not equal": lambda a, b: str(a).strip() != str(b).strip(),
    "contains": lambda a, b: str(b).strip().lower() in str(a if a is not None else "").lower(),
    "does not contain": lambda a, b: str(b).strip().lower() not in str(a if a is not None else "").lower(),
    "is greater than": lambda a, b: _num(a) > _num(b),
    "is less than": lambda a, b: _num(a) < _num(b),
    "is empty": lambda a, b: a in (None, "", [], {}),
    "is not empty": lambda a, b: a not in (None, "", [], {}),
    "matches pattern": _regex,
}


@node("if", "If", "Logic", "branch", "Sends each item down the true path or the false path",
      [P("value", "Value", "template", "{{ priority }}"), P("op", "Condition", "select", "equals", options=list(OPS)),
       P("compare", "Compared with", "template", "high")], outputs=("true", "false"), summary="{value} {op} {compare}")
def _if(p, items, ctx):
    yes, no = [], []
    for it in items:
        (yes if OPS[p["op"]](render(p["value"], it, ctx), render(p["compare"], it, ctx)) else no).append(it)
    return {"true": yes, "false": no}


@node("wait", "Wait", "Logic", "hourglass", "Pauses before passing items on, to go easy on an API",
      [P("seconds", "Seconds", "number", 2, min=0, max=600)], summary="{seconds} s")
def _wait(p, items, ctx):
    time.sleep(min(max(float(p["seconds"]), 0), 600))
    return items


# ---- files

def safe_output(name):
    if not str(name or "").strip():
        raise FlowError("The file name is empty")
    base = OUTPUT.resolve()
    path = (base / str(name).strip()).resolve()
    if base not in path.parents:
        raise FlowError("Files can only be written inside Flowline's output folder")
    return path


@node("write", "Write file", "Files", "file-down", "Saves items to a file in Flowline's output folder",
      [P("filename", "File name", "template", "digest-{{ $today }}.md"),
       P("format", "Format", "select", "markdown", options=["markdown", "text", "json", "jsonl", "csv"]),
       P("template", "Each item as", "code", "- [{{ title }}]({{ link }})", help="Used for markdown and text"),
       P("append", "Add to the end of the file", "bool", False)], summary="output/{filename}")
def _write(p, items, ctx):
    path = safe_output(render(p["filename"], items[0] if items else {}, ctx))
    fmt, append = p["format"], bool(p["append"])
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt in ("markdown", "text"):
        chunk = "\n".join(str(render(p["template"], it, ctx)) for it in items) + "\n"
    elif fmt == "jsonl":
        chunk = "".join(json.dumps(it, ensure_ascii=False) + "\n" for it in items)
    elif fmt == "json":
        old = json.loads(path.read_text(encoding="utf-8")) if append and path.exists() else []
        chunk, append = json.dumps((old if isinstance(old, list) else [old]) + items, indent=2, ensure_ascii=False), False
    else:
        cols = list(dict.fromkeys(k for it in items for k in it))
        buf = io.StringIO()
        w = csv.DictWriter(buf, cols, extrasaction="ignore")
        if not (append and path.exists() and path.stat().st_size):
            w.writeheader()
        w.writerows({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for k, v in it.items()} for it in items)
        chunk = buf.getvalue()
    with open(path, "a" if append else "w", encoding="utf-8", newline="") as f:
        f.write(chunk)
    return [{"file": path.relative_to(OUTPUT.resolve()).as_posix(), "written": len(items), "bytes": path.stat().st_size}]


@node("read", "Read file", "Files", "file-text", "Loads a JSON, JSON Lines, CSV or text file as items",
      [P("path", "File", "template", "output/inbox.jsonl", help="Relative to the Flowline folder, or a full path"),
       P("format", "Format", "select", "auto", options=["auto", "json", "jsonl", "csv", "lines"])], summary="{path}")
def _read(p, items, ctx):
    path = Path(str(render(p["path"], (items or [{}])[0], ctx)).strip())
    path = path if path.is_absolute() else ROOT / path
    if not path.is_file():
        raise FlowError(f"There's no file at {path}")
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    fmt = p["format"]
    if fmt == "auto":
        fmt = {".json": "json", ".jsonl": "jsonl", ".ndjson": "jsonl", ".csv": "csv"}.get(path.suffix.lower(), "lines")
    try:
        if fmt == "json":
            data = json.loads(text)
            rows = data if isinstance(data, list) else [data]
        elif fmt == "jsonl":
            rows = [json.loads(l) for l in text.splitlines() if l.strip()]
        elif fmt == "csv":
            rows = list(csv.DictReader(io.StringIO(text)))
        else:
            rows = [{"line": l, "number": i} for i, l in enumerate(text.splitlines(), 1) if l.strip()]
    except ValueError as e:
        raise FlowError(f"{path.name} isn't valid {fmt}: {e}")
    return [r if isinstance(r, dict) else {"value": r} for r in rows]


# ---------------------------------------------------------------- executor

def params_for(n):
    p = {d["key"]: d["default"] for d in NODES[n["type"]]["params"]}
    p.update(n.get("params") or {})
    return p


def topo(nodes, edges):
    indeg = {n["id"]: 0 for n in nodes}
    nxt = defaultdict(list)
    for e in edges:
        indeg[e["to"]] += 1
        nxt[e["from"]].append(e["to"])
    queue, order = [i for i, d in indeg.items() if d == 0], []
    while queue:
        i = queue.pop(0)
        order.append(i)
        for t in nxt[i]:
            indeg[t] -= 1
            if indeg[t] == 0:
                queue.append(t)
    if len(order) != len(nodes):
        raise FlowError("The workflow goes in a circle. Remove one of the connections in the loop")
    return order


def validate(wf):
    if not isinstance(wf.get("nodes"), list) or not isinstance(wf.get("edges"), list):
        raise FlowError("A workflow needs nodes and edges lists")
    ids = set()
    for n in wf["nodes"]:
        if n.get("type") not in NODES:
            raise FlowError(f"Unknown node type '{n.get('type')}'")
        if n.get("id") in ids:
            raise FlowError(f"Two nodes share the id '{n.get('id')}'")
        ids.add(n["id"])
    byid = {n["id"]: n for n in wf["nodes"]}
    for e in wf["edges"]:
        if e.get("from") not in ids or e.get("to") not in ids:
            raise FlowError("A connection points at a node that doesn't exist")
        if e.get("port", "out") not in NODES[byid[e["from"]]["type"]]["outputs"]:
            raise FlowError(f"'{byid[e['from']].get('label')}' has no output called '{e.get('port')}'")
        if not NODES[byid[e["to"]]["type"]]["inputs"]:
            raise FlowError("Triggers can't receive connections")
    topo(wf["nodes"], wf["edges"])


def trim(v, depth=0):
    """Shrink a value for display in the editor: long strings, long lists, deep nesting."""
    if isinstance(v, str):
        return v if len(v) <= 3000 else v[:3000] + f"… ({len(v):,} characters)"
    if isinstance(v, list):
        return [trim(x, depth + 1) for x in v[:50]] + ([f"… {len(v) - 50} more"] if len(v) > 50 else [])
    if isinstance(v, dict):
        return {k: trim(x, depth + 1) for k, x in v.items()} if depth < 6 else "{…}"
    return v


def run(wf, trigger="manual", start=None, payload=None, on_update=None, run_id=None):
    """Run a workflow. start = the trigger node to begin from (None = every trigger). Returns the run record."""
    validate(wf)
    nodes = {n["id"]: n for n in wf["nodes"]}
    order = topo(wf["nodes"], wf["edges"])
    starts = {start} if start else {i for i in order if not NODES[nodes[i]["type"]]["inputs"]}
    reach = set(starts)
    for i in order:  # topological order, so one pass finds everything downstream
        if i in reach:
            reach.update(e["to"] for e in wf["edges"] if e["from"] == i)
    now = datetime.now()
    rec = {"id": run_id or uuid.uuid4().hex[:12], "workflow_id": wf.get("id", ""), "workflow": wf.get("name", ""),
           "trigger": trigger, "started": now.isoformat(timespec="seconds"), "status": "running", "ms": 0, "error": None,
           "nodes": {i: {"status": "waiting"} for i in order if i in reach}}
    ctx = {"$now": now.isoformat(timespec="seconds"), "$today": now.date().isoformat(), "$workflow": wf.get("name", ""),
           "workflow_id": wf.get("id", "test"), "payload": payload}
    update = on_update or (lambda r: None)
    outputs, t0 = {}, time.perf_counter()
    update(rec)
    for i in order:
        if i not in reach:
            continue
        n, spec, nrec = nodes[i], NODES[nodes[i]["type"]], rec["nodes"][i]
        if rec["status"] == "error":
            nrec["status"] = "skipped"
            continue
        items = []
        if spec["inputs"]:
            items = [it for e in wf["edges"] if e["to"] == i for it in outputs.get(e["from"], {}).get(e.get("port", "out"), [])]
            if not items:
                nrec.update(status="skipped", items_in=0)
                continue
        nrec["status"] = "running"
        update(rec)
        ctx["node_id"] = i
        t = time.perf_counter()
        try:
            res = spec["run"](params_for(n), copy.deepcopy(items), ctx)
            if isinstance(res, list):
                res = {spec["outputs"][0]: res}
            res = {port: [x if isinstance(x, dict) else {"value": x} for x in v[:MAX_ITEMS]] for port, v in res.items()}
            outputs[i] = res
            nrec.update(status="ok", items_in=len(items), counts={k: len(v) for k, v in res.items()},
                        output={k: trim(v) for k, v in res.items()})
        except FlowError as e:
            nrec.update(status="error", items_in=len(items), error=str(e))
        except Exception as e:  # a bug in one node shouldn't take the server down
            nrec.update(status="error", items_in=len(items), error=f"{type(e).__name__}: {e}")
        nrec["ms"] = round((time.perf_counter() - t) * 1000)
        if nrec["status"] == "error":
            rec["status"], rec["error"] = "error", f"{n.get('label') or spec['label']}: {nrec['error']}"
        update(rec)
    if rec["status"] == "running":
        rec["status"] = "ok"
    rec["ms"] = round((time.perf_counter() - t0) * 1000)
    update(rec)
    return rec
