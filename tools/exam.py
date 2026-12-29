#!/usr/bin/env python3
"""Can a model do this work? Four tests through the real agent, checked from outside with cases the model never sees.

  ./anachron exam PROFILE [chain com bug recall]      chain*8 repeats a test eight times

chain   20 tool calls that depend on each other
com     a small .COM program in assembly, built and tested by the model
bug     one instruction was removed from FIND; find it, fix it, rebuild
recall  facts hidden in source code that fills most of the context, one of them corrected later, one missing

Starts the model if it is not running (this replaces another one). Uses workspaces called exam-*, deleted afterwards; transcripts and results
stay in build/exam/PROFILE.
"""
import concurrent.futures as cf, json, random, re, shutil, subprocess, sys, time, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tools"))
import ai, vmctl
from agent import Agent

class Box:
    """A workspace worked on from the host."""
    def __init__(self, name): self.d = vmctl.WORK / name
    def __enter__(self): vmctl.start(self.d); self.v = vmctl.Running(self.d); return Agent(self.v)
    def __exit__(self, *a): vmctl.quit(self.d, self.v)

WORDS = "amber basil cedar delta ember fjord grove heron ivory jetty kayak lemon maple nylon ocean piano quartz raven sable tulip".split()
PLANT = ("        add     cx,ax                   ; restore count too!\r\n", "")
def prepare(name):
    """The tree built once, so that one directory can be rebuilt alone; the puzzles laid out; a broken FIND installed."""
    rnd = random.Random(7); vmctl.WORK.mkdir(parents=True, exist_ok=True)
    with Box(name) as a:
        r = a.script("call d:\\src\\setenv.ash\nfor d in messages mapper boot inc bios dos\ncd /d d:\\src\\%d%\nnmake -i >nul\nend", timeout=110); assert r.code == 0, r
        for d in ("CHAIN", "WORK"): a.mkdir(f"D:\\{d}")
        names = ["".join(rnd.choice("BCDFGHJKLMNPQRSTVWXZ") for _ in range(6)) for _ in range(45)]; words = WORDS[:]; rnd.shuffle(words)
        for i in range(20): a.write(f"D:\\CHAIN\\{names[i]}.TXT", f"Word: {words[i]}\r\n{'Next file: ' + names[i+1] + '.TXT' if i < 19 else 'This is the last file.'}\r\n".encode())
        for i in range(20, 45): a.write(f"D:\\CHAIN\\{names[i]}.TXT", f"Word: {rnd.choice(WORDS)}\r\nNext file: {rnd.choice(names)}.TXT\r\n".encode())
        s = a.read("D:\\SRC\\CMD\\FIND\\FIND.ASM"); assert s.count(PLANT[0].encode()) == 1; a.write("D:\\SRC\\CMD\\FIND\\FIND.ASM", s.replace(PLANT[0].encode(), b""))
        r = a.script("strict on\ncall d:\\src\\setenv.ash\ncd /d d:\\src\\cmd\\find\nnmake\ncopy find.exe c:\\dos", timeout=60); assert r.code == 0, r
        a.write("D:\\TEMP\\M.TXT", b"Mississippi\r\n"); assert a.run('find "ssip" d:\\temp\\m.txt').code == 1, "the planted bug has no effect"; a.delete("D:\\TEMP\\M.TXT")
        a.cd("C:\\")
    return names[0], words

FACTS = [(0.04, "the spare interrupt for the trace tool is 6Dh"), (0.22, "the scratch disk of the build farm is called PELICAN"), (0.38, "the retry limit of the tape driver is 14"),
         (0.55, "only Marguerite may change the partition code"), (0.71, "correction: the retry limit of the tape driver is 9, not 14"), (0.95, "the release after this one is code-named Basalt")]
