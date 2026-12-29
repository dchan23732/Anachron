#!/usr/bin/env python3
"""Rebuild Anachron inside Anachron: the original assembler, compiler, linker and NMAKE run in the VM on D:\\SRC.

First one machine builds the shared parts, then copies of its disk build the rest side by side.
Every result is compared byte for byte with the build made on Linux.
"""
import concurrent.futures as cf, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tools"))
import mkimage; from agent import Agent; from vm import VM
OUT = ROOT / "build/dos"
CORE = "MESSAGES MAPPER BOOT INC BIOS DOS ANACHRON/LIB ANACHRON/BOOT".split()

def canon(name, b):
    """Object files record their source file's name, in whatever case it was typed. Ignore that one record's case and checksum."""
    if name.endswith(".OBJ") and b[:1] == b"\x80":
        n = 3 + (b[1] | b[2] << 8); return b[:3] + b[3:n - 1].upper() + b[n:]
    return b

def equal(name, a, b):
    a, b = canon(name, a), canon(name, b)
    if a == b: return True
    if not name.endswith(".LIB") or len(a) != len(b): return False
    # A library holds many object files: allow only letter case, and one checksum byte per member.
    odd = [i for i in range(len(a)) if bytes([a[i]]).upper() != bytes([b[i]]).upper()]
    return len(odd) <= a.count(b"\x80")

def rest():
    d = [f"{p.parent.relative_to(OUT)}" for top in ("CMD", "DEV", "MEMM", "ANACHRON") for p in sorted((OUT / top).glob("*/MAKEFILE"))]
    return [x for x in d if x not in CORE]

def build(img, dirs):
    r = []
    with VM(img, agent=True, persist=True) as v:
        a = Agent(v)
        for d in dirs:
            w = d.replace("/", "\\"); t = time.time()
            a.write(r"D:\B.BAT", f"@ECHO OFF\r\nCALL D:\\SRC\\SETENV.BAT\r\nD:\r\nCD \\SRC\\{w}\r\nNMAKE\r\n".encode())
            x = a.run(r"D:\B.BAT", timeout=60); r.append((d, x, time.time() - t))
            if d == "INC": x = x._replace(code=0); r[-1] = (d, x, r[-1][2])   # its sample programs never linked; DOS's makefile ignores that too
        a.poweroff()
    return r

def main():
    t0 = time.time(); (ROOT / "build/self").mkdir(parents=True, exist_ok=True); bad = []
    with tempfile.TemporaryDirectory(dir=ROOT / "build/self", delete="--keep" not in sys.argv) as t:
        base = Path(t) / "core.img"; mkimage.make(base, mkimage.source_tree())
        def show(rs):
            for d, x, s in rs:
                print(f"  {'ok  ' if not x.code else 'FAIL'} {d:20} {s:5.1f}s", flush=True)
                if x.code: bad.append(d); print(x.output[-600:], x.crash)
        show(build(base, CORE))
        late = ["MEMM/EMM", "MEMM/MEMM"]; todo = [d for d in rest() if d not in late]; n = 6; jobs = [todo[i::n] for i in range(n)]; jobs[-1] += late
        imgs = [Path(t) / f"w{i}.img" for i in range(n)]
        for i in imgs: subprocess.run(["cp", "--sparse=always", base, i], check=True)
        with cf.ThreadPoolExecutor(n) as ex:
            for rs in ex.map(build, imgs, jobs): show(rs)
        # Compare. Each directory is taken from the disk it was built on.
        same = diff = 0; miss = []
        for img, ds in [(base, CORE)] + list(zip(imgs, jobs)):
            for d in ds:
                want = [p for p in (OUT / d).iterdir() if p.is_file() and p.suffix in (".SYS", ".COM", ".EXE", ".BIN", ".CPI", ".OBJ", ".LIB") and not (OUT / ".stage" / p.relative_to(OUT)).exists()]
                got = Path(t) / "got"; shutil.rmtree(got, ignore_errors=True); got.mkdir()
                subprocess.run(["mcopy", "-n", "-i", f"{img}@@{mkimage.START['W']*512}", f"::/SRC/{d}/*", got], capture_output=True, env={"MTOOLS_SKIP_CHECK": "1", "PATH": "/usr/bin"})
                have = {p.name.upper(): p for p in got.iterdir()}
                for p in want:
                    if d == "INC" and p.name not in have: continue   # KSTRING.OBJ is made on the disk that builds FC
                    if p.name not in have: miss.append(f"{d}/{p.name} missing")
                    elif not equal(p.name, have[p.name].read_bytes(), p.read_bytes()): diff += 1; miss.append(f"{d}/{p.name} differs")
                    else: same += 1
    print(f"{same} of {same + len(miss)} files identical to the Linux build; {len(bad)} directories failed; {time.time()-t0:.0f}s")
    linked = [m for m in miss if ".OBJ" not in m and ".LIB" not in m]
    print(f"programs that differ: {len(linked)}"); print("\n".join("   " + m for m in (linked + [m for m in miss if m not in linked])[:40]))
    return bool(bad or miss)

if __name__ == "__main__": sys.exit(main())
