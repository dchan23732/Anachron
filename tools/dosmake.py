#!/usr/bin/env python3
"""Build the DOS 4.0 tree on Linux with its original tools and makefiles.

Reads the period NMAKE makefiles plus TOOLS.INI and runs each DOS tool through
kvikdos. The source tree is never modified: it is staged into build/dos with
CR/LF line endings. Steps run in NMAKE order; only plain assemble/compile jobs
run in parallel.
"""
import argparse, concurrent.futures as cf, os, re, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC, OURS, OUT = ROOT / "src/dos", ROOT / "src/anachron", ROOT / "build/dos"
KVIKDOS, KSRC = ROOT / "build/host/kvikdos", ROOT / "src/kvikdos/kvikdos.c"
ENV = {"PATH": r"C:\TOOLS", "LIB": r"C:\TOOLS\BLD\LIB", "INCLUDE": r"C:\TOOLS\BLD\INC",
       "INIT": r"C:\TOOLS", "COUNTRY": "USA-MS", "TMP": "H:\\"}
lock = threading.Lock()
dir_locks = {}

class BuildError(Exception): pass

def stage():
    """Copy changed sources to build/dos, converting text to CR/LF."""
    n = 0
    for p, rel in [(p, p.relative_to(SRC)) for p in SRC.rglob("*")] + [(p, Path("ANACHRON") / p.relative_to(OURS)) for p in OURS.rglob("*")]:
        q = OUT / rel
        if p.is_dir(): q.mkdir(parents=True, exist_ok=True); continue
        b = p.read_bytes()
        is_text = b"\0" not in b and p.suffix.upper() not in (".EXE", ".COM", ".OBJ", ".LIB")
        if is_text: b = b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        keep = OUT / ".stage" / rel          # pristine copy: some steps edit staged files
        if keep.exists() and q.exists() and keep.read_bytes() == b: continue
        for t in (q, keep): t.parent.mkdir(parents=True, exist_ok=True); t.write_bytes(b)
        n += 1
    return n

