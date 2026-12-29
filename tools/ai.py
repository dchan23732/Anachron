#!/usr/bin/env python3
"""Host side of the agent that lives inside Anachron (src/anachron/AI/AI.C).

  ./anachron ai                        open the workspace "main" in a window, with the agent running in it
  ./anachron ai -w two --model helper  another workspace, another model
  ./anachron ai --task "..."           give it a request at once (@FILE reads it from a file)
  ./anachron ai --task "..." --headless --load    no window; may start the model by itself; ends when the work is done

The agent decides and acts inside the machine. This relay only passes text to the model, keeps the conversation where a crash cannot
reach it, takes a checkpoint before each request, restarts a machine that hangs, and starts or switches models (config/models.toml).
"""
import argparse, fcntl, json, os, queue, re, shutil, struct, subprocess, sys, threading, time, tomllib, urllib.error, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tools"))
import vmctl; from agent import Link, LinkDown, crc

CONFIG = Path(os.environ.get("ANACHRON_AI_CONFIG", ROOT / "config/models.toml"))
S = lambda d: {"type": "string", "description": d}
N = lambda d: {"type": "integer", "description": d}
def tool(name, text, need, /, **props): return {"type": "function", "function": {"name": name, "description": text, "parameters": {"type": "object", "properties": props, "required": need}}}
TOOLS = [
    tool("run", "Run a command line, or a script of several lines, in the shell. Returns the exit code and the output (long output is shortened in the middle).", ["command"],
         command=S("one or more lines"), timeout=N("seconds before it is stopped, default 60")),
    tool("read_file", "Read part of a text file.", ["path"], path=S("full path"), line=N("first line, default 1"), lines=N("how many lines, default 200, at most 400")),
    tool("write_file", "Create or replace a whole text file.", ["path", "content"], path=S("full path"), content=S("everything the file shall hold")),
    tool("edit_file", "Replace one passage of a text file. old_text must occur exactly once; copy it exactly, tabs included.", ["path", "old_text", "new_text"],
         path=S("full path"), old_text=S("the passage as it is now"), new_text=S("what takes its place")),
    tool("search", "Find text in files, subdirectories included, ignoring case. Gives file, line number and line.", ["text", "path"], text=S("plain text, no wildcards"), path=S(r"for example D:\SRC\DOS\*.ASM")),
    tool("list_files", "List a directory.", ["path"], path=S(r"directory or pattern, for example D:\SRC\*.*")),
    tool("try_system", "Install IO.SYS, MSDOS.SYS, COMMAND.COM and, if it is there, the kernel HEART.SYS from a directory into the spare slot and restart on them once. The result comes after the restart.", ["directory"], directory=S("holds all three files")),
    tool("use_model", "Continue this conversation with another model. Takes minutes, so only for a real change of work. Models: {models}", ["name", "reason"], name=S("model name"), reason=S("one sentence for the user")),
]
MAP = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2011": "-", "\u2026": "...", "\u2022": "\u00b7", "\u00a0": " ", "\u202f": " ",
                     "\u2192": "->", "\u2190": "<-", "\u21d2": "=>", "\u2713": "\u221a", "\u2705": "\u221a", "\u2714": "\u221a", "\u274c": "x", "\u2717": "x", "\ufe0f": "", "\u00d7": "x", "\u2212": "-"})
def to_dos(s): return s.translate(MAP).encode("cp437", "replace")
def from_dos(b):
    s = b.decode("cp437").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c if c in "\n\t" or ord(c) >= 32 else "." for c in s)

