#!/usr/bin/env python3
"""The agent inside the machine, driven by a stand-in model: the real program, the real relay, a real disk."""
import contextlib, json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import ai, vmctl
from kit import IMG, eq, has, main, test

@contextlib.contextmanager
def session(task=None, load=True, headless=True, profile=None, model="helper", **over):
    """A running machine with its relay in a thread. s.wait_done() gives the final state."""
    with tempfile.TemporaryDirectory(prefix="anachron-ai-") as t:
        t = Path(t); vm = t / "vm"; k = socket.socket(); k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]; k.close()
        cfg = tomllib.loads((ROOT / "config/models.toml").read_text()); cfg.update(url=f"http://127.0.0.1:{port}", refuse_while=[], **over)
        cfg["start"] = [sys.executable, str(ROOT / "tests/fake_model.py"), "launch", str(t), str(port), "{model}", "{context}"]
        if model: p = cfg["profiles"][model]; subprocess.run([a.format(**p) for a in cfg["start"]], stdout=subprocess.DEVNULL, check=True); wait(lambda: up(port))
        vmctl.WORK = t; vmctl.start(vm, IMG, mode="ai")
        r = ai.Relay(vm, cfg, profile, "PLAN " + json.dumps(task) if isinstance(task, list) else task, load, headless); r.dirt = t; r.err = None
        r.m.lock = open(t / ".model.lock", "a+")
        def go():
            try: r.loop()
            except BaseException as e: r.err = e
        th = threading.Thread(target=go, daemon=True); th.start(); r.thread = th
        try: yield r
        finally:
            r.done = r.done or "test over"; th.join(8); vmctl.quit(vm, r.v)
            with contextlib.suppress(OSError, ValueError): os.kill(int((t / "pid").read_text()), signal.SIGTERM)
def up(port):
    with contextlib.suppress(OSError):
        socket.create_connection(("127.0.0.1", port), 0.2).close(); return True
def wait(f, timeout=20, what=""):
    end = time.time() + timeout
    while time.time() < end:
        if (x := f()): return x
        time.sleep(0.05)
    raise AssertionError(f"waited {timeout}s for {what or f}")
def finish(r, timeout=60):
    try: wait(lambda: r.done or r.err, timeout, "the end of the work")
    except AssertionError as e: raise AssertionError(f"{e}; screen:\n{r.v.screen()}\nlog: {(r.d/'ai.log').read_text()[-1500:]}")
    if r.err: raise AssertionError(f"{type(r.err).__name__}: {r.err}")
    return [m["content"] for m in r.msgs if m["role"] == "tool"]
def screen(r, text, timeout=15): return wait(lambda: text in (s := r.v.screen()) and s, timeout, f"{text!r} on the screen")
class Eyes:
    """Look at the screen and type, through the relay's own connection."""
    def __init__(self, r): self.screen = r.v.screen; self.type = r.v.type
call = lambda *c, **k: {"calls": list(c), **k}

@test
def file_tools():
    big = "".join(f"line {i} with some padding text\n" for i in range(600))
    with session([call(["write_file", {"path": "D:\\TEMP\\A.TXT", "content": "one\ntwo\n\tthree\n"}], ["read_file", {"path": "D:\\TEMP\\A.TXT"}]),
                  call(["edit_file", {"path": "D:\\TEMP\\A.TXT", "old_text": "two\n\tthree", "new_text": "2\n3\n4"}], ["read_file", {"path": "D:\\TEMP\\A.TXT", "line": 2, "lines": 2}]),
                  call(["edit_file", {"path": "D:\\TEMP\\A.TXT", "old_text": "nowhere", "new_text": "x"}], ["read_file", {"path": "D:\\NOFILE"}]),
                  call(["write_file", {"path": "D:\\TEMP\\BIG.TXT", "content": big}], ["edit_file", {"path": "D:\\TEMP\\BIG.TXT", "old_text": "line 599 with", "new_text": "LAST with"}],
                       ["edit_file", {"path": "D:\\TEMP\\BIG.TXT", "old_text": "padding", "new_text": "x"}]),
                  call(["search", {"text": "last WITH", "path": "D:\\TEMP\\*.TXT"}], ["search", {"text": "command.com", "path": "D:\\SRC\\ANACHRON"}], ["list_files", {"path": "D:\\SRC\\ANACHRON"}]),
                  call(["read_file", {"path": "D:\\TEMP\\BIG.TXT", "line": 599}], ["read_file", {"path": "C:\\COMMAND.COM"}])]) as r:
        o = finish(r)
        has(o[0], "Written", "18 bytes"); has(o[1], "one\ntwo\n\tthree\n"); has(o[2], "Changed"); has(o[3], "from line 2:\n2\n3\n", "from line 4"); has(o[4], "not found", "Nothing was changed")
        has(o[5], "file not found"); has(o[6], "Written"); has(o[7], "Changed"); has(o[8], "occurs 600 times"); has(o[9], "D:\\TEMP\\BIG.TXT:600: LAST with", "1 matches"); has(o[10], "AGENT.C"); has(o[11], "ASH", "<DIR>")
        has(o[12], "line 598 with some padding text\nLAST with some padding text\n"); has(o[13], "binary"); eq(r.done, "finished")
