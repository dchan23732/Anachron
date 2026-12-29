#!/usr/bin/env python3
"""Pack ready-to-run disk images for people who do not want to build.

  ./anachron release TAG...     e.g. M0 M1. Builds each tag from a fresh copy of the repository; writes build/release/anachron-TAG.zip

Only committed work goes in. Nothing is uploaded.
"""
import hashlib, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; OUT = ROOT / "build/release"

QEMU = "qemu-system-i386 -M pc-i440fx-9.2 -cpu pentium -m 16 -vga std -nic none -drive file=anachron.img,format=raw,if=ide"
HOWTO = """Anachron {tag}
commit {commit}

A hobby operating system grown from Microsoft's MIT-licensed MS-DOS 4.0. Made for the QEMU virtual machine only:
do not write this image to a real disk.

Install QEMU 9.2 or newer (https://www.qemu.org/download/), open a terminal in this folder and run:

  {qemu}

Changes are kept in anachron.img. To throw them away when you close the window, add ,snapshot=on at the end.
It runs well without hardware support; on Linux you can add  -accel kvm .

Unofficial; not connected with Microsoft or IBM. Licenses: LICENSE.txt (Anachron), LICENSE-DOS.txt (MS-DOS 4.0). No warranty.
"""

def git(*a): return subprocess.run(["git", "-C", ROOT, *a], check=True, capture_output=True, text=True).stdout.strip()

def pack(tag):
    commit = git("rev-parse", "--verify", tag + "^{commit}")
    with tempfile.TemporaryDirectory(dir=OUT) as t:
        src = Path(t) / "src"; subprocess.run(["git", "clone", "-q", ROOT, src], check=True); subprocess.run(["git", "-C", src, "checkout", "-q", commit], check=True)
        r = subprocess.run([src / "anachron", "build"], capture_output=True, text=True)
        if r.returncode: raise SystemExit(f"{tag} does not build:\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
        files = {"README.txt": HOWTO.format(tag=tag, commit=commit, qemu=QEMU), "LICENSE.txt": (ROOT / "LICENSE").read_text(), "LICENSE-DOS.txt": (ROOT / "src/dos-LICENSE").read_text()}
        tmp = Path(t) / "z"; d = f"anachron-{tag}"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for n, s in files.items(): z.writestr(zipfile.ZipInfo(f"{d}/{n}", (2026, 1, 1, 0, 0, 0)), s.replace("\r", "").replace("\n", "\r\n"), zipfile.ZIP_DEFLATED)
            with open(src / "build/anachron.img", "rb") as f, z.open(f"{d}/anachron.img", "w") as o:
                while b := f.read(1 << 20): o.write(b)
        p = OUT / f"{d}.zip"; tmp.chmod(0o644); tmp.replace(p)
    return p

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"): sys.exit(__doc__)
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as ex:
        for p in ex.map(pack, sys.argv[1:]): print(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}  {p.stat().st_size / 1e6:.1f} MB", flush=True)
