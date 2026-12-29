#!/usr/bin/env python3
"""Build Heart, the 32-bit kernel: build/heart/HEART.SYS from src/heart. Needs gcc and binutils.

  heart.py [--tcc PATH] [-o FILE]     --tcc: compile the C files with TCC instead (it must go on working: it will be the compiler inside)
"""
import argparse, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; SRC = ROOT / "src/heart"
CFLAGS = "-m32 -march=i486 -std=gnu99 -Os -ffreestanding -fno-pic -fno-pie -fno-stack-protector -fno-asynchronous-unwind-tables -fcf-protection=none -fno-strict-aliasing -fno-tree-loop-distribute-patterns -mno-sse -mno-mmx -msoft-float --param=min-pagesize=0 -Wall -Wextra -Werror".split()

def run(*c, cwd=None):
    r = subprocess.run([str(x) for x in c], cwd=cwd, capture_output=True, text=True)
    if r.returncode: raise SystemExit(f"{' '.join(map(str, c))}\n{r.stdout}{r.stderr}")
    return r.stdout

def build(out, tcc=None, src=SRC):
    tcc = tcc and Path(tcc).resolve(); out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t); objs = []
        for f in ["entry.S"] + sorted(p.name for p in src.glob("*.c")):
            o = t / (f + ".o"); objs.append(o)
            if tcc and f.endswith(".c"): run(tcc, f"-B{tcc.parent}", f"-I{tcc.parent}/include", "-c", "--param=min-pagesize=0", "-Wall", "-Werror", "-o", o, f, cwd=src)
            else: run("gcc", *CFLAGS, "-c", "-o", o, f, cwd=src)
        run("ld", "-m", "elf_i386", "--build-id=none", "-z", "noexecstack", "--no-warn-rwx-segments", "-T", src / "heart.ld", "-o", t / "kernel.elf", *objs)
        run("objcopy", "-O", "binary", t / "kernel.elf", t / "kernel.bin")
        k = bytearray((t / "kernel.bin").read_bytes()); assert len(k) % 4 == 0 and k[8:15] == b"HEART01", "unexpected kernel layout"
        k[-4:] = struct.pack("<I", -sum(struct.unpack(f"<{len(k)//4}I", k)) & 0xFFFFFFFF); (t / "kernel.bin").write_bytes(k)
        run("gcc", "-m32", "-c", "-Wa,-I" + str(t), "-o", t / "stub.o", src / "stub.S")
        run("ld", "-m", "elf_i386", "--build-id=none", "-z", "noexecstack", "--no-warn-rwx-segments", "-Ttext=0", "-o", t / "stub.elf", t / "stub.o")
        run("objcopy", "-O", "binary", "-j", ".text", t / "stub.elf", t / "stub.bin")
        b = (t / "stub.bin").read_bytes(); assert len(b) < 60000, "HEART.SYS must stay below 64 KB"
        out.write_bytes(b); out.with_suffix(".MAP").write_text(run("nm", "-n", t / "kernel.elf"))
    return len(b), len(k)

def log(mem):
    """The kernel's log from a machine's memory; mem(address, size) reads it. None if no kernel was there."""
    h = mem(0x110000, 24)
    if h[8:15] != b"HEART01": return None
    text, used = struct.unpack("<II", h[16:24]); n = struct.unpack("<I", mem(used, 4))[0]; b = mem(text, 16384)
    return (b[:n] if n <= 16384 else b[n % 16384:] + b[:n % 16384]).decode("latin1")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tcc"); ap.add_argument("-o", default=ROOT / "build/heart/HEART.SYS"); a = ap.parse_args()
    f, k = build(a.o, a.tcc); print(f"{a.o}: {f} bytes, kernel {k}")