@test
def commands_and_exit_codes():
    with session([call(["run", {"command": "crashme exit 77"}], ["run", {"command": "cd /d d:\\src\nif exist setenv.ash\necho it is \"here\"\nend"}], ["run", {"command": "echo %?%"}]),
                  call(["run", {"command": "divzero"}], ["run", {"command": "crashme hang", "timeout": 2}], ["run", {"command": "ver"}]),
                  call(["run", {"command": "let n = 0\nwhile %n% lss 900\necho number %n% ..............................\nlet n = n + 1\nend"}])]) as r:
        o = finish(r)
        has(o[0], "exit code 77"); has(o[1], "exit code 0", "directory now D:\\SRC", 'it is "here"'); has(o[2], "directory now D:\\SRC"); has(o[3], "exit code 254", "Divide error")
        has(o[4], "still running after 2 seconds", "exit code 253"); has(o[5], "Version 4.00"); has(o[6], "number 0 ", "bytes left out", "number 899 "); assert len(o[6]) < 14000
@test
def bad_calls_are_explained():
    same = ["run", {"command": "ver"}]
    with session([call(["fly", {}], ["run", "{broken"], ["run", {}]), call(same), call(same), call(same), call(["write_file", {"path": "D:\\TEMP\\U.TXT", "content": "\u4e16 \u2014 \u201cok\u201d"}])]) as r:
        o = finish(r); has(o[0], "could not be understood"); has(o[1], "could not be understood"); has(o[2], "could not be understood"); assert "exact call" not in o[4]; has(o[5], "exact call has now been made 3"); has(o[6], "1 characters do not exist")
@test
def stuck_machine_is_restarted_and_work_goes_on():
    with session([call(["run", {"command": "debug nofile.x", "timeout": 2}], ["run", {"command": "echo second"}]), call(["run", {"command": "ver"}])]) as r:
        o = finish(r, 90); has(o[0], "hung", "restarted"); has(o[1], "Not run"); has(o[2], "Version 4.00")
@test
def builds_with_the_original_tools():
    with session([call(["run", {"command": "call d:\\src\\setenv.ash\ncd /d d:\\src\\anachron\\util\ndel *.obj\ndel *.exe\ndel *.com\nnmake", "timeout": 100}]),
                  call(["run", {"command": "call d:\\src\\setenv.ash\ncd /d d:\\src\nfor d in messages mapper boot\ncd /d d:\\src\\%d%\nnmake >nul\nend\ncd /d d:\\src\\inc\nnmake -i >nul\ncd /d d:\\src\\bios\nnmake >nul\ncd /d d:\\src\\dos\nnmake", "timeout": 110}]),
                  call(["list_files", {"path": "D:\\SRC\\DOS\\MSDOS.SYS"}], ["list_files", {"path": "D:\\SRC\\BIOS\\IO.SYS"}], ["list_files", {"path": "D:\\SRC\\ANACHRON\\UTIL\\EPOCH.EXE"}])]) as r:
        o = finish(r, 100); has(o[0], "exit code 0"); assert "exit code 0" in o[1], o[1][-1500:]
        for x in o[2:]: has(x, "1 entries")
@test
def tries_a_new_system_and_keeps_it():
    with session([call(["try_system", {"directory": "C:\\"}]), call(["run", {"command": "epoch ok"}]), call(["run", {"command": "epoch status"}])]) as r:
        o = finish(r, 60); has(o[0], "has restarted", "running B"); has(o[1], "exit code 0"); has(o[2], "running B, good B")
@test
def broken_system_is_undone_and_the_agent_is_told():
    with session([call(["run", {"command": "md d:\\new"}], *[["write_file", {"path": "D:\\NEW\\" + f, "content": "this is no system " * 300}] for f in ("IO.SYS", "MSDOS.SYS", "COMMAND.COM")], ["try_system", {"directory": "D:\\NEW"}]),
                  call(["run", {"command": "epoch status"}])]) as r:
        r.patience = 6; o = finish(r, 90); has(o[4], "restarted", "running A"); has(o[5], "running A, good A", "reverted")
