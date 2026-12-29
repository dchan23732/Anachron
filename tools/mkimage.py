#!/usr/bin/env python3
"""Make a bootable FAT16 hard disk image from build/dos. Needs mtools only; no root, no mounting."""
import argparse, os, re, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "build/dos"
HEADS, SPT, START = 16, 63, 63
EPOCH = "599616000"     # fixed timestamps (1989-01-01) keep images reproducible

CONFIG = "FILES=30\r\nBUFFERS=20\r\nLASTDRIVE=Z\r\nINSTALL=C:\\DOS\\SHARE.EXE\r\nSHELL=C:\\COMMAND.COM C:\\ /E:1024 /P\r\n"
AUTOEXEC = "@ECHO OFF\r\nCLS\r\nTYPE C:\\EPOCH.TXT\r\nPROMPT $P$G\r\nPATH C:\\DOS\r\nECHO ANACHRON M0 READY\r\n"

def chs(lba):
    c, r = divmod(lba, HEADS * SPT); h, s = divmod(r, SPT)
    return bytes([h, (s + 1) | ((c >> 2) & 0xC0), c & 0xFF])

def mt(img, *cmd, **kw):
    env = dict(os.environ, SOURCE_DATE_EPOCH=EPOCH, MTOOLS_SKIP_CHECK="1", TZ="UTC")
    r = subprocess.run([cmd[0], "-i", f"{img}@@{START*512}", *map(str, cmd[1:])], env=env, capture_output=True, text=True)
    if r.returncode: sys.exit(f"{' '.join(map(str, cmd))}: {r.stderr}")

def make(out, cylinders=130, extra=()):
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    total = cylinders * HEADS * SPT; psize = total - START
    out.unlink(missing_ok=True)
    with open(out, "wb") as f: f.truncate(total * 512)
    mt(out, "mformat", "-H", START, "-T", psize, "-h", HEADS, "-s", SPT, "-c", 4, "-r", 32, "-N", "A9A9C407", "::")
    # Boot sector: original DOS 4.0 code around the BIOS parameter block that mformat computed.
    code = bytearray((B / "BOOT/MSBOOT.BIN").read_bytes()[0x7C00:0x7E00])
    with open(out, "r+b") as f:
        f.seek(START * 512); bpb = f.read(512)
        assert bpb[0x26] == 0x29 and bpb[0x36:0x3B] == b"FAT16", "unexpected BPB"
        code[0x0B:0x3E] = bpb[0x0B:0x3E]; code[0x24] = 0x80
        f.seek(START * 512); f.write(code)
        # Master boot record: the original FDISK boot code plus one active partition.
        mbr = bytearray((B / "CMD/FDISK/FDBOOT.BIN").read_bytes())
        mbr = mbr[0x600:] if len(mbr) > 512 else mbr
        mbr = bytearray(mbr[:446].ljust(512, b"\0"))
        mbr[446:462] = b"\x80" + chs(START) + (b"\x06" if psize >= 65536 else b"\x04") + chs(total - 1) + struct.pack("<II", START, psize)
        mbr[510:] = b"\x55\xAA"
        f.seek(0); f.write(mbr)
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        def put(name, data, dest="::/"):
            p = t / name; p.write_bytes(data); os.utime(p, (int(EPOCH),) * 2); mt(out, "mcopy", "-m", "-o", p, dest)
        # IO.SYS and MSDOS.SYS must be the first two directory entries, IO.SYS starting at the first cluster.
        put("IO.SYS", (B / "BIOS/IO.SYS").read_bytes()); put("MSDOS.SYS", (B / "DOS/MSDOS.SYS").read_bytes())
        mt(out, "mattrib", "+r", "+h", "+s", "::/IO.SYS", "::/MSDOS.SYS")
        put("COMMAND.COM", (B / "CMD/COMMAND/COMMAND.COM").read_bytes())
        put("CONFIG.SYS", CONFIG.encode()); put("AUTOEXEC.BAT", AUTOEXEC.encode())
        put("EPOCH.TXT", (ROOT / "src/anachron/EPOCH.TXT").read_bytes().replace(b"\n", b"\r\n"))
        mt(out, "mmd", "::/DOS"); n = 0
        for m in re.findall(r"^copy \.\\(\S+)", (ROOT / "src/dos/CPY.BAT").read_text("latin1"), re.M | re.I):
            p = B / m.upper().replace("\\", "/")
            if p.parts[-2] in ("BIOS", "DOS", "COMMAND", "SELECT"): continue
            put(p.name, p.read_bytes(), "::/DOS/"); n += 1
        mt(out, "mlabel", "::ANACHRON")   # last: the label takes a directory entry, and IO.SYS must be first
        for src in extra: put(Path(src).name.upper(), Path(src).read_bytes())
    return n

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("-o", default=ROOT / "build/anachron.img"); a = ap.parse_args()
    print(f"{a.o}: {make(a.o)} utilities")
