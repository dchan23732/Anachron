#!/usr/bin/env python3
"""Make the bootable Anachron disk image from build/dos. Needs mtools only; no root, no mounting.

Layout (16 heads, 63 sectors, whole cylinders):
  cylinder 0      master boot record, Epoch state, Epoch stage 2
  WORK            shared work disk, always D:
  slot A, slot B  two complete systems; Epoch makes one of them C: and the other E:
Each volume starts at head 1; its partition header sits at head 0 of the same cylinder.
"""
import argparse, os, re, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
B = ROOT / "build/dos"; OURS = B / "ANACHRON"
HEADS, SPT = 16, 63; CYL = HEADS * SPT
WORK, SLOT = 516, 130                          # sizes in cylinders: 254 MB, 64 MB
START = {"W": 1 * CYL + SPT, "A": (1 + WORK) * CYL + SPT, "B": (1 + WORK + SLOT) * CYL + SPT}   # first sector of each volume
SIZE = {"W": WORK * CYL - SPT, "A": SLOT * CYL - SPT, "B": SLOT * CYL - SPT}
TOTAL = (1 + WORK + 2 * SLOT) * CYL
EPOCH = "599616000"     # fixed timestamps (1989-01-01) keep images reproducible

CONFIG = "DEVICE=C:\\ANACHRON\\HEART.SYS\r\nFILES=40\r\nBUFFERS=20\r\nLASTDRIVE=Z\r\nINSTALL=C:\\DOS\\SHARE.EXE\r\nSHELL=C:\\COMMAND.COM C:\\ /E:1024 /P\r\n"
AUTOEXEC = """@ECHO OFF
CLS
TYPE C:\\BANNER.TXT
PROMPT $P$G
PATH C:\\DOS;C:\\ANACHRON
SET TEMP=D:\\TEMP
SET ASHHIST=D:\\ASH.HIS
HEART
ECHO ANACHRON M1 READY
AGENT /AUTO
AI /AUTO
ASH
"""

def chs(lba):
    c, r = divmod(lba, CYL); h, s = divmod(r, SPT)
    return bytes([h, (s + 1) | ((c >> 2) & 0xC0), c & 0xFF])

def entry(kind, lba, n, base=0, active=False):
    """A 16-byte partition entry; base is what the relative sector number counts from."""
    return (b"\x80" if active else b"\0") + chs(lba) + bytes([kind]) + chs(lba + n - 1) + struct.pack("<II", lba - base, n)

def mt(img, vol, *cmd):
    env = dict(os.environ, SOURCE_DATE_EPOCH=EPOCH, MTOOLS_SKIP_CHECK="1", TZ="UTC")
    r = subprocess.run([cmd[0], "-i", f"{img}@@{START[vol]*512}", *map(str, cmd[1:])], env=env, capture_output=True, text=True)
    if r.returncode: sys.exit(f"{' '.join(map(str, cmd))}: {r.stderr}")

def put(img, vol, tree):
    """Copy {"DIR/NAME": bytes} to a volume. Root files go first, in the given order."""
    with tempfile.TemporaryDirectory() as t:
        batch = {"": []}
        for name, data in tree.items():
            d, _, n = name.rpartition("/")
            p = Path(t) / "f" / d / n; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data); os.utime(p, (int(EPOCH),) * 2)
            batch.setdefault(d, []).append(p)
        if batch[""]: mt(img, vol, "mcopy", "-m", "-o", *batch.pop(""), "::/")
        else: batch.pop("")
        dirs = sorted({"/".join(d.split("/")[:i]) for d in batch for i in range(1, d.count("/") + 2)})
        if dirs: mt(img, vol, "mmd", *["::/" + d for d in dirs])
        for d, ps in batch.items(): mt(img, vol, "mcopy", "-m", "-o", *ps, f"::/{d}/")

def format_volume(f, img, vol, label, cluster, serial):
    mt(img, vol, "mformat", "-H", START[vol], "-T", SIZE[vol], "-h", HEADS, "-s", SPT, "-c", cluster, "-r", 32, "-N", serial, "::")
    code = bytearray((B / "BOOT/MSBOOT.BIN").read_bytes()[0x7C00:0x7E00])   # the original DOS 4.0 boot code
    f.seek(START[vol] * 512); bpb = f.read(512)
    assert bpb[0x26] == 0x29 and bpb[0x36:0x3B] == b"FAT16", "unexpected BPB"
    code[0x0B:0x3E] = bpb[0x0B:0x3E]; code[0x24] = 0x80
    f.seek(START[vol] * 512); f.write(code)

def system_files():
    # IO.SYS and MSDOS.SYS must be the first two directory entries, IO.SYS starting at the first cluster.
    t = {"IO.SYS": B / "BIOS/IO.SYS", "MSDOS.SYS": B / "DOS/MSDOS.SYS", "COMMAND.COM": B / "CMD/COMMAND/COMMAND.COM"}
    t = {k: v.read_bytes() for k, v in t.items()}
    t["CONFIG.SYS"] = CONFIG.encode(); t["AUTOEXEC.BAT"] = AUTOEXEC.replace("\n", "\r\n").encode()
    t["BANNER.TXT"] = (OURS / "BANNER.TXT").read_bytes()
    for m in re.findall(r"^copy \.\\(\S+)", (ROOT / "src/dos/CPY.BAT").read_text("latin1"), re.M | re.I):
        p = B / m.upper().replace("\\", "/")
        if p.parts[-2] not in ("BIOS", "DOS", "COMMAND", "SELECT"): t["DOS/" + p.name] = p.read_bytes()
    for p in sorted(OURS.glob("*/*.*")):
        if p.suffix in (".COM", ".EXE", ".ASH") : t["ANACHRON/" + p.name] = p.read_bytes()
    t["ANACHRON/HEART.SYS"] = (ROOT / "build/heart/HEART.SYS").read_bytes()
    t["ANACHRON/LICENSE.TXT"] = licenses()
    return t

