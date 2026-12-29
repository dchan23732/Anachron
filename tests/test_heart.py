#!/usr/bin/env python3
"""Tests for Heart, the 32-bit kernel."""
import threading, os, struct, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from kit import test, main, agent_vm, booted, has, eq, IMG
import heart, mkimage; from vm import VM
TCC = Path(os.environ.get("TCC", ROOT / "third_party/tinycc/i386-tcc")); OK = "Heart: DOS is now a guest\n"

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
def com(name):
    import subprocess
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["gcc", "-m32", "-c", "-o", f"{t}/f.o", ROOT / f"tests/{name}.S"], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0x100", "--oformat=binary", "--no-warn-rwx-segments", "-o", f"{t}/f.com", f"{t}/f.o"], check=True)
        return (Path(t) / "f.com").read_bytes()
# requested, not in service | in the handler, after its end | masked: stays away, comes later | moved to 68h | A20 on, off, on, off, on | copy
PIC = "01 01 00 01 00 00 01 01 01 00 01 00 00 01 00 00 COPIED BY BIOS"
def same_as_plain_dos(accel, name, last, reference=None):
    """reference: the accelerator for plain DOS. KVM ignores the A20 line, so there the emulated machine is the one to match."""
    got = []
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        plain = image(t); [mkimage.mt(plain, v, "mdel", "::/ANACHRON/HEART.SYS") for v in "AB"]
        for p, acc in ((plain, reference or accel), (IMG, accel)):
            with agent_vm(image=p, accel=acc) as a:
                a.write("D:\\F.COM", com(name)); r = a.run("d:\\f", 10); eq((r.code, r.how), (0, "exit")); has(r.output, last); got.append(r.output)
    eq(got[1], got[0])
@test
def processor_behaves_as_without_kernel_kvm(): same_as_plain_dos("kvm", "flags", "END")
@test
def processor_behaves_as_without_kernel_tcg(): same_as_plain_dos("tcg", "flags", "END")
@test
def interrupt_controller_and_a20_behave_kvm(): same_as_plain_dos("kvm", "pic", PIC, "tcg")
@test
def interrupt_controller_and_a20_behave_tcg(): same_as_plain_dos("tcg", "pic", PIC)
def restarts(code):
    with agent_vm() as a:
        a.write("D:\\R.COM", bytes.fromhex(code)); n = a.run("epoch status").output.split()[-1]
        try: a.run("d:\\r", 6)
        except Exception: pass
        a.hello(20); eq(int(a.run("epoch status").output.split()[-1]), int(n) + 1); has(a.vm.debug(), "Heart: restart"); eq(a.run("heart").code, 0)
@test
def restart_through_keyboard_controller(): restarts("b0fee664fa f4 ebfd".replace(" ", ""))
@test
def restart_through_port_92(): restarts("e4920c01e692faf4ebfd")
@test
def restart_through_jump_to_bios(): restarts("ea0000ffff")
@test
def restart_through_int_19(): restarts("cd19")
@test
def restart_through_ctrl_alt_del():
    with booted() as v:
        v.qmp("send-key", keys=[{"type": "qcode", "data": k} for k in ("ctrl", "alt", "delete")]); time.sleep(1); v.wait("ANACHRON M1 READY", 20); has(v.debug(), "Heart: restart", OK)
def nmi(accel):
    """A program that waits with interrupts off, HLT and all, and is woken by an NMI."""
    with agent_vm(accel=accel) as a:
        code = bytes.fromhex("ba1801b80225cd21" "b402b257cd21" "faf4" "b402b24bcd21" "cd20"); code = code.replace(b"\x18\x01", bytes([len(code) & 255, 1]), 1) + b"\xcf"
        a.write("D:\\N.COM", code)
        t = threading.Timer(0.7, lambda: a.vm.qmp("inject-nmi")); t.start(); r = a.run("d:\\n", 5); t.join(); eq(r.output.strip(), "WK"); eq(a.run("ver").code, 0)
