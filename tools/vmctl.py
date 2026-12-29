#!/usr/bin/env python3
"""Workspaces: long-lived Anachron machines for a person or an agent to work in.

  start               start (or create) the workspace
  run COMMAND         run a command line; prints its output, ends with its exit code
  raw COMMAND         the same through the old COMMAND.COM, 112 characters at most
  script FILE         run an ASH script (- reads it from standard input): long lines, IF, WHILE, FOR
  get GUEST [HOST]    copy a file out          put HOST GUEST     copy a file in
  ls [PATTERN]        list files               screen             show the text screen
  shot FILE.png       picture of the screen    type TEXT          type on the keyboard (\\n = Enter)
  save NAME           checkpoint everything, running programs included (under a second)
  back NAME           return to a checkpoint   saves              list checkpoints
  trial DIR           try new system files from a guest directory; undone unless they work
  changes             source changes made in D:\\SRC, as a patch for the host
  reset               press the reset button   stop               switch off, keeping the disk
  list                all workspaces           destroy            delete this workspace

Option -w NAME chooses the workspace (default: main). Workspaces never touch the project's own files.
Exit codes 0-255 are the guest's own; 253 = stopped after a time-out, 254 = crashed. Trouble with the machine itself: message on stderr, code 99.
"""
import argparse, difflib, fcntl, os, shutil, socket, subprocess, sys, threading, time
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tools"))
import vm as vmmod; from agent import Agent, GuestError, LinkDown
WORK = Path(os.environ.get("ANACHRON_WORK", ROOT / "build/work"))

class Running(vmmod.VM):
    """A machine that outlives this process."""
    def __init__(self, d):
        self.dir = SimpleNamespace(name=str(d))
        self.s = socket.socket(socket.AF_UNIX); self.s.settimeout(30); self.s.connect(f"{d}/qmp")
        self.f = self.s.makefile("rw"); self.f.readline(); self.turn = threading.RLock(); self.qmp("qmp_capabilities")
        self.p = SimpleNamespace(poll=lambda: None if alive(d) else 0)
    def qmp(self, *a, **k):
        with self.turn: return super().qmp(*a, **k)
    def mem(self, *a):
        with self.turn: return super().mem(*a)
    def hmp(self, line):
        r = self.qmp("human-monitor-command", **{"command-line": line}).strip()
        if "rror" in r: raise LinkDown(r)
        return r
    def close(self): pass

def alive(d):
    try: pid = int((d / "pid").read_text()); return b"anachron-" + d.name.encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
    except (OSError, ValueError): return False

def start(d, image=None, mode="agent", window=False):
    """mode "agent": commands come from the host (this tool). Mode "ai": the agent runs inside (tools/ai.py)."""
    if alive(d): return
    d.mkdir(parents=True, exist_ok=True); disk = d / "disk.qcow2"
    if not disk.exists():       # a private copy of the image, so rebuilding the project cannot disturb it
        subprocess.run(["cp", "--sparse=always", image or ROOT / "build/anachron.img", d / "base.img"], check=True); (d / "base.img").chmod(0o444)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", "base.img", "-F", "raw", disk], check=True)
    for n in ("qmp", "com1", "com2", "pid"): (d / n).unlink(missing_ok=True)
    cmd = ["qemu-system-i386", "-name", f"anachron-{d.name}", "-M", vmmod.MACHINE, "-accel", "kvm", "-cpu", "pentium", "-m", "16",
        "-drive", f"file={disk},format=qcow2,if=ide,index=0", "-vga", "std", "-nic", "none", "-fw_cfg", f"name=opt/anachron/{mode},string=1", "-pidfile", d / "pid"]
    for n in ("com1", "com2"): cmd += ["-chardev", f"socket,id={n},path={d}/{n},server=on,wait=off", "-serial", f"chardev:{n}"]
    cmd += ["-qmp", f"unix:{d}/qmp,server=on,wait=off"]
    if not window: subprocess.run([*cmd, "-display", "none", "-daemonize"], check=True); return
    with open(d / "qemu.log", "w") as log: p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    for _ in range(100):
        if p.poll() is not None: raise LinkDown("QEMU did not start: " + (d / "qemu.log").read_text())
        if (d / "qmp").exists() and alive(d): return
        time.sleep(0.05)
    raise LinkDown("QEMU did not start in 5 seconds")

def quit(d, v=None):
    """Switch the machine off at once; everything DOS has written is on its disk."""
    if not alive(d): return
    try: (v or Running(d)).qmp("quit")      # QEMU listens to one connection only: use the one there is
    except (OSError, ValueError): pass
    for _ in range(100):
        if not alive(d): return
        time.sleep(0.05)

