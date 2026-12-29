#!/usr/bin/env python3
"""A stand-in for the model server, so that the agent can be tested without a graphics card.

A request "PLAN [step, ...]" is carried out literally: each step is {"think", "text", "calls": [[tool, arguments], ...], "slow": seconds, "raw": arguments text}.
  fake_model.py launch STATEDIR PORT MODEL CONTEXT     replace the running one, like `strata launch --restart`
"""
import http.server, json, os, signal, subprocess, sys, time
from pathlib import Path

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, o):
        b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.send({"status": "ok", "model": MODEL, "max_context": CTX})
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); m = q["messages"]
        with open(DIR / "requests.jsonl", "a") as f: f.write(json.dumps({"model": q["model"], "n": len(m), "last": m[-1]}) + "\n")
        open_calls = {c["id"] for x in m for c in x.get("tool_calls") or []} - {x["tool_call_id"] for x in m if x["role"] == "tool"}
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        def out(delta, finish=None): self.wfile.write(b"data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}).encode() + b"\n\n"); self.wfile.flush()
        used = 1000
        if open_calls: out({"content": f"PROTOCOL ERROR: calls without a result {open_calls}"}, "stop"); return
        if "will be replaced by your next answer" in str(m[-1]["content"]): s = {"text": "SUMMARY: all well so far."}
        else:
            i = max((k for k, x in enumerate(m) if x["role"] == "user"), default=0); t = m[i]["content"]
            plan = json.JSONDecoder().raw_decode(t[t.index("PLAN ") + 5:])[0] if "PLAN " in t else [{"text": f"You said: {t}"}]
            k = sum(x["role"] == "assistant" for x in m[i:]) + (1 if "SUMMARY:" in t else 0); s = plan[k] if k < len(plan) else {"text": "All steps done."}
        try:
            for w in s.get("think", "").split(" "):
                if w: out({"reasoning_content": w + " "})
            for w in s.get("text", "").split(" "): out({"content": w + " "}); time.sleep(s.get("slow", 0))
            for n, (name, a) in enumerate(s.get("calls", [])):
                a = a if isinstance(a, str) else json.dumps(a); out({"tool_calls": [{"index": n, "id": f"c{len(m)}_{n}", "function": {"name": name, "arguments": ""}}]})
                for z in range(0, len(a), 500): out({"tool_calls": [{"index": n, "function": {"arguments": a[z:z + 500]}}]})
            out({}, "tool_calls" if s.get("calls") else "stop")
            self.wfile.write(b"data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": s.get("used", used), "completion_tokens": 10}}).encode() + b"\n\ndata: [DONE]\n\n")
        except OSError: pass

if __name__ == "__main__":
    act, d, PORT, MODEL, CTX = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4], int(sys.argv[5]); DIR = d
    if act == "launch":
        if (d / "pid").exists():
            try: os.kill(int((d / "pid").read_text()), signal.SIGTERM)
            except ProcessLookupError: pass
            time.sleep(0.2)
        print("loading the experts ...", flush=True)
        p = subprocess.Popen([sys.executable, __file__, "serve", *sys.argv[2:]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        (d / "pid").write_text(str(p.pid)); time.sleep(0.3)
    else:
        http.server.ThreadingHTTPServer.allow_reuse_address = True
        http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
