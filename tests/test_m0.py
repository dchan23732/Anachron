#!/usr/bin/env python3
"""M0 acceptance tests. Each test gets its own VM and a throw-away disk; they run in parallel."""
import concurrent.futures as cf, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import bootstack, mkimage
from vm import VM
IMG = ROOT / "build/anachron.img"; READY = "ANACHRON M0 READY"
TESTS = []
def test(f): TESTS.append(f); return f
def booted(**kw):
    v = VM(kw.pop("image", IMG), **kw)
    try: v.wait(READY, 25); v.wait(lambda s: s.endswith("C:\\>"), 5); return v
    except BaseException: v.close(); raise
def has(text, *want):
    for w in want: assert w in text, f"{w!r} not in:\n{text}"

@test
def boots_clean_kvm():
    with booted() as v: s = v.screen(); assert "WARNING" not in s and "error" not in s.lower(), s; v.shot(ROOT / "build/m0-boot.png")
@test
def boots_clean_tcg():
    with booted(accel="tcg") as v: assert "WARNING" not in v.screen()
@test
def dir_lists_files():
    with booted() as v: has(v.run("dir"), "COMMAND  COM", "AUTOEXEC BAT", "ANACHRON", "bytes free")
@test
def reports_version():
    with booted() as v: has(v.run("ver"), "4.00")
@test
def disk_is_healthy():
    with booted() as v:
        o = v.run("chkdsk", 30); has(o, "ANACHRON", "total disk space"); assert "lost" not in o.lower() and "error" not in o.lower(), o
@test
def c_program_runs():
    with booted() as v: has(v.run("mem"), "655360", "largest executable program size")
@test
def exe_and_com_tools_run():
    with booted() as v:
        v.run("md t"); has(v.run("xcopy c:\\dos\\m*.* t", 30), "File(s) copied"); has(v.run("fc /b dos\\mem.exe t\\mem.exe"), "no differences")
@test
def pipes_and_redirection():
    with booted() as v: v.run("echo zebra>z.txt"); v.run("echo apple>>z.txt"); o = v.run("sort < z.txt | find \"e\"", 30); assert o.index("apple") < o.index("zebra"), o
@test
def batch_errorlevel():
    with booted() as v:
        # REPLACE sets exit code 2 when nothing matches. XCOPY, FIND and CHKDSK do not: see docs/exit-codes.md.
        v.type("copy con e.bat\n@replace c:\\nofile.xyz c:\\dos\n@if errorlevel 2 echo LEVEL-OK\n"); v.qmp("send-key", keys=[{"type": "qcode", "data": "f6"}]); v.type("\n")
        time.sleep(1); has(v.run("e.bat"), "LEVEL-OK")
@test
def writes_persist_to_disk():
    with tempfile.TemporaryDirectory() as t:
        img = Path(t) / "d.img"; shutil.copy(IMG, img)
        with booted(image=img, persist=True) as v: v.run("echo saved by anachron>keep.txt"); time.sleep(0.5)
        r = subprocess.run(["mtype", "-i", f"{img}@@{63*512}", "::/KEEP.TXT"], capture_output=True, text=True); has(r.stdout, "saved by anachron")
        with booted(image=img) as v: has(v.run("type keep.txt"), "saved by anachron")
@test
def tests_never_change_the_image():
    b = IMG.read_bytes()
    with booted() as v: v.run("del autoexec.bat")
    assert IMG.read_bytes() == b
@test
def image_is_reproducible():
    with tempfile.TemporaryDirectory() as t: mkimage.make(Path(t) / "x.img"); assert (Path(t) / "x.img").read_bytes() == IMG.read_bytes()
@test
def boot_stack_has_margin():
    m = bootstack.measure(IMG); assert m["header_intact"] and 0 < m["used"] <= m["size"] // 2, m
@test
def ten_boots_in_a_row():
    for _ in range(10): booted().close()

def main():
    want = sys.argv[1:]; todo = [t for t in TESTS if not want or t.__name__ in want]; t0 = time.time(); bad = 0
    def go(t):
        s = time.time()
        try: t(); return t, None, time.time() - s
        except Exception as e: return t, f"{type(e).__name__}: {e}", time.time() - s
    with cf.ThreadPoolExecutor(6) as ex:
        for t, e, d in ex.map(go, todo): bad += bool(e); print(f"{'FAIL' if e else 'pass'}  {t.__name__:32} {d:5.1f}s" + (f"\n{e}" if e else ""), flush=True)
    print(f"{len(todo)-bad}/{len(todo)} passed in {time.time()-t0:.1f}s"); return bool(bad)
if __name__ == "__main__": sys.exit(main())