@test
def model_is_switched_on_request():
    with session([{"text": "x", "calls": [["use_model", {"name": "expert", "reason": "many files to read"}], ["run", {"command": "ver"}]]}, call(["use_model", {"name": "nobody", "reason": "?"}])]) as r:
        o = finish(r); has(o[0], "You are now expert"); has(o[1], "Version 4.00"); has(o[2], "could not be understood"); eq(r.state["profile"], "expert"); eq(r.m.running()[0], "expert")
@test
def model_is_not_started_without_consent():
    with session("hello", load=False, model=None) as r: finish(r); eq(r.m.running(), (None, None)); eq(len(r.msgs), 1); eq(r.done, "stopped"); has(r.problem, "No model is running", "--load")
@test
def model_in_use_is_not_taken_away():
    with session("hello") as r:
        finish(r); other = ai.Models({**r.cfg}); other.lock = open(r.dirt / ".model.lock", "a+"); other.share()
        has(r.m.switch("expert", print), "another workspace"); eq(r.m.running()[0], "helper"); other.free(); eq(r.m.switch("expert", lambda l: None), None); eq(r.m.running()[0], "expert")
@test
def long_conversation_is_summarised():
    with session([call(["run", {"command": "ver"}], used=240000), call(["run", {"command": "echo after"}])]) as r:
        finish(r); has(r.msgs[0]["content"], "PLAN", "SUMMARY: all well"); has(json.dumps(r.msgs), "echo after", "All steps done"); assert list(r.d.glob("ai-before-*.json"))
@test
def person_at_the_keyboard():
    with session(headless=False, load=False) as r:
        e = Eyes(r); screen(r, "I live in this machine"); e.type("hello there\n"); screen(r, "You said: hello there")
        e.type('/new\n'); screen(r, "New conversation"); eq(r.msgs, [])
        e.type('PLAN [{"text":"' + "word " * 8 + '","slow":0.5}]\n'); screen(r, "word word"); time.sleep(0.3); e.type("\x1b"); wait(lambda: r.msgs and "stopped by the user" in r.msgs[-1]["content"], 8, "the stop")
        e.type("/model expert\n"); screen(r, "Ready."); eq(r.m.running()[0], "expert"); e.type("/model\n"); screen(r, "(running)")
        e.type("/shell\n"); screen(r, "EXIT returns"); e.type("echo in the shell\nexit\n"); screen(r, "(running)"); e.type("/ask on\n"); screen(r, "Every step")
        e.type('PLAN [{"calls":[["run",{"command":"echo no >d:\\\\no.txt"}]]}]\n'); screen(r, "Do this?"); e.type("n"); wait(lambda: any("user stopped" in str(m["content"]) for m in r.msgs), 8, "the refusal")
@test
def typing_ahead_loses_nothing():
    with session(headless=False, load=False) as r:
        e = Eyes(r); screen(r, "DOS runs inside the 32-bit kernel"); e.type('PLAN [{"text":"' + "word " * 6 + '","slow":0.4}]\n'); screen(r, "word word"); e.type("typed too early\n"); screen(r, "You said: typed too early")
@test
def undo_puts_machine_and_conversation_back():
    with session(headless=False, load=False) as r:
        e = Eyes(r); screen(r, "I live in this machine"); e.type("first\n"); screen(r, "You said: first"); wait(lambda: r.state.get("rest"), 5)
        e.type('PLAN [{"calls":[["run",{"command":"del c:\\\\config.sys"}],["run",{"command":"echo x >d:\\\\made.txt"}]]}]\n'); screen(r, "All steps done"); wait(lambda: r.state.get("rest"), 5)
        e.type("/undo\n"); screen(r, "(y/n)"); e.type("y"); screen(r, "goes on where", 25); eq(len(r.msgs), 2)
        e.type('PLAN [{"calls":[["list_files",{"path":"C:\\\\CONFIG.SYS"}],["list_files",{"path":"D:\\\\MADE.TXT"}]]}]\n'); wait(lambda: sum(m["role"] == "tool" for m in r.msgs) == 2, 15, "results")
        o = [m["content"] for m in r.msgs if m["role"] == "tool"]; has(o[0], "1 entries"); has(o[1], "no such file")

if __name__ == "__main__": sys.exit(main())