def licenses():
    """Both MIT licenses ask to travel with every copy."""
    t = "Anachron\n\n" + (ROOT / "LICENSE").read_text() + "\n\nMS-DOS 4.0, on which it is built\n\n" + (ROOT / "src/dos-LICENSE").read_text().replace("\r", "")
    return t.replace("\n", "\r\n").encode("ascii")

def state_sector():
    s = bytearray(512); s[0:16] = b"EPOCHST1" + bytes([0, 0xFF, 0, 0, 0, 0, 0, 0])
    for i, v in enumerate("AB"):
        s[32 + 16 * i:48 + 16 * i] = entry(6, START[v], SIZE[v], active=True)
        s[64 + 16 * i:80 + 16 * i] = entry(5, START[v] - SPT, SIZE[v] + SPT, base=START["W"] - SPT)
    h, cl, ch = chs(START["W"] - SPT); s[96:100] = bytes([cl, ch, 0x80, h])
    s[511] = -sum(s) & 0xFF
    return bytes(s)

def make(out, work=None):
    """work: extra files for the work disk."""
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    with open(out, "wb") as f: f.truncate(TOTAL * 512)
    files = system_files()
    with open(out, "r+b", buffering=0) as f:
        for v, label, c, sn in (("W", "WORK", 8, "A9A9C400"), ("A", "ANACHRON", 4, "A9A9C40A"), ("B", "ANACHRON", 4, "A9A9C40B")):
            format_volume(f, out, v, label, c, sn)
            put(out, v, files if v != "W" else {"TEMP/README.TXT": b"Scratch space. Anything here may be deleted.\r\n", **(work or {})})
            if v != "W": mt(out, v, "mattrib", "+r", "+h", "+s", "::/IO.SYS", "::/MSDOS.SYS")
            mt(out, v, "mlabel", f"::{label}")   # last: the label takes a directory entry, and IO.SYS must be first
            # Partition header: this volume, and for WORK a link to the slot that is not running.
            ebr = bytearray(512); ebr[446:462] = entry(6, START[v], SIZE[v], base=START[v] - SPT); ebr[510:] = b"\x55\xAA"
            if v == "W": ebr[462:478] = state_sector()[80:96]
            f.seek((START[v] - SPT) * 512); f.write(ebr)
        st = state_sector(); mbr = bytearray((OURS / "BOOT/EPOCH1.BIN").read_bytes()); s2 = (OURS / "BOOT/EPOCH2.BIN").read_bytes()
        assert len(mbr) <= 440 and len(s2) <= 8192, "Epoch is too big"
        mbr = bytearray(mbr.ljust(512, b"\0")); mbr[446:462] = st[32:48]
        mbr[462:478] = entry(5, START["W"] - SPT, TOTAL - START["W"] + SPT); mbr[510:] = b"\x55\xAA"
        f.seek(0); f.write(mbr + st + s2.ljust(8192, b"\0")); f.seek(19 * 512); f.write(st)
    return len(files)

SETENV = """@ECHO OFF
SET PATH=D:\\SRC\\TOOLS;C:\\DOS;C:\\ANACHRON
SET LIB=D:\\SRC\\TOOLS\\BLD\\LIB
SET INCLUDE=D:\\SRC\\TOOLS\\BLD\\INC
SET INIT=D:\\SRC\\TOOLS
SET COUNTRY=USA-MS
SET TMP=D:\\TEMP
"""

def source_tree():
    """Everything needed to rebuild the system inside the machine, as D:\\SRC."""
    st = B / ".stage"; t = {f"SRC/{p.relative_to(st)}".upper(): p.read_bytes() for p in sorted(st.rglob("*")) if p.is_file()}
    t = {k: v for k, v in t.items() if "/SELECT/" not in k}
    t["SRC/TOOLS/NOSRVBLD.COM"] = (OURS / "UTIL/CLEANRUN.COM").read_bytes()   # that tool reads memory it never set
    for p in sorted((ROOT / "src/heart").iterdir()): t[f"SRC/HEART/{p.name.upper()}"] = p.read_bytes().replace(b"\n", b"\r\n")
    t["SRC/LICENSE.TXT"] = licenses()
    t["SRC/SETENV.BAT"] = SETENV.replace("\n", "\r\n").encode()
    t["SRC/SETENV.ASH"] = SETENV.replace("@ECHO OFF\n", "").replace("\n", "\r\n").encode()
    return t

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", default=ROOT / "build/anachron.img"); ap.add_argument("--no-src", action="store_true", help="leave the sources off the work disk"); a = ap.parse_args()
    print(f"{a.o}: {make(a.o, None if a.no_src else source_tree())} files per slot")