def changes(a):
    """Compare source files in D:\\SRC with what this workspace started from."""
    import mkimage
    tree = {k[4:]: v for k, v in mkimage.source_tree().items()}; src = {".ASM", ".C", ".H", ".INC", ".ASH", ".SKL", ".TXT", ".LNK", ".S", ".LD", ".MD", ""}
    def walk(g, rel):
        for e in a.list(f"{g}\\*.*"):
            if e.dir: yield from walk(f"{g}\\{e.name}", rel / e.name)
            elif e.mtime[0] != 0x1221 or str(rel / e.name) not in tree:      # 0x1221 = 1989-01-01, the date of untouched files
                if Path(e.name).suffix in src: yield f"{g}\\{e.name}", rel / e.name
    for g, rel in walk("D:\\SRC", Path(".")):
        old = tree.get(str(rel), b""); new = a.read(g)
        if new == old: continue
        host = f"src/anachron/{Path(*rel.parts[1:])}" if rel.parts[0] == "ANACHRON" else f"src/heart/{rel.name.lower()}" if rel.parts[0] == "HEART" else f"src/dos/{rel}"
        L = lambda b: b.decode("latin1").replace("\r\n", "\n").splitlines(True)
        print("".join(x if x.endswith("\n") else x + "\n" for x in difflib.unified_diff(L(old), L(new), f"a/{host}" if old else "/dev/null", f"b/{host}")), end="")

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-w", default="main", metavar="NAME"); ap.add_argument("-t", type=float, default=60, metavar="SECONDS", help="time limit for run and script")
    ap.add_argument("--image", help="disk image for a new workspace"); ap.add_argument("cmd"); ap.add_argument("args", nargs=argparse.REMAINDER)
    o = ap.parse_args(); d = WORK / o.w; c, x = o.cmd, o.args
    if not o.w.replace("-", "").replace("_", "").isalnum(): sys.exit("workspace names use letters, digits, - and _")
    if c == "list":
        for p in sorted(WORK.glob("*/disk.qcow2")): print(f"{p.parent.name:16} {'running' if alive(p.parent) else 'off':8} {p.stat().st_blocks*512/1e6:7.1f} MB")
        return 0
    if c == "destroy":
        if alive(d): sys.exit("stop it first")
        if not (d / "disk.qcow2").exists(): sys.exit("no such workspace")
        shutil.rmtree(d); print(f"deleted {d}"); return 0
    if c == "start": start(d, o.image)
    if not alive(d): print(f"workspace '{o.w}' is not running; use: ./anachron vm -w {o.w} start", file=sys.stderr); return 99
    lock = open(d / "lock", "w"); fcntl.flock(lock, fcntl.LOCK_EX)      # one request at a time
    v = None
    try:
        v = Running(d)
        if c == "screen": print(v.screen()); return 0
        if c == "shot": v.shot(x[0]); return 0
        if c == "type": v.type(" ".join(x).replace("\\n", "\n")); return 0
        if c == "saves": print(v.hmp("info snapshots")); return 0
        if c == "save": v.hmp(f"savevm {x[0]}"); print(f"saved {x[0]}"); return 0
        if c == "back": v.hmp(f"loadvm {x[0]}"); print(f"back at {x[0]}"); return 0
        if c == "reset": v.qmp("system_reset"); time.sleep(0.3); Agent(v); print("restarted"); return 0
        a = Agent(v, timeout=30 if c == "start" else 5)
        if c == "start": print(f"workspace '{o.w}' is ready: {a.run('EPOCH STATUS').output.strip()}")
        elif c in ("run", "script", "raw"):
            r = a.run(" ".join(x), o.t) if c == "raw" else a.script(" ".join(x), "", o.t) if c == "run" else a.script(sys.stdin.read() if x[0] == "-" else Path(x[0]).read_text(), " ".join(x[1:]), o.t)
            print(r.output, end="", flush=True)
            if r.how != "exit": print(f"[{r.how}, exit code {r.code}]\n{r.crash}" + (f"Screen when stopped:\n{r.screen}" if r.how == "timeout" else ""), file=sys.stderr)
            return r.code
        elif c == "get": Path(x[1] if len(x) > 1 else x[0].split("\\")[-1]).write_bytes(a.read(x[0]))
        elif c == "put": a.write(x[1], Path(x[0]).read_bytes())
        elif c == "ls":
            for e in a.list(x[0] if x else "*.*"): print(f"{e.name:13} {'<DIR>' if e.dir else e.size:>10}")
        elif c == "trial": ok, why = a.trial(x[0]); print(("kept: " if ok else "undone: ") + why); return 0 if ok else 1
        elif c == "changes": changes(a)
        elif c == "stop":
            if not a.poweroff(): v.qmp("quit")
            print("switched off")
        else: ap.error(f"unknown command {c}")
    except IndexError: ap.error(f"{c}: argument missing")
    except GuestError as e: print(e, file=sys.stderr); return 99
    except (LinkDown, OSError) as e:
        if c == "stop" and alive(d): quit(d, v); print("the guest did not answer; switched off"); return 0
        print(f"{e}\nThe guest is not answering. Try: reset, or back NAME.", file=sys.stderr); return 99
    return 0

if __name__ == "__main__": sys.exit(main())
