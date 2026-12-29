#!/usr/bin/env python3
"""Tests for Heart, the 32-bit kernel."""
import os, struct, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from kit import test, main, agent_vm, booted, has, eq, IMG
import heart, mkimage; from vm import VM
TCC = Path(os.environ.get("TCC", ROOT / "third_party/tinycc/i386-tcc")); OK = "Heart: back to DOS\n"

def image(t, config=None, kernel=None):
    """An image with another CONFIG.SYS line or kernel in both slots."""
    p = Path(t) / "x.img"; import subprocess; subprocess.run(["cp", "--sparse=always", IMG, p], check=True)
    for v in "AB":
        for name, data in (("CONFIG.SYS", config and mkimage.CONFIG.replace("HEART.SYS", "HEART.SYS " + config, 1).encode()), ("ANACHRON/HEART.SYS", kernel)):
            if data: f = Path(t) / "f"; f.write_bytes(data); mkimage.mt(p, v, "mcopy", "-o", f, "::/" + name)
    return p

def runs(**kw):
    with booted(**kw) as v:
        has(v.debug(), "32-bit, cr0", OK); eq(heart.log(v.mem), v.debug()); has(v.run("ver"), "4.00")
@test
def kernel_runs_and_dos_goes_on_kvm(): runs()
@test
def kernel_runs_and_dos_goes_on_tcg(): runs(accel="tcg")
@test
def kernel_built_with_tcc_runs():
    if not TCC.exists(): print("      (no TCC in third_party/tinycc: skipped)"); return
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        heart.build(Path(t) / "T.SYS", TCC); runs(image=image(t, kernel=(Path(t) / "T.SYS").read_bytes()))
@test
def build_is_reproducible():
    with tempfile.TemporaryDirectory() as t: heart.build(Path(t) / "H.SYS"); eq((Path(t) / "H.SYS").read_bytes() == (ROOT / "build/heart/HEART.SYS").read_bytes(), True)
def fault(kind, accel, *want, tcc=False):
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        if tcc: heart.build(Path(t) / "T.SYS", TCC)
        with VM(image(t, config="/FAULT:" + kind, kernel=(Path(t) / "T.SYS").read_bytes() if tcc else None), accel=accel) as v:
            s = v.wait("machine is stopped", 8); has(s, "HEART STOPPED", *want); has(v.debug(), *want); has(heart.log(v.mem), *want)
@test
def divide_error_is_reported_kvm(): fault("DE", "kvm", "divide error", "vector 0")
@test
def divide_error_is_reported_tcg(): fault("DE", "tcg", "divide error", "vector 0")
@test
def invalid_opcode_is_reported(): fault("UD", "kvm", "invalid opcode", "code 0F 0B")
@test
def fault_report_works_with_tcc():
    if TCC.exists(): fault("UD", "kvm", "invalid opcode", "code 0F 0B", tcc=True)
@test
def protection_fault_is_reported(): fault("GP", "kvm", "general protection", "error 00007770")
@test
def damaged_kernel_is_refused():
    b = bytearray((ROOT / "build/heart/HEART.SYS").read_bytes()); b[-300] ^= 0x40
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        with booted(image=image(t, kernel=bytes(b))) as v: has(v.debug(), "damaged while loading"); has(v.run("ver"), "4.00")
@test
def missing_kernel_gives_plain_dos():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        p = image(t); [mkimage.mt(p, v, "mdel", "::/ANACHRON/HEART.SYS") for v in "AB"]
        with booted(image=p) as v: eq(v.debug(), ""); has(v.run("ver"), "4.00")
@test
def ctrl_key_gives_plain_dos():
    with VM(IMG, extra=("-S",)) as v:
        v.qmp("cont"); v.wait("Epoch", 10); v.qmp("input-send-event", events=[{"type": "key", "data": {"down": True, "key": {"type": "qcode", "data": "ctrl"}}}])
        v.wait("ANACHRON M1 READY", 20); eq(v.debug(), "")
@test
def costs_little_memory():
    with agent_vm() as a:
        r = a.run("mem /program"); has(r.output.upper(), "HEART"); print("\n".join("      " + l for l in r.output.splitlines() if "HEART" in l.upper()))
def trial(kernel, good):
    with agent_vm() as a:
        a.mkdir("D:\\NEW"); [a.write("D:\\NEW\\" + f, a.read("C:\\" + f)) for f in ("IO.SYS", "MSDOS.SYS", "COMMAND.COM")]; a.write("D:\\NEW\\HEART.SYS", kernel)
        ok, why = a.trial("D:\\NEW", timeout=5); eq(ok, good); has(a.run("epoch status").output, "running B, good B" if good else "running A, good A", "confirmed" if good else "reverted")
        if not good:            # the next trial, without a kernel of its own, must not meet the broken one again
            ok, why = a.trial("C:\\"); assert ok, why
@test
def trial_boot_of_a_good_kernel(): trial((ROOT / "build/heart/HEART.SYS").read_bytes(), True)
@test
def trial_boot_undoes_a_kernel_that_hangs(): trial(b"\xeb\xfe" * 5000, False)

if __name__ == "__main__": sys.exit(main())