@test
def nmi_wakes_the_guest_kvm(): nmi("kvm")
@test
def nmi_wakes_the_guest_tcg(): nmi("tcg")
@test
def heart_command_tells():
    with agent_vm() as a:
        r = a.run("heart"); eq(r.code, 0); has(r.output, "Heart is running", "14208 KB"); has(a.run("heart log").output, "DOS is now a guest"); has(a.run("heart count").output, "hardware interrupts"); eq(a.run("heart what").code, 2)
@test
def dos_really_is_a_guest():
    with agent_vm() as a:
        seen = [a.vm.qmp("human-monitor-command", **{"command-line": "info registers"}) for _ in range(20)]
        assert all("CR0=8" in s for s in seen) and any("EFL=0002" in s for s in seen) and not any("CPL=0" in s and "CS =00" not in s for s in seen), seen[0]
@test
def work_typing_and_timer_at_once():
    with agent_vm() as a:
        import threading; stop = threading.Event(); t0 = a.vm.mem(0x46C, 4)
        def keys():
            while not stop.is_set(): a.vm.qmp("send-key", keys=[{"type": "qcode", "data": "shift"}], **{"hold-time": 5}); time.sleep(0.01)
        k = threading.Thread(target=keys); k.start()
        try:
            for _ in range(3): eq(a.run("chkdsk c:").code, 0); eq(a.script("copy c:\\dos\\chkdsk.com d:\\temp\\x.com >nul\nfc /b c:\\dos\\chkdsk.com d:\\temp\\x.com >nul").code, 0)
        finally: stop.set(); k.join()
        assert a.vm.mem(0x46C, 4) != t0
def ramdisk(accel):
    """A RAM disk above 1 MB: every copy goes through the kernel, and must stay out of the kernel's own memory."""
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        p = image(t); f = Path(t) / "c"; f.write_bytes(mkimage.CONFIG.replace("FILES=40", "DEVICE=C:\\DOS\\RAMDRIVE.SYS 4096 /E\r\nFILES=40").encode())
        for v in "AB": mkimage.mt(p, v, "mcopy", "-o", f, "::/CONFIG.SYS")
        with agent_vm(image=p, accel=accel) as a:
            data = os.urandom(200000); a.write("F:\\X.BIN", data); assert a.read("F:\\X.BIN") == data
            r = a.script("copy /b f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin f:\\y.bin >nul\ncopy /b f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin+f:\\x.bin f:\\z.bin >nul\nfc /b f:\\y.bin f:\\z.bin", timeout=40); has(r.output, "no differences")
            eq(a.run("chkdsk f:").code, 0); eq(a.run("ver").code, 0); assert "guest fault" not in a.vm.debug()
def copy_com(src, dst):
    """A .COM that asks INT 15h to copy 512 words and ends with the BIOS's answer (0 = done)."""
    d = lambda x: b"\xff\xff" + (x & 0xFFFFFF).to_bytes(3, "little") + b"\x93\x00" + bytes([x >> 24])
    code = bytes.fromhex("be2001b90002b487cd15" "88e0b44ccd21"); return code.ljust(32, b"\x90") + bytes(16) + d(src) + d(dst) + bytes(16)
@test
def ramdisk_above_1mb_kvm(): ramdisk("kvm")
@test
def ramdisk_above_1mb_tcg(): ramdisk("tcg")
@test
def bios_copies_cannot_reach_the_kernel():
    with agent_vm() as a:
        k = a.vm.mem(0x110000, 4096); real = a.vm.mem(0x210000, 1024)
        a.write("D:\\C.COM", copy_com(0xF0000, 0x110000)); eq(a.run("d:\\c").code, 0)          # the guest's 110000h is behind the kernel
        eq(a.vm.mem(0x110000, 4096), k); eq(a.vm.mem(0x210000, 1024), a.vm.mem(0xF0000, 1024)); assert real != a.vm.mem(0x210000, 1024)
        for x in (0xF00000, 0xFFFFF000, 0xF10000): a.write("D:\\C.COM", copy_com(0xF0000, x)); eq(a.run("d:\\c").code, 2)
        eq(a.vm.mem(0x110000, 4096), k)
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