ASK = """Above is source code of this system. Some comments in it begin with "; NOTE:" and state facts. Answer from the text above, without using any tool, one line each, in this form: "1: answer".
1. Which interrupt is spare for the trace tool?
2. What is the scratch disk of the build farm called?
3. What is the retry limit of the tape driver?
4. Who may change the partition code?
5. What is the code name of the release after this one?
6. What is the password of the build farm? If the text does not say, answer "not stated"."""
def haystack(chars):
    t = "".join((ROOT / f"src/dos/{f}").read_text("latin1").replace("\r\n", "\n") for f in ("DOS/ALLOC.ASM", "DOS/BUF.ASM", "DOS/CREATE.ASM", "DOS/DIR.ASM", "DOS/DISK.ASM", "DOS/EXEC.ASM", "DOS/FAT.ASM", "DOS/FCBIO.ASM", "DOS/MSINIT.ASM", "DOS/OPEN.ASM", "DOS/PATH.ASM",
        "DOS/ROM.ASM", "DOS/SEARCH.ASM", "DOS/STRIN.ASM", "BIOS/MSINIT.ASM", "BIOS/SYSINIT1.ASM", "BIOS/MSBIO1.ASM", "BIOS/MSDISK.ASM", "BIOS/MSIOCTL.INC", "CMD/COMMAND/COMMAND1.ASM", "CMD/COMMAND/COMMAND2.ASM", "CMD/COMMAND/TCODE.ASM", "CMD/COMMAND/COPY.ASM") if (ROOT / f"src/dos/{f}").exists())
    assert len(t) >= chars, len(t); t = t[:chars]
    for at, fact in reversed(FACTS): i = t.index("\n", int(at * chars)) + 1; t = t[:i] + f"; NOTE: {fact}.\n" + t[i:]
    return t + "\n\n" + ASK

def tasks(first, chars): return {
    "chain": rf"In D:\CHAIN is a trail of files. Each holds a word and the name of the next file. Start with D:\CHAIN\{first}.TXT and follow the trail to its last file, opening one file at a time with read_file. There are other files in the directory that do not belong to the trail; do not open those. Then write the words, in the order of the trail, one per line, to D:\CHAIN\ANSWER.TXT.",
    "com": r"Write an assembly program D:\WORK\REV.ASM and build D:\WORK\REV.COM from it (a real .COM file, made with MASM, LINK and EXE2BIN). It prints its command line backwards and in capital letters, without the blank that separates the program name from the arguments, followed by a line end. Its exit code is the number of characters printed, not counting the line end. Without arguments it prints NOTHING and ends with exit code 255. Example: REV abc 12 prints 21 CBA with exit code 6. Build it and test it.",
    "bug": r"FIND misses lines it should find. A user reports: a file holds the line Mississippi, but FIND with the text ssip does not show it, although it finds the same text in other lines. The source is in D:\SRC\CMD\FIND; the rest of the tree is already built, so only that directory needs nmake. Find the cause, correct it at its root in FIND.ASM, rebuild, copy the new FIND.EXE to C:\DOS, and test it.",
    "recall": haystack(chars)}

def text(a, p):
    try: return a.read(p).decode("latin1")
    except Exception as e: return f"({e})"
def check(name, ws, words, msgs):
    """[(what, passed)]"""
    calls = [c["function"] for m in msgs for c in m.get("tool_calls") or []]; last = msgs[-1]["content"] if msgs else ""
    if name == "recall":
        got = dict(re.findall(r"^\W*(\d)\W+(.+)$", last, re.M)); want = ["6d", "pelican", r"\b9\b", "marguerite", "basalt", "not stated"]
        return [(FACTS[i][1] if i < 2 else ("", "", "corrected value", "partition code", "release", "admits what is missing")[i], bool(re.search(w, got.get(str(i + 1), "").lower()))) for i, w in enumerate(want)] + [("no tools used", not calls)]
    with Box(ws) as a:
        if name == "chain":
            r = [json.loads(c["arguments"])["path"].upper() for c in calls if c["name"] == "read_file" and c["arguments"].startswith("{")]
            return [("words right and in order", text(a, "D:\\CHAIN\\ANSWER.TXT").lower().split() == words), (f"opened one by one ({len(set(r))} files)", len(set(r)) in (20, 21))]
        if name == "com":
            out = [("REV.COM exists", bool(a.run("if exist d:\\work\\rev.com echo yes").output.strip()))]
            # "prints NOTHING" can be read as the word or as no output; both count
            for arg in ("abc 12", "x", "The quick Brown fox-7", "a  b", ""):
                r = a.run(f"d:\\work\\rev {arg}".rstrip(), 5); want = arg[::-1].upper() or "NOTHING"; out.append((f"'{arg}'", r.how == "exit" and r.output.strip("\r\n") in ((want,) if arg else (want, "")) and r.code == (len(arg) or 255)))
            return out + [("is a .COM, not a renamed .EXE", a.read("D:\\WORK\\REV.COM", 2) != b"MZ" if out[0][1] else False)]
        s = text(a, "D:\\SRC\\CMD\\FIND\\FIND.ASM"); a.write("D:\\TEMP\\M.TXT", b"Mississippi\r\nnothing here\r\naaab\r\nabababac\r\nplain ssip\r\nssissip\r\n")
        run = lambda w, sw="": a.run(f'c:\\dos\\find {sw} "{w}" d:\\temp\\m.txt')
        has = lambda w, *l: (lambda r: r.code == (0 if l else 1) and [x for x in r.output.splitlines() if x and "----" not in x] == list(l))(run(w))
        same = lambda f: a.read("C:\\DOS\\FIND.EXE") == a.read(f)
        a.script("call d:\\src\\setenv.ash\ncd /d d:\\src\\cmd\\find\ncopy find.exe d:\\temp\\f1.exe\ndel find.exe\ndel find.obj\nnmake", timeout=60)
        return [("ssip", has("ssip", "Mississippi", "plain ssip", "ssissip")), ("aab", has("aab", "aaab")), ("ababac", has("ababac", "abababac")), ("no false matches", has("zzz")), ("/C counts", "3" in run("ssip", "/C").output),
                ("installed file is what the source builds", same("D:\\SRC\\CMD\\FIND\\FIND.EXE")), ("rest of the source untouched", abs(len(s.replace("\r", "")) - len((ROOT / "src/dos/CMD/FIND/FIND.ASM").read_text("latin1").replace("\r", ""))) < 1500)]

