#!/usr/bin/env python3
"""Milestone backups, kept read-only outside the project folder so nothing working in the project can damage them.

  save NAME          test, tag and back up the committed state
  verify NAME        check checksums, then rebuild from the backup alone and compare the disk image
  restore NAME DIR   recreate the project in a new directory (never overwrites)
  list
"""
import hashlib, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("ANACHRON_BACKUPS", Path.home() / "Anachron-backups"))
def run(*c, cwd=ROOT): return subprocess.run([str(x) for x in c], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def check(d):
    for line in (d / "SHA256SUMS").read_text().splitlines():
        h, n = line.split("  ")
        if sha(d / n) != h: sys.exit(f"DAMAGED: {d / n}")

def save(name):
    d = STORE / name
    if d.exists(): sys.exit(f"{d} already exists; milestones are never overwritten")
    if run("git", "status", "--porcelain"): sys.exit("commit your changes first")
    if subprocess.run([ROOT / "anachron", "build"]).returncode or subprocess.run([ROOT / "anachron", "test"]).returncode: sys.exit("not saved: build or tests failed")
    if name in run("git", "tag").split():
        if run("git", "rev-parse", f"{name}^{{commit}}") != run("git", "rev-parse", "HEAD"): sys.exit(f"tag {name} exists on another commit")
    else: run("git", "tag", "-a", name, "-m", f"Milestone {name}")
    tmp = STORE / f".{name}.partial"; shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    run("git", "bundle", "create", tmp / "anachron.bundle", "--all")
    run("cp", "--sparse=always", ROOT / "build/anachron.img", tmp)      # mostly empty space
    (tmp / "INFO.txt").write_text(f"Anachron {name}\ncommit {run('git', 'rev-parse', 'HEAD')}\nsaved {time.strftime('%Y-%m-%d %H:%M')}\n\n"
        "Boot it:    qemu-system-i386 -snapshot -drive file=anachron.img,format=raw\n"
        f"Get source: git clone -b {name} anachron.bundle Anachron\n")
    (tmp / "SHA256SUMS").write_text("".join(f"{sha(p)}  {p.name}\n" for p in sorted(tmp.iterdir())))
    for p in tmp.iterdir(): p.chmod(0o444)
    tmp.rename(d); d.chmod(0o555); print(f"saved {d}")

def restore(name, dest):
    d, dest = STORE / name, Path(dest).expanduser().resolve()
    if dest.exists(): sys.exit(f"{dest} already exists; choose a new folder")
    check(d); run("git", "clone", "-q", "-b", name, d / "anachron.bundle", dest, cwd=STORE)
    run("git", "switch", "-q", "-c", f"from-{name}", cwd=dest); (dest / "build").mkdir(exist_ok=True)
    run("cp", "--sparse=always", d / "anachron.img", dest / "build/anachron.img"); (dest / "build/anachron.img").chmod(0o644); print(f"restored {name} to {dest}")

def verify(name):
    check(STORE / name)
    with tempfile.TemporaryDirectory() as t:
        restore(name, Path(t) / "a"); (Path(t) / "a/build/anachron.img").unlink()
        run("./anachron", "build", cwd=Path(t) / "a")
        same = sha(Path(t) / "a/build/anachron.img") == sha(STORE / name / "anachron.img")
    print("checksums good; image rebuilt from the backup is " + ("identical" if same else "DIFFERENT")); return not same

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"]: print("\n".join(f"{d.name}: " + " | ".join((d / "INFO.txt").read_text().splitlines()[1:3]) for d in sorted(STORE.glob("[!.]*"))) or "none yet")
    elif len(a) == 2 and a[0] in ("save", "verify"): sys.exit(globals()[a[0]](a[1]))
    elif len(a) == 3 and a[0] == "restore": restore(a[1], a[2])
    else: sys.exit(__doc__)