class Dir:
    """One makefile directory."""
    def __init__(self, path, pool, ini=None):
        self.path, self.pool, self.pending = path, pool, {}
        self.ignore = False; self.macros, self.rules, self.suffixes, self.targets, self.done = {}, {}, [], {}, set()
        self.first = None
        self.log = open(OUT / "logs" / (str(path.relative_to(OUT)).replace("/", "_") + ".log"), "a")
        self.parse((OUT / "TOOLS/TOOLS.INI").read_text("latin1"), True)
        self.parse((path / "MAKEFILE").read_text("latin1"), False)

    def expand(self, s, star=None):
        for _ in range(10):
            def sub(m):
                k = m.group(1)
                return self.macros.get(k, ENV.get(k.upper(), "") if k.upper() in ENV else self.macros.get(k.lower(), ""))
            t = re.sub(r"\$\((\w+)\)", sub, s)
            if t == s: break
            s = t
        return s.replace("$*", star) if star is not None else s

    def parse(self, text, ini):
        text = re.sub(r"\\[ \t]*\n[ \t]*", " ", text.replace("\r", "").replace("\x1a", ""))
        cur = None
        for line in text.split("\n"):
            if not line.strip() or line.lstrip().startswith("#") or line.startswith("["): continue
            if line[0] in " \t":
                if cur is not None: cur.append(line.strip())
                continue
            m = re.match(r"(\w+)\s*=\s*(.*)$", line)
            if m: self.macros[m.group(1)] = m.group(2).split("#")[0].strip(); cur = None; continue
            m = re.match(r"\.(\w+)\.(\w+)\s*:\s*$", line)
            if m: cur = self.rules[(m.group(1).upper(), m.group(2).upper())] = []; continue
            if line.upper().startswith(".SUFFIXES"):
                l = [x.strip(".").upper() for x in line.split(":", 1)[1].split()]
                self.suffixes = self.suffixes + l if l else []; cur = None; continue
            line = self.expand(re.split(r"\s#", line)[0])
            m = re.match(r"(.+?)\s*:(?!\\)\s*(.*)$", line)
            if not m: raise BuildError(f"{self.path}: cannot parse: {line}")
            cur = []
            for t in m.group(1).split():
                e = self.targets.setdefault(t.upper(), ([], []))
                e[0].extend(m.group(2).upper().split())
                if not e[1]: self.targets[t.upper()] = (e[0], cur)
                if self.first is None and not ini: self.first = t.upper()

    def file(self, name): return self.path / name.upper().replace("\\", "/")

    def wait(self):
        jobs, self.pending = self.pending, {}
        for f in jobs.values(): f.result()

    def build(self, t=None):
        with lock: dl = dir_locks.setdefault(self.path, threading.RLock())
        with dl:                              # INC is entered from several directories
            try: self.make(t or self.first); self.wait()
            finally: self.log.close()

    def make(self, t):
        if t in self.done: return
        self.done.add(t)
        deps, recipe = self.targets.get(t, ([], []))
        star, _, ext = t.rpartition("."); inferred = False
        if not recipe and star:
            for s in self.suffixes:
                if (s, ext) in self.rules and (self.file(f"{star}.{s}").exists() or f"{star}.{s}" in self.targets) and s != ext:
                    recipe, inferred = self.rules[(s, ext)], True
                    deps = deps + ([f"{star}.{s}"] if f"{star}.{s}" not in deps else []); break
        for d in deps: self.make(d)
        f = self.file(t)
        if any(d in self.pending for d in deps): stale = True
        elif not f.exists(): stale = True
        else: stale = any(self.file(d).exists() and self.file(d).stat().st_mtime_ns > f.stat().st_mtime_ns for d in deps)
        if not stale: return
        if not recipe:
            if t not in self.targets: raise BuildError(f"{self.path}: don't know how to make {t}")
            return
        cmds = [self.expand(c, star) for c in recipe]
        if inferred and ext == "OBJ" and not any(d in self.pending for d in deps):
            self.pending[t] = self.pool.submit(self.run, cmds, t)
        else:
            self.wait(); self.run(cmds, t)

    def run(self, cmds, target):
        cwd = self.path; text = []
        try:
            for c in cmds: cwd = self.command(c, cwd, text)
        finally:
            with lock: self.log.write(f"\n===== {target}\n" + "\n".join(text) + "\n"); self.log.flush()

    def command(self, c, cwd, text):
        ignore = c.startswith("-"); c = c.lstrip("-@ ")
        text.append("> " + c)
        word, _, rest = c.partition(" ") if "\t" not in c.split(" ")[0] else c.partition("\t")
        word, rest = word.upper().split("\\")[-1], rest.strip()
        P = lambda n: Path(os.path.normpath(cwd / n.upper().replace("\\", "/")))
        if word == "CD": return P(rest)
        if word in ("ECHO", "ATTRIB"): return cwd
        if word in ("DEL", "ERASE"): P(rest).unlink(missing_ok=True); return cwd
        if word == "REN": a, b = rest.split(); P(a).rename(P(b)); return cwd
        if word == "NMAKE":
            flags = [x for x in rest.split() if x[0] in "-/"]; goal = [x for x in rest.upper().split() if x[0] not in "-/"]
            sub = Dir(cwd, self.pool); sub.ignore = any("i" in x.lower() for x in flags)
            sub.build(goal[0] if goal else None); return cwd
        if word == "COPY":
            a = [x for x in rest.split() if not x.startswith("/")]
            data = b"".join(P(x).read_bytes() for x in a[0].split("+"))
            q = P(a[1]) if len(a) > 1 else cwd
            if q.is_dir(): q = q / P(a[0]).name
            q.write_bytes(data); return cwd
        exe = next((q for d in (cwd, OUT / "TOOLS") for e in ("", ".COM", ".EXE") if (q := d / (word + e)).is_file()), None)
        if not exe: raise BuildError(f"{cwd}: tool not found: {word}")
        stdin = subprocess.DEVNULL
        m = re.search(r"<\s*(\S+)", rest)
        if m: stdin = open(P(m.group(1)), "rb"); rest = rest[:m.start()].strip()
        rel = lambda p: "C:\\" + str(p.relative_to(OUT)).replace("/", "\\")
        with tempfile.TemporaryDirectory(dir=OUT / ".tmp") as tmp:
            cmd = [str(KVIKDOS), f"--mount=C:{OUT}/", "--mount=D0", "--mount=E0", f"--mount=H:{tmp}/", "--tty-in=-3", "--cwd=" + rel(cwd)]
            cmd += [f"--env={k}={v}" for k, v in ENV.items()] + [rel(exe)] + ([rest] if rest else [])
            try: r = subprocess.run(cmd, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, cwd=OUT)
            except subprocess.TimeoutExpired as e: raise BuildError(f"{cwd}: timeout: {c}\n{(e.stdout or b'')[-800:].decode('latin1')}")
        out = r.stdout.decode("latin1").replace("\r", "").replace("\x1a", ""); text.append(out)
        if r.returncode and not (ignore or self.ignore): raise BuildError(f"{cwd.relative_to(OUT)}: rc={r.returncode}: {c}\n{out[-1500:]}")
        return cwd

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("dirs", nargs="*", help="only these directories, e.g. BIOS CMD/COMMAND")
    ap.add_argument("--clean", action="store_true"); ap.add_argument("-j", type=int, default=min(12, os.cpu_count()))
    ap.add_argument("-k", action="store_true", help="keep going: build every directory and list failures")
    a = ap.parse_args(); t0 = time.time()
    if a.clean and OUT.exists(): shutil.rmtree(OUT)
    for d in ("logs", ".tmp"): (OUT / d).mkdir(parents=True, exist_ok=True)
    if not KVIKDOS.exists() or KVIKDOS.stat().st_mtime < KSRC.stat().st_mtime:
        KVIKDOS.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["gcc", "-O2", "-w", "-fno-strict-aliasing", "-o", KVIKDOS, KSRC], check=True)
    if not os.access("/dev/kvm", os.R_OK | os.W_OK): sys.exit("/dev/kvm is not accessible; kvikdos needs it")
    print(f"staged {stage()} files")
    def tree(d):
        d = str(d)
        """Flatten the directory-only makefiles into their original order."""
        mk = (OUT / d / "MAKEFILE").read_text("latin1")
        subs = re.findall(r"^\s+cd\s+(\S+)", mk, re.M)
        if not re.search(r"^make\s*=", mk, re.M) or re.search(r"^all:[ \t]*\S", mk, re.M): return [d]
        r = []
        for s in subs:
            s = s.upper().removeprefix("..\\")
            if s != "..": r += tree(os.path.normpath(os.path.join(d, s)))
        return r
    # SELECT is the original installer: unused by Anachron, damaged in the release, and its COMPRESS step fails here.
    dirs = [x.upper() for x in a.dirs] or [d for d in tree(".") if d != "SELECT"] + tree("ANACHRON"); bad = []
    # Core directories feed the rest, so they go first in order. CMD, DEV and MEMM pieces are independent of
    # each other, except that MEMM/MEMM links objects from MEMM/EMM.
    serial = [d for d in dirs if d.split("/")[0] not in ("CMD", "DEV")]
    late = [d for d in serial if d.startswith("MEMM")]; core = [d for d in serial if d not in late]
    groups = [core] + [[d] for d in dirs if d not in serial] + ([late] if late else [])
    with cf.ThreadPoolExecutor(a.j) as pool, cf.ThreadPoolExecutor(8) as outer:
        stop = threading.Event()
        def chain(ds):
            for d in ds:
                if stop.is_set(): return
                t = time.time()
                try: Dir(OUT / d, pool).build(); print(f"  ok   {d:18} {time.time()-t:5.1f}s", flush=True)
                except BuildError as e:
                    bad.append(d); print(f"  FAIL {d}\n{e}", flush=True)
                    if not a.k: stop.set()
        chain(groups[0]); list(outer.map(chain, groups[1:]))
    print(f"{len(dirs)-len(bad)}/{len(dirs)} directories in {time.time()-t0:.1f}s" + (f"; failed: {' '.join(bad)}" if bad else ""))
    return bool(bad)

if __name__ == "__main__": sys.exit(main())
