"""Flowline: build automations by wiring nodes together on a canvas, like a small local n8n.

python flowline.py                  open the editor at http://127.0.0.1:8705
python flowline.py --run <id>       run one workflow once from the command line, for Task Scheduler
python flowline.py --selfcheck
Workflows live in workflows/, run history in runs/, written files in output/.
"""
import argparse
import json
import re
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import engine

ROOT = Path(__file__).parent
STATIC, WF_DIR, RUN_DIR = ROOT / "static", ROOT / "workflows", ROOT / "runs"
PORT = 8705
LIVE, RUNNING, LOCK = {}, set(), threading.Lock()  # run id -> latest snapshot; workflow ids with a run in progress
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}


# ---------------------------------------------------------------- storage

def wf_path(wid):
    if not re.fullmatch(r"[a-z0-9-]{1,64}", str(wid)):
        raise KeyError(wid)
    return WF_DIR / f"{wid}.json"


def load_wf(wid):
    return json.loads(wf_path(wid).read_text(encoding="utf-8"))


def all_wfs():
    out = []
    for p in WF_DIR.glob("*.json"):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda w: w.get("updated", ""), reverse=True)


def save_wf(wf):
    engine.validate(wf)
    if not wf.get("id"):
        slug = re.sub(r"[^a-z0-9]+", "-", wf.get("name", "workflow").lower()).strip("-")[:40] or "workflow"
        wf["id"] = f"{slug}-{uuid.uuid4().hex[:4]}"
    wf["name"] = str(wf.get("name") or "Untitled workflow")[:120]
    wf["active"] = bool(wf.get("active"))
    wf["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    WF_DIR.mkdir(exist_ok=True)
    wf_path(wf["id"]).write_text(json.dumps(wf, indent=2, ensure_ascii=False), encoding="utf-8")
    return wf


def runs_for(wid):
    p = RUN_DIR / f"{wid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def record_run(rec):
    with LOCK:
        RUN_DIR.mkdir(exist_ok=True)
        runs = [rec] + [r for r in runs_for(rec["workflow_id"]) if r["id"] != rec["id"]]
        (RUN_DIR / f"{rec['workflow_id']}.json").write_text(json.dumps(runs[:30], ensure_ascii=False), encoding="utf-8")


def start_run(wf, trigger, start=None, payload=None):
    """Run in the background; the editor polls /api/runs/<id> to light nodes up as they finish."""
    rid = uuid.uuid4().hex[:12]
    with LOCK:
        if wf["id"] in RUNNING and trigger != "manual":
            return None  # a slow scheduled run is still going; don't pile another on top
        RUNNING.add(wf["id"])
        LIVE[rid] = {"id": rid, "workflow_id": wf["id"], "status": "running", "nodes": {}}

    def snapshot(rec):
        with LOCK:
            LIVE[rid] = json.loads(json.dumps(rec, default=str))

    def go():
        try:
            rec = engine.run(wf, trigger, start, payload, on_update=snapshot, run_id=rid)
        except engine.FlowError as e:
            rec = {"id": rid, "workflow_id": wf["id"], "workflow": wf.get("name"), "trigger": trigger, "status": "error",
                   "error": str(e), "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "ms": 0, "nodes": {}}
            snapshot(rec)
        record_run(rec)
        with LOCK:
            RUNNING.discard(wf["id"])
            for old in list(LIVE)[:-200]:
                LIVE.pop(old, None)
    threading.Thread(target=go, daemon=True).start()
    return rid


def scheduler():
    last = {}
    while True:
        time.sleep(10)
        for wf in all_wfs():
            if not wf.get("active"):
                continue
            for n in wf["nodes"]:
                if n["type"] != "schedule":
                    continue
                key, every = (wf["id"], n["id"]), max(float(engine.params_for(n)["every"]), 1) * 60
                if key not in last:
                    last[key] = time.time()  # first run comes one interval after switching on
                elif time.time() - last[key] >= every:
                    last[key] = time.time()
                    start_run(wf, "schedule", n["id"])


# ---------------------------------------------------------------- http

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def allowed(self):
        port = self.server.server_port
        if self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return True
        self.send(403, {"error": "unexpected host"})  # blocks DNS-rebinding pages from driving the API

    def body(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        return raw

    def do_GET(self):
        if not self.allowed():
            return
        u = urlparse(self.path)
        parts = [p for p in u.path.split("/") if p]
        try:
            if not parts:
                return self.send(200, (STATIC / "index.html").read_bytes(), TYPES[".html"])
            if parts[0] == "static" and len(parts) == 2 and re.fullmatch(r"[a-z]+\.(css|js)", parts[1]):
                f = STATIC / parts[1]
                return self.send(200, f.read_bytes(), TYPES[f.suffix]) if f.exists() else self.send(404, {"error": "Not found"})
            if parts[0] == "hook" and len(parts) == 2:
                return self.hook(parts[1], {k: v[0] for k, v in parse_qs(u.query).items()})
            if parts[:2] == ["api", "nodes"]:
                return self.send(200, {"nodes": engine.catalog(), "groups": engine.GROUPS, "port": self.server.server_port})
            if parts[:2] == ["api", "models"]:
                return self.send(200, {"models": ollama_models()})
            if parts == ["api", "workflows"]:
                out = []
                for w in all_wfs():
                    last = (runs_for(w["id"]) or [None])[0]
                    out.append({"id": w["id"], "name": w["name"], "active": w.get("active", False), "nodes": len(w["nodes"]),
                                "updated": w.get("updated"), "last": last and {k: last.get(k) for k in ("status", "started", "ms")}})
                return self.send(200, out)
            if parts[:2] == ["api", "workflows"] and len(parts) == 3:
                return self.send(200, load_wf(parts[2]))
            if parts[:2] == ["api", "workflows"] and len(parts) == 4 and parts[3] == "runs":
                runs = runs_for(parts[2])
                return self.send(200, [{k: r.get(k) for k in ("id", "trigger", "started", "ms", "status", "error")} for r in runs])
            if parts[:2] == ["api", "runs"] and len(parts) == 3:
                with LOCK:
                    live = LIVE.get(parts[2])
                if live:
                    return self.send(200, live)
                wid = parse_qs(u.query).get("wf", [""])[0]
                found = next((r for r in runs_for(wid) if r["id"] == parts[2]), None) if wid else None
                return self.send(200, found) if found else self.send(404, {"error": "No such run"})
        except (KeyError, FileNotFoundError):
            return self.send(404, {"error": "Not found"})
        self.send(404, {"error": "Not found"})

    def do_POST(self):
        if not self.allowed():
            return
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        if parts and parts[0] == "hook" and len(parts) == 2:
            raw = self.body()
            try:
                payload = json.loads(raw) if raw.strip() else {}
            except ValueError:
                payload = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()} or {"body": raw.decode("utf-8", "replace")}
            return self.hook(parts[1], payload)
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send(400, {"error": "Send JSON"})  # cross-site forms can't send JSON, so they can't edit workflows
        try:
            data = json.loads(self.body() or b"{}")
            if parts == ["api", "workflows"]:
                return self.send(200, save_wf(data))
            if parts[:2] == ["api", "workflows"] and len(parts) == 4:
                wid, action = parts[2], parts[3]
                if action == "delete":
                    wf_path(wid).unlink(missing_ok=True)
                    (RUN_DIR / f"{wid}.json").unlink(missing_ok=True)
                    return self.send(200, {"ok": True})
                if action == "run":
                    wf = load_wf(wid)
                    engine.validate(wf)
                    return self.send(200, {"run_id": start_run(wf, "manual", data.get("start"))})
        except engine.FlowError as e:
            return self.send(400, {"error": str(e)})
        except (KeyError, FileNotFoundError):
            return self.send(404, {"error": "Not found"})
        except ValueError:
            return self.send(400, {"error": "That isn't valid JSON"})
        self.send(404, {"error": "Not found"})

    def hook(self, path, payload):
        started = []
        for wf in all_wfs():
            if not wf.get("active"):
                continue
            for n in wf["nodes"]:
                if n["type"] == "webhook" and str(engine.params_for(n)["path"]).strip("/") == path:
                    started.append(start_run(wf, "webhook", n["id"], payload))
        if not started:
            return self.send(404, {"error": f"No switched-on workflow listens on /hook/{path}"})
        self.send(202, {"ok": True, "runs": [r for r in started if r]})


def ollama_models():
    try:
        import urllib.request
        with urllib.request.urlopen(engine.OLLAMA + "/api/tags", timeout=3) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError):
        return []


# ---------------------------------------------------------------- examples

def N(id_, type_, x, y, label=None, **params):
    return {"id": id_, "type": type_, "label": label or engine.NODES[type_]["label"], "x": x, "y": y, "params": params}


EXAMPLES = [
    {"id": "hacker-news-digest", "name": "Hacker News digest", "active": False,
     "nodes": [N("t", "manual", 40, 200), N("feed", "rss", 380, 200, "Front page", url="https://hnrss.org/frontpage?count=20"),
               N("lim", "limit", 720, 200, "Top 6", count=6),
               N("ai", "ollama", 1060, 200, "One-line gist", prompt="Explain in one plain sentence what this link is about. Don't start with 'This'.\n\nTitle: {{ title }}", field="gist"),
               N("out", "write", 1400, 200, "Save digest", filename="hn-digest-{{ $today }}.md",
                 template="- [{{ title }}]({{ link }}): {{ gist }}")],
     "edges": [{"from": "t", "port": "out", "to": "feed"}, {"from": "feed", "port": "out", "to": "lim"},
               {"from": "lim", "port": "out", "to": "ai"}, {"from": "ai", "port": "out", "to": "out"}]},
    {"id": "ollama-release-watch", "name": "New Ollama releases", "active": False,
     "nodes": [N("t", "schedule", 40, 200, "Every hour", every=60), N("api", "http", 380, 200, "GitHub releases"),
               N("each", "split", 720, 200, "Each release", path="response.body"),
               N("new", "dedupe", 1060, 200, "Only new ones", key="{{ id }}"),
               N("pick", "set", 1400, 200, "Pick fields", keep=False,
                 fields="version = {{ tag_name }}\nurl = {{ html_url }}\npublished = {{ published_at }}"),
               N("log", "write", 1740, 200, "Log", filename="ollama-releases.jsonl", format="jsonl", append=True)],
     "edges": [{"from": "t", "port": "out", "to": "api"}, {"from": "api", "port": "out", "to": "each"},
               {"from": "each", "port": "out", "to": "new"}, {"from": "new", "port": "out", "to": "pick"},
               {"from": "pick", "port": "out", "to": "log"}]},
    {"id": "webhook-inbox", "name": "Webhook inbox", "active": False,
     "nodes": [N("in", "webhook", 40, 220, "Incoming", path="inbox"), N("urgent", "if", 380, 220, "Urgent?"),
               N("stamp", "set", 720, 120, "Stamp it", fields="received = {{ $now }}"),
               N("u", "write", 1060, 120, "Urgent log", filename="urgent.jsonl", format="jsonl", append=True),
               N("rest", "write", 720, 340, "Everything else", filename="inbox.jsonl", format="jsonl", append=True)],
     "edges": [{"from": "in", "port": "out", "to": "urgent"}, {"from": "urgent", "port": "true", "to": "stamp"},
               {"from": "stamp", "port": "out", "to": "u"}, {"from": "urgent", "port": "false", "to": "rest"}]},
]


def seed():
    if not WF_DIR.exists() or not any(WF_DIR.glob("*.json")):
        for wf in EXAMPLES:
            save_wf(json.loads(json.dumps(wf)))


# ---------------------------------------------------------------- self-check

def selfcheck():
    ctx = {"$today": "2026-11-28"}
    it = {"title": "Hello <b>world</b>", "n": "41", "tags": ["a", "b"], "deep": {"list": [{"x": 7}]}}
    assert engine.render("{{ deep.list.0.x }}", it, ctx) == 7  # a lone tag keeps its type
    assert engine.render("Title: {{ title | strip_html | upper }}!", it, ctx) == "Title: HELLO WORLD!"
    assert engine.render("{{ missing | default:none }} {{ tags | join:+ }} {{ $today }}", it, ctx) == "none a+b 2026-11-28"
    assert engine.render("{{ title | truncate:5 }}", it, ctx) == "Hell…"
    try:
        engine.render("{{ title | shout }}", it, ctx)
        raise AssertionError("unknown filter accepted")
    except engine.FlowError:
        pass

    feed = engine.parse_feed("""<rss><channel><item><title>A</title><link>https://a.example/</link><guid>1</guid>
        <description>&lt;p&gt;Hi&lt;/p&gt;</description></item></channel></rss>""")
    assert feed == [{"title": "A", "link": "https://a.example/", "published": "", "summary": "Hi", "id": "1"}], feed
    atom = engine.parse_feed('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title>'
                             '<link rel="alternate" href="https://b.example/"/><id>x</id></entry></feed>')
    assert atom[0]["link"] == "https://b.example/" and atom[0]["id"] == "x"

    with tempfile.TemporaryDirectory() as d:
        engine.OUTPUT, engine.STATE = Path(d) / "out", Path(d) / "state"
        data = '[{"id": 1, "score": 5, "p": "high"}, {"id": 2, "score": 50, "p": "low"}, {"id": 2, "score": 9, "p": "high"}, {"id": 3, "p": "low"}]'
        wf = {"id": "t", "name": "Test", "nodes": [
            N("in", "webhook", 0, 0, sample=data), N("dd", "dedupe", 0, 0, remember=True),
            N("srt", "sort", 0, 0, field="score"), N("if", "if", 0, 0, value="{{ p }}", compare="HIGH ", op="contains"),
            N("set", "set", 0, 0, fields="label = #{{ id }}: {{ score | default:? }}\nmeta.seen = yes"),
            N("agg", "aggregate", 0, 0, template="{{ label }}", separator=", "),
            N("w", "write", 0, 0, filename="sub/out.md", template="{{ combined }}"),
            N("w2", "write", 0, 0, filename="low.csv", format="csv")],
            "edges": [{"from": "in", "port": "out", "to": "dd"}, {"from": "dd", "port": "out", "to": "srt"},
                      {"from": "srt", "port": "out", "to": "if"}, {"from": "if", "port": "true", "to": "set"},
                      {"from": "set", "port": "out", "to": "agg"}, {"from": "agg", "port": "out", "to": "w"},
                      {"from": "if", "port": "false", "to": "w2"}]}
        rec = engine.run(wf)
        assert rec["status"] == "ok", rec
        assert rec["nodes"]["dd"]["counts"] == {"out": 3}
        assert [x["id"] for x in rec["nodes"]["srt"]["output"]["out"]] == [2, 1, 3]  # 50, 5, then missing score last
        assert rec["nodes"]["if"]["counts"] == {"true": 1, "false": 2}
        assert rec["nodes"]["set"]["output"]["out"][0]["meta"] == {"seen": "yes"}
        assert (engine.OUTPUT / "sub" / "out.md").read_text() == "#1: 5\n"
        assert (engine.OUTPUT / "low.csv").read_text().splitlines()[0] == "id,score,p"
        again = engine.run(wf)  # dedupe remembers: nothing new gets through, so everything after it is skipped
        assert again["nodes"]["dd"]["counts"] == {"out": 0} and again["nodes"]["srt"]["status"] == "skipped", again["nodes"]

        bad = json.loads(json.dumps(wf))
        bad["nodes"][6]["params"]["filename"] = "../../escape.md"
        bad["nodes"][1]["params"]["remember"] = False
        res = engine.run(bad)
        assert res["status"] == "error" and "output folder" in res["error"] and not (Path(d).parent / "escape.md").exists(), res
        assert res["nodes"]["w2"]["status"] in ("ok", "skipped")

        loop = {"id": "l", "name": "Loop", "nodes": [N("a", "set", 0, 0), N("b", "set", 0, 0)],
                "edges": [{"from": "a", "port": "out", "to": "b"}, {"from": "b", "port": "out", "to": "a"}]}
        for broken in (loop, {**wf, "edges": wf["edges"] + [{"from": "set", "port": "out", "to": "in"}]},
                       {**wf, "edges": [{"from": "if", "port": "maybe", "to": "set"}]}):
            try:
                engine.validate(broken)
                raise AssertionError("invalid workflow accepted")
            except engine.FlowError:
                pass
    for wf in EXAMPLES:
        engine.validate(wf)
    print("selfcheck passed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", metavar="WORKFLOW_ID")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--selfcheck", action="store_true")
    a = ap.parse_args()
    if a.selfcheck:
        return selfcheck()
    seed()
    if a.run:
        rec = engine.run(load_wf(a.run), "manual")
        record_run(rec)
        for nid, r in rec["nodes"].items():
            print(f"{r['status']:<8} {nid:<12} {sum((r.get('counts') or {}).values()):>5} items  {r.get('error') or ''}")
        sys.exit(0 if rec["status"] == "ok" else 1)
    threading.Thread(target=scheduler, daemon=True).start()
    url = f"http://127.0.0.1:{a.port}"
    print(f"Flowline on {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        webbrowser.open(url)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