class Models:
    """The one model server. A shared lock is held while a workspace uses it, an exclusive one while it is switched."""
    def __init__(self, cfg): self.cfg = cfg; vmctl.WORK.mkdir(parents=True, exist_ok=True); self.lock = open(vmctl.WORK / ".model.lock", "a+")
    def names(self): return list(self.cfg["profiles"])
    def get(self, path, timeout=3):
        with urllib.request.urlopen(self.cfg["url"] + path, timeout=timeout) as r: return json.load(r)
    def running(self):
        """(profile or None, name the server reports or None)"""
        try: h = self.get("/health")
        except (OSError, ValueError): return None, None
        name, ctx = str(h.get("model", "?")), h.get("max_context")
        for k, p in self.cfg["profiles"].items():
            if p["model"].lower() in name.lower() and ctx == p["context"]: return k, name
        return None, f"{name} ({ctx} tokens)"
    def blocker(self):
        for want in self.cfg.get("refuse_while", []):
            for p in Path("/proc").glob("[0-9]*/cmdline"):
                try: line = p.read_bytes().replace(b"\0", b" ").decode("utf8", "replace")
                except OSError: continue
                if "python" in line.split(" ")[0] and want.lower() in line.lower(): return want
        return None
    def share(self): fcntl.flock(self.lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    def free(self): fcntl.flock(self.lock, fcntl.LOCK_UN)
    def switch(self, name, say):
        """Start a profile, replacing whatever runs. Returns None or the reason why not."""
        try: fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: return "another workspace is using the model right now"
        try:
            if self.running()[0] == name: return None
            if (b := self.blocker()): return f"{b} is running and needs the graphics card; close it first"
            p = self.cfg["profiles"][name]; tail = []
            r = subprocess.Popen([a.format(**{k: str(v) for k, v in p.items()}) for a in self.cfg["start"]] + p.get("args", []), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                 env={**os.environ, "STRATA_NO_AUTO_UPDATE": "1"})      # starting a model must not update its engine
            for l in r.stdout:
                l = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", l).strip()
                if l: tail = (tail + [l])[-6:]; say(l)
            if r.wait(): return "it did not start: " + " / ".join(tail)
            end = time.time() + 600
            while time.time() < end:
                now = self.running()
                if now[0] == name: return None
                if now[1]: return f"the server reports {now[1]}, not what config/models.toml says about '{name}'"
                time.sleep(0.5)
            return "it started but never answered"
        except OSError as e: return f"cannot start it: {e}"
        finally: self.free()

class Relay:
    skipped = []; problem = ""
    patience = 40       # seconds a machine gets to start
    def __init__(self, d, cfg, profile=None, task=None, load=False, headless=False):
        self.d = d; self.cfg = cfg; self.m = Models(cfg); self.load = load; self.headless = headless; self.task = bool(task)
        self.state = {"messages": [], "profile": cfg["default"], "turn": 0, "steps": 0, "used": 0}
        if (d / "ai.json").exists(): self.state.update(json.loads((d / "ai.json").read_text()))
        if self.state["profile"] not in cfg["profiles"]: self.state["profile"] = cfg["default"]
        if profile: self.state["profile"] = profile
        self.ev = queue.Queue(); self.gen = None; self.cancel = None; self.busy = None; self.why = ""; self.last = {}; self.first = task; self.done = None
        self.waiting = time.time() + self.patience; self.resets = 0; self.seen = time.time()
        self.connect()
    def connect(self): self.v = vmctl.Running(self.d); self.l = Link(self.d / "com2")

    # ---- conversation ----
    @property
    def msgs(self): return self.state["messages"]
    def save(self):
        t = self.d / "ai.tmp"; t.write_text(json.dumps(self.state)); t.replace(self.d / "ai.json")
    def log(self, who, text):
        with open(self.d / "ai.log", "a") as f: f.write(f"\n[{time.strftime('%H:%M:%S')}] {who}\n{text.rstrip()}\n")
    def open_calls(self):
        """Tool calls of the last answer that have no result yet, as (index, call)."""
        i = len(self.msgs) - 1; have = set()
        while i >= 0 and self.msgs[i]["role"] == "tool": have.add(self.msgs[i]["tool_call_id"]); i -= 1
        return [(n, c) for n, c in enumerate(self.msgs[i].get("tool_calls") or []) if c["id"] not in have] if i >= 0 else []
    def call(self, n):
        i = len(self.msgs) - 1
        while self.msgs[i]["role"] == "tool": i -= 1
        return self.msgs[i]["tool_calls"][n]
    def args(self, n):
        try: a = json.loads(self.call(n)["function"]["arguments"] or "{}")
        except ValueError: return None
        return a if isinstance(a, dict) else None
    def answer(self, n, text):
        c = self.call(n); a = c["function"]
        same = 0
        for m in reversed(self.msgs):
            if m["role"] == "user": break
            same += sum(x["function"] == a for x in m.get("tool_calls") or [])
        if same >= 3: text += f"\n[This exact call has now been made {same} times. Repeating it will not change the result; try something else.]"
        lost = sum(ch not in "\r" and not ch.isascii() and to_dos(ch) == b"?" for v in (self.args(n) or {}).values() if isinstance(v, str) for ch in v)
        if lost: text += f"\n[{lost} characters do not exist in CP437 and became question marks.]"
        self.msgs.append({"role": "tool", "tool_call_id": c["id"], "content": text}); self.save(); self.log("result", text)
    def say(self, text):
        """A request from the user: checkpoint first, so that it can be undone."""
        for n, _ in self.open_calls(): self.answer(n, "Not run: the user went on with something else.")
        self.state["rest"] = False; self.checkpoint(); self.msgs.append({"role": "user", "content": text}); self.state["steps"] = 0; self.save(); self.log("user", text)
    def checkpoint(self):
        t = self.state["turn"] = self.state["turn"] + 1; s = self.d / "turns"; s.mkdir(exist_ok=True)
        self.v.hmp(f"savevm turn-{t}"); (s / f"{t}.json").write_text(json.dumps({**self.state, "turn": t - 1}))
        if (s / f"{t-10}.json").exists(): self.v.hmp(f"delvm turn-{t-10}"); (s / f"{t-10}.json").unlink()
    def undo(self):
        t = self.state["turn"]; f = self.d / f"turns/{t}.json"
        if not f.exists(): return False
        self.halt(); self.rollback(t); p = self.state["profile"]; self.state = json.loads(f.read_text()); self.state["profile"] = p; self.save(); self.log("relay", "undone")
        self.v.hmp(f"delvm turn-{t}"); f.unlink(); return True
    def rollback(self, t):
        """The disk as it was, freshly started: programs that were running then belong to a conversation that has moved on."""
        self.v.hmp(f"loadvm turn-{t}"); self.v.qmp("system_reset")

    # ---- the model ----
    def halt(self):
        if self.cancel: self.cancel.set()
        if self.gen: self.gen.join(5)
        self.gen = self.cancel = None; self.ev = queue.Queue()
    def begin(self, f, *a):
        self.halt(); self.cancel = threading.Event(); self.gen = threading.Thread(target=f, args=(*a, self.ev, self.cancel), daemon=True); self.gen.start()
    def switching(self, name, ev, stop):
        ctx = self.cfg["profiles"][name]["context"]
        if self.state["used"] > ctx * 0.75: ev.put(("X", f"This conversation is too long for {name}. Use /compact or /new first.")); return
        ev.put(("W", f"starting {self.cfg['profiles'][name]['title']}")); e = self.m.switch(name, lambda l: ev.put(("W", l[:70])))
        if e: ev.put(("X", f"Model not started: {e}")); return
        self.state["profile"] = name; self.save(); ev.put(("D", self.percent(), self.title()))
    def title(self): return self.cfg["profiles"][self.state["profile"]]["title"]
    def percent(self): return min(100, round(100 * self.state["used"] / self.cfg["profiles"][self.state["profile"]]["context"]))
    def generate(self, compact, ev, stop):
        try: self.m.share()
        except BlockingIOError: ev.put(("X", "The model is being switched by another workspace. Try again when it is done.")); return
        try: self._generate(compact, ev, stop)
        except urllib.error.HTTPError as e: ev.put(("X", f"The model server refused: {e.code} {e.read(400).decode('utf8', 'replace')}"))
        except (OSError, ValueError, KeyError) as e: ev.put(("X", f"The model server failed: {type(e).__name__}: {e}"))
        finally: self.m.free()
    def _generate(self, compact, ev, stop):
        p = self.cfg["profiles"][self.state["profile"]]; now, name = self.m.running()
        if now != self.state["profile"]: ev.put(("X", f"{p['title']} is not running any more (now: {name or 'nothing'}). Use /model.")); return
        models = "; ".join(f"{k}: {v['use']}" for k, v in self.cfg["profiles"].items())
        prompt = (ROOT / "config/ai-prompt.md").read_text() + f"\nYou are now running as '{self.state['profile']}'.\n"
        msgs = [{"role": "system", "content": prompt}, *self.msgs]
        if compact: msgs.append({"role": "user", "content": "The conversation is getting too long and will be replaced by your next answer. Do not call tools. Write everything needed to go on: "
                                 "the user's request in their words, decisions, files changed and how, what was tested with which result, what is still open and the next step."})
        tools = json.loads(json.dumps(TOOLS).replace("{models}", json.dumps(models)[1:-1]))
        body = {"model": name, "messages": msgs, "stream": True, "stream_options": {"include_usage": True}, "tools": tools, **p.get("request", {})}
        if self.cfg["switch"] == "never": tools.pop()
        rq = urllib.request.Request(self.cfg["url"] + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
        text = think = ""; calls = {}; end = None; usage = None; shown = 0
        with urllib.request.urlopen(rq, timeout=1800) as r:
            for line in r:
                if stop.is_set(): break
                if not line.startswith(b"data:"): continue
                line = line[5:].strip()
                if line == b"[DONE]": break
                j = json.loads(line)
                if j.get("error"): raise ValueError(j["error"].get("message", j["error"]) if isinstance(j["error"], dict) else j["error"])
                usage = j.get("usage") or usage
                for c in j.get("choices") or []:
                    d = c.get("delta") or {}; end = c.get("finish_reason") or end
                    if (t := d.get("reasoning_content")): think += t; ev.put(("R", t))
                    if (t := d.get("content")): text += t; ev.put(("T", t))
                    for x in d.get("tool_calls") or []:
                        k = calls.setdefault(x.get("index", 0), {"id": "", "name": "", "arguments": ""}); f = x.get("function") or {}
                        k["id"] = x.get("id") or k["id"]; k["name"] += f.get("name") or ""; k["arguments"] += f.get("arguments") or ""
                        n = sum(len(z["arguments"]) for z in calls.values())
                        if n - shown > 300: shown = n; ev.put(("W", f"preparing {k['name']}, {n} characters"))
        if usage: self.state["used"] = usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)
        if compact:
            if stop.is_set() or not text.strip(): ev.put(("X", "The conversation was not summarised and is unchanged.")); return
            keep = self.state["messages"]; (self.d / f"ai-before-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(json.dumps(keep))
            last = next((m["content"] for m in reversed(keep) if m["role"] == "user"), "")
            self.state["messages"] = [{"role": "user", "content": f"{last}\n\n[Your own summary of the work so far, which replaces the earlier conversation]\n{text.strip()}"}]
            self.state["used"] = len(text) // 3 + 3000; self.save(); self.log("summary", text); ev.put(("D", self.percent(), self.title())); return
        if stop.is_set(): calls = {}
        if end == "length" and calls: calls = {}; text += "\n[The answer was cut off at the length limit.]"
        m = {"role": "assistant", "content": text}
        if think: m["reasoning_content"] = think
        if calls: m["tool_calls"] = [{"id": c["id"] or f"call_{int(time.time()*1000)}_{i}", "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for i, c in sorted(calls.items())]
        if stop.is_set(): m["content"] += "\n[stopped by the user]"
        self.msgs.append(m); self.state["steps"] += 1; self.save()
        if think: self.log("thinking", think)
        self.log(self.title(), text + "".join(f"\n-> {c['name']} {c['arguments']}" for c in calls.values()))
        for i, c in enumerate(m.get("tool_calls") or []): ev.put(("C", i, *self.describe(i)))
        ev.put(("D", self.percent(), self.title()))
    def describe(self, i):
        """(tool, one line for the screen); tool 'error' when the call makes no sense."""
        f = self.call(i)["function"]; a = self.args(i); t = next((t["function"] for t in TOOLS if t["function"]["name"] == f["name"]), None)
        if not t: return "error", f"There is no tool called {f['name']}."
        if a is None: return "error", f"The arguments of {f['name']} are not valid JSON."
        for k in t["parameters"]["required"]:
            if k not in a: return "error", f"{f['name']} needs the argument {k}."
        if f["name"] == "use_model" and a["name"] not in self.cfg["profiles"]: return "error", f"There is no model called {a['name']}. Models: {', '.join(self.m.names())}."
        return f["name"], " ".join(str(a.get({"use_model": "reason"}.get(f["name"], t["parameters"]["required"][0]))).split())[:200]

    # ---- requests from the guest ----
    def event(self):
        """The next thing to show, waiting a moment for it. Text pieces are joined."""
        try: e = self.ev.get(timeout=0.15)
        except queue.Empty: return b"-"
        if e[0] in "TR":
            s = e[1]
            while len(s) < 900:
                with self.ev.mutex: nxt = self.ev.queue[0] if self.ev.queue else None
                if not nxt or nxt[0] != e[0]: break
                s += self.ev.get()[1]
            return e[0].encode() + to_dos(s)[:4000]
        if e[0] == "C": return b"C" + bytes([e[1]]) + to_dos(e[2]) + b"\0" + to_dos(e[3])[:300] + b"\0"
        if e[0] == "X": self.problem = e[1]; self.log("problem", e[1])
        if e[0] == "D": return b"D" + bytes([e[1]]) + to_dos(e[2]) + b"\0"
        return e[0].encode() + to_dos(e[1])[:1500] + b"\0"
    def need(self):
        """None when the wanted model is ready, else the question to put to the user."""
        want = self.state["profile"]; now, name = self.m.running()
        if now == want: return None
        t = self.title(); return f"Stop {name} and start {t} ({want})?" if name else f"No model is running. Start {t} ({want})?"
    def serve(self, op, p):
        """Returns (status, payload)."""
        if op == "H":
            self.halt(); self.busy = None; self.waiting = None; self.resets = 0; flags = (1 if self.load else 2) if self.headless else (1 if self.load else 0)
            if self.first: self.say(self.first); self.first = None
            calls = self.open_calls(); why = self.why
            if not calls: self.why = ""           # else it goes into the result of the interrupted call
            self.skipped = [n for n, _ in calls[1:]]       # answered after the first, so that results keep the order of the calls
            if calls:
                n = calls[0][0]; name = self.call(n)["function"]["name"]
                return 0, bytes([1, flags, n, self.percent()]) + to_dos(self.title()) + b"\0" + name.encode()[:30] + b"\0" + to_dos(why) + b"\0"
            go = bool(self.msgs) and not self.state.get("rest") and self.msgs[-1]["role"] in ("user", "tool")
            text = why or (self.msgs[-1]["content"] if go and self.msgs[-1]["role"] == "user" else "The conversation goes on where it was." if self.msgs else "")
            return 0, bytes([2 if go else 0, flags, 0, self.percent()]) + to_dos(self.title()) + b"\0\0" + to_dos(text)[:3000] + b"\0"
        if op == "U":
            self.part = (b"" if p[0] & 1 else self.part) + p[1:]
            if p[0] & 2: self.say(from_dos(self.part))
            return 0, b""
        if op == "G":
            if self.state["steps"] >= self.cfg["max_steps"]: self.state["steps"] = 0; self.save(); return 12, to_dos(f"Paused after {self.cfg['max_steps']} steps. Say \"go on\" to continue.") + b"\0"
            q = self.need()
            if q and self.headless and not self.load: self.problem = q + " Not without --load."
            if q: return 10, self.state["profile"].encode() + b"\0" + to_dos(q) + b"\0"
            if self.percent() >= self.cfg["compact_at"]: return 11, b""
            self.begin(self.generate, False); return 0, b""
        if op == "K":
            if not self.msgs or self.open_calls(): return 1, b"There is nothing to summarise.\0"
            if (q := self.need()): return 10, self.state["profile"].encode() + b"\0" + to_dos(q) + b"\0"
            self.begin(self.generate, True); return 0, b""
        if op == "E": return 0, self.event()
        if op == "S":
            if self.cancel: self.cancel.set()
            return 0, b""
        if op == "A":
            n, fl, off = struct.unpack_from("<BBi", p); a = self.args(n) or {}; k = p[6:].split(b"\0")[0].decode()
            if k not in a or a[k] is None: return 2, b""
            v = a[k] if isinstance(a[k], str) else json.dumps(a[k]); v = v.replace("\r\n", "\n")
            return 0, to_dos(v.replace("\n", "\r\n") if fl & 1 else v)[off:off + 4096]
        if op == "B": n, s = struct.unpack_from("<BH", p); s = min(s, self.patience) if self.call(n)["function"]["name"] == "try_system" else s; self.busy = (time.time() + max(1, min(s, 3600)), n, s); return 0, b""
        if op == "O":
            if self.busy and self.busy[1] == p[0] and p[1] & 1: self.busy = None
            self.part = (b"" if p[1] & 1 else self.part) + p[2:]
            if p[1] & 2:
                w, self.why = self.why, ""; self.answer(p[0], (w + "\n" if w else "") + from_dos(self.part))
                for n in self.skipped: self.answer(n, "Not run: the machine restarted before this call.")
                self.skipped = []
            return 0, b""
        if op == "M":
            k = p.split(b"\0")[0].decode("cp437").strip()
            if not k:
                now = self.m.running(); return 0, to_dos("\n".join(f"{'>' if n == self.state['profile'] else ' '} {n:9}{v['title']}{' (running)' if n == now[0] else ''}: {v['use']}" for n, v in self.cfg["profiles"].items())) + b"\0"
            if k == "off":
                try: self.m.share(); self.m.free(); r = subprocess.run(self.cfg["stop"], capture_output=True, text=True, timeout=400); return 0, to_dos((r.stdout + r.stderr).strip()[-600:] or "stopped") + b"\0"
                except (BlockingIOError, OSError, subprocess.TimeoutExpired) as e: return 1, to_dos(str(e)) + b"\0"
            if k not in self.cfg["profiles"]: return 1, to_dos(f"No model '{k}'. There are: {', '.join(self.m.names())}, off") + b"\0"
            self.begin(self.switching, k); return 0, b"\1"
        if op == "N": self.halt(); self.save(); (self.d / "ai.json").rename(self.d / f"ai-{time.strftime('%Y%m%d-%H%M%S')}.json"); self.state.update(messages=[], steps=0, used=0); self.save(); return 0, b""
        if op == "Z": return (0, b"") if self.state["turn"] and (self.d / f"turns/{self.state['turn']}.json").exists() else (1, b"Nothing to undo.\0")
        if op == "F":        # the guest has shown the end of a turn
            self.state["rest"] = True; self.save()
            if self.task: self.done = from_dos(p) or "finished"
            return 0, b""
        return 255, b""

    # ---- keeping the machine alive ----
    def reset(self, why):
        self.log("relay", why); self.why = why; self.busy = None; self.halt(); self.v.qmp("system_reset"); self.waiting = time.time() + self.patience; self.resets += 1
    def pump(self, wait):
        """Handle one request if one comes. True if so."""
        b = self.request(wait)
        if not b: return False
        self.seen = time.time(); seq, op, p = b
        if op != "H" and self.last.get("seq") == (seq, op, p): self.l.s.sendall(self.last["reply"]); return True
        try: st, out = self.serve(op, p)
        except (struct.error, IndexError, KeyError) as e: st, out = 254, to_dos(f"{type(e).__name__}: {e}") + b"\0"
        f = b"R" + bytes([seq, st]) + struct.pack("<H", len(out)) + out; r = b"\x01" + f + struct.pack("<H", crc(f))
        self.last = {"seq": (seq, op, p), "reply": r}; self.l.s.settimeout(20); self.l.s.sendall(r)
        if op == "Z" and st == 0: self.undo(); self.waiting = time.time() + self.patience
        return True
    def request(self, wait):
        l = self.l; end = time.time() + wait
        while True:
            while (i := l.buf.find(b"\x01")) >= 0:
                l.buf = l.buf[i:]
                if len(l.buf) < 6: break
                n = l.buf[4] | l.buf[5] << 8
                if l.buf[1:2] != b"Q" or n > 4096: l.buf = l.buf[1:]; continue
                if len(l.buf) < n + 8: break
                if crc(l.buf[1:n + 6]) != struct.unpack_from("<H", l.buf, n + 6)[0]: l.buf = l.buf[1:]; continue
                f = l.buf[:n + 6]; l.buf = l.buf[n + 8:]; return f[2], chr(f[3]), f[6:]
            left = end - time.time()
            if left <= 0: return None
            l.s.settimeout(left)
            try: b = l.s.recv(65536)
            except TimeoutError: return None
            except OSError as e: raise LinkDown(str(e))
            if not b: raise LinkDown("the machine was switched off")
            l.buf += b
    def unstick(self):
        """The running program used up its time: Ctrl-C, then NMI, then the reset button."""
        _, n, s = self.busy
        if self.call(n)["function"]["name"] == "try_system": self.reset(f"The new system did not start within {s} seconds, so the machine was reset."); return
        self.busy = None; self.why = f"Stopped: it was still running after {s} seconds."
        for _ in range(3):
            self.v.qmp("send-key", keys=[{"type": "qcode", "data": "ctrl"}, {"type": "qcode", "data": "c"}])
            if self.pump(0.4): return
        for _ in range(60):
            self.v.qmp("inject-nmi")
            if self.pump(0.05): return
        self.reset(f"The machine hung: after {s} seconds the program could not be stopped, so the machine was restarted.")
    def loop(self):
        while self.done is None:
            self.pump(0.2); now = time.time()
            if self.busy and now > self.busy[0]: self.unstick()
            elif self.gen and self.gen.is_alive() and now - self.seen > 30: self.reset("The machine stopped answering while the model was writing, so it was restarted.")
            elif self.waiting and now > self.waiting:
                t = self.state["turn"]
                if self.resets < 2: self.reset(self.why or "The machine did not start, so it was restarted again.")
                elif self.resets == 2 and (self.d / f"turns/{t}.json").exists():
                    self.resets += 1; self.why = "The machine no longer started. Its disk was put back to the checkpoint taken before this request: every change made since is gone."
                    self.log("relay", self.why); self.rollback(t); self.waiting = now + self.patience
                else: raise LinkDown(f"the machine does not start any more; its screen:\n{self.v.screen()}")
        return self.done

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-w", default="main", metavar="NAME", help="workspace"); ap.add_argument("--model", help="profile from config/models.toml"); ap.add_argument("--task", help="first request, or @FILE")
    ap.add_argument("--headless", action="store_true", help="no window"); ap.add_argument("--load", action="store_true", help="start or switch models without asking"); ap.add_argument("--image", help=argparse.SUPPRESS)
    o = ap.parse_args(); cfg = tomllib.loads(CONFIG.read_text()); d = vmctl.WORK / o.w
    if not o.w.replace("-", "").replace("_", "").isalnum(): sys.exit("workspace names use letters, digits, - and _")
    if o.model and o.model not in cfg["profiles"]: sys.exit(f"no model '{o.model}' in {CONFIG}; there are: {', '.join(cfg['profiles'])}")
    if o.headless and not o.task: sys.exit("--headless needs --task")
    if vmctl.alive(d): sys.exit(f"workspace '{o.w}' is already running; stop it first (./anachron vm -w {o.w} stop) or use another with -w")
    task = Path(o.task[1:]).read_text() if o.task and o.task[0] == "@" else o.task
    vmctl.start(d, o.image, mode="ai", window=not o.headless); r = None
    try:
        r = Relay(d, cfg, o.model, task, o.load, o.headless)
        print(f"workspace '{o.w}' is open; transcript: {d}/ai.log", flush=True); end = r.loop()
        if o.headless:
            print(r.msgs[-1]["content"].strip() if end == "finished" else f"Not finished: {r.problem or end}"); return end != "finished"
        r.task = False; r.done = None; r.loop()
        return 0
    except LinkDown as e: print(e); return 0 if "switched off" in str(e) else 1
    except KeyboardInterrupt: return 0
    finally: vmctl.quit(d, r and r.v)

if __name__ == "__main__": sys.exit(main())