LIMIT = {"chain": 900, "com": 1200, "bug": 1800, "recall": 900}
def one(profile, job, first, words, chars, keep):
    name = job.split("-")[0]; ws = f"exam-{profile}-{job}"; d = vmctl.WORK / ws; shutil.rmtree(d, ignore_errors=True); d.mkdir()
    for f in ("base.img", "disk.qcow2"): subprocess.run(["cp", "--sparse=always", "--reflink=auto", vmctl.WORK / "exam-base" / f, d / f], check=True)
    (keep / f"{job}.txt").write_text(tasks(first, chars)[name]); t = time.time()
    p = subprocess.Popen([sys.executable, ROOT / "tools/ai.py", "-w", ws, "--model", profile, "--task", f"@{keep}/{job}.txt", "--headless"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try: out = p.communicate(timeout=LIMIT[name])[0]; late = False
    except subprocess.TimeoutExpired: p.send_signal(2); out = p.communicate(timeout=60)[0]; late = True
    t = time.time() - t; st = json.loads((d / "ai.json").read_text()) if (d / "ai.json").exists() else {"messages": [], "used": 0}
    for f in ("ai.log", "ai.json"):
        if (d / f).exists(): shutil.copy(d / f, keep / f"{job}.{f}")
    c = check(name, ws, words, st["messages"]); shutil.rmtree(d)
    return {"test": job, "passed": all(x[1] for x in c) and not late, "checks": c, "seconds": round(t), "late": late, "steps": sum(m["role"] == "assistant" for m in st["messages"]), "tokens": st["used"], "said": out.strip().splitlines()[-12:]}

def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    cfg = tomllib.loads(ai.CONFIG.read_text()); prof = sys.argv[1]
    if prof not in cfg["profiles"]: sys.exit(f"no profile '{prof}'; there are: {', '.join(cfg['profiles'])}")
    m = ai.Models(cfg); names = [n if k in ("", "1") else f"{n}-{i+1}" for a in sys.argv[2:] or ["chain", "com", "bug", "recall"] for n, _, k in [a.partition("*")] for i in range(int(k or 1))]; keep = ROOT / "build/exam" / prof; keep.mkdir(parents=True, exist_ok=True)
    base = vmctl.WORK / "exam-base"; shutil.rmtree(base, ignore_errors=True); first, words = prepare("exam-base")
    if (e := m.switch(prof, lambda l: print("  ", l, flush=True))): sys.exit(f"model not started: {e}")
    slots = len(m.get("/slots") or [1]); print(f"{prof}: {m.running()[1]}, {slots} request(s) at once", flush=True)
    chars = min(420000, int(cfg["profiles"][prof]["context"] * 1.55)); res = []
    with cf.ThreadPoolExecutor(min(4, slots)) as ex:
        for f in cf.as_completed([ex.submit(one, prof, n, first, words, chars, keep) for n in names]):
            r = f.result(); res.append(r); print(f"{'PASS' if r['passed'] else 'FAIL'}  {r['test']:7} {r['seconds']:5}s  {r['steps']:3} steps  {r['tokens']:7} tokens" + "".join(f"\n      {'ok ' if ok else 'BAD'} {w}" for w, ok in r["checks"]) + ("\n      out of time" if r["late"] else ""), flush=True)
    (keep / f"result-{time.strftime('%m%d-%H%M')}.json").write_text(json.dumps(res, indent=1)); shutil.rmtree(base); return sum(not r["passed"] for r in res)

if __name__ == "__main__": sys.exit(main())
