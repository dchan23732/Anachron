#!/usr/bin/env python3
"""M1 acceptance: honest results, crash survival, safe trial boots, clean power-off, self-rebuild."""
import os, random, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import mkimage, survey
from agent import Agent, GuestError, LinkDown, crc
from kit import IMG, agent_vm, eq, has, main, test
from vm import VM

@test
def every_exit_code_reaches_the_host():
    with agent_vm() as a:
        codes = list(range(256)); random.Random(1).shuffle(codes)
        for c in codes: r = a.run(f"C:\\ANACHRON\\CRASHME.EXE exit {c}", direct=True); eq((r.code, r.how), (c, "exit"))
@test
def exit_codes_survive_command_and_batch():
    with agent_vm() as a:
        a.write("D:\\TEMP\\E.BAT", b"@echo off\r\ncrashme exit %1\r\n")
        for c in (0, 1, 2, 7, 100, 127, 128, 129, 200, 254, 255):
            eq(a.run(f"crashme exit {c}").code, c); eq(a.run(f"d:\\temp\\e {c}").code, c); eq(a.script("d:\\temp\\e %1", str(c)).code, c)
@test
def every_dos_command_reports_honestly():
    f, p = survey.survey()
    # Not failures: APPEND checks paths later; SET with no arguments; DATE is stopped while it asks again; DEBUG loops on empty input.
    odd = {"append q:\\nodir", "set", "date 99-99-99 <nul", "debug nofile.x <nul", "del nofile.x"}
    bad = [x for x in f if not x[1] and x[0] not in odd] + [x for x in p if x[1]]; assert not bad, bad
@test
def crashes_are_caught_and_logged():
    with agent_vm() as a:
        for _ in range(5):
            r = a.run("divzero"); eq((r.code, r.how), (254, "crashed")); has(r.crash, "Divide error", "Code: F7 F1")
            r = a.run("crashme opcode"); eq((r.code, r.how), (254, "crashed")); has(r.crash, "Invalid opcode", "Code: 0F 0B")
        eq(a.read("C:\\CRASH.LOG").count(b"----"), 10); eq(a.run("chkdsk c:").code, 0)
@test
def hangs_are_stopped():
    with agent_vm() as a:
        for c in ("crashme hang", "crashme hangcli", "comp nofile.a nofile.b"):
            r = a.run(c, timeout=0.7); eq(r.how, "timeout"); assert r.code, r
            eq(a.run("ver").code, 0)
        a.write("D:\\TEMP\\LOOP.BAT", b":x\r\n@ver >nul\r\n@goto x\r\n")
        eq(a.run("d:\\temp\\loop", timeout=0.7).how, "timeout"); eq(a.run("ver").code, 0)
        for t in ("while 1 == 1\nver >nul\nend", "while 1 == 1\nlet x = 1\nend", "while 1 == 1\ncrashme hang\nend"):
            eq(a.script(t, timeout=0.7).how, "timeout"); eq(a.run("ver").code, 0)
@test
def huge_output_is_shortened_with_a_notice():
    with agent_vm() as a:
        r = a.script("let n = 0\nwhile %n% lss 2600\necho line %n% ....................................................\nlet n = n + 1\nend\necho the end")
        eq(r.code, 0); has(r.output, "line 0 ", "bytes left out", "line 2599 ", "the end"); assert len(r.output) < 100000
@test
def no_memory_leaks_after_crashes():
    with agent_vm() as a:
        free = lambda: a.run("mem").output.split(" largest")[0].split()[-1]; before = free()
        for _ in range(10): a.run("divzero"); a.run("crashme opcode")
        a.run("crashme hang", timeout=0.3); eq(free(), before)
@test
def files_travel_intact():
    with agent_vm() as a:
        rnd = random.Random(2)
        for n in (0, 1, 4095, 4096, 4097, 70001):
            b = rnd.randbytes(n); a.write("D:\\TEMP\\F.BIN", b); assert a.read("D:\\TEMP\\F.BIN") == b, n
        a.write("D:\\TEMP\\F.BIN", b"short"); eq(a.read("D:\\TEMP\\F.BIN"), b"short")
        for f in (lambda: a.read("C:\\NOFILE"), lambda: a.write("Q:\\X", b""), lambda: a.cd("C:\\NODIR"), lambda: a.delete("C:\\NOFILE"), lambda: a.run("x" * 200)):
            try: f()
            except GuestError: continue
            raise AssertionError("failure was not reported")
@test
def damaged_and_repeated_requests_are_safe():
    with agent_vm() as a:
        L = a.link; good = lambda: L.reply(5)
        L.s.sendall(b"garbage\x01\x01Q\x05"); time.sleep(2.6); a.hello()
        L.post("X", b"\0echo x>>c:\\once.txt"); assert good(); L.repeat(); assert good(); L.repeat(); assert good()      # same number: done once
        eq(a.read("C:\\ONCE.TXT"), b"x\r\n")
        bad = b"QzD" + b"\x0b\0C:\\ONCE.TXT"; L.s.sendall(b"\x01" + bad + b"\0\0"); assert L.frame(0.5) is None; eq(a.read("C:\\ONCE.TXT"), b"x\r\n")
@test
def link_recovers_from_half_messages():
    with agent_vm() as a:
        rnd = random.Random(3)
        for _ in range(25):
            a.link.s.sendall(rnd.choice([b"\x01Q", b"\x01Q\x07R\xff\x0f", b"\x01", b"\x01\x01\x01\x01", rnd.randbytes(rnd.randrange(1, 60))]))
            t = time.time(); a.hello(5); assert time.time() - t < 3; eq(a.run("ver").code, 0)
@test
def power_off_is_clean():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        img = Path(t) / "d.img"; subprocess.run(["cp", "--sparse=always", IMG, img], check=True)
        with VM(img, agent=True, persist=True) as v:
            a = Agent(v); a.write("C:\\KEEP.TXT", b"kept"); assert a.poweroff(), "machine did not switch off"
        with VM(img, agent=True) as v: a = Agent(v); eq(a.read("C:\\KEEP.TXT"), b"kept"); o = a.run("chkdsk c:").output; assert "lost" not in o, o
@test
def poweroff_command_works():
    with VM(IMG) as v:
        v.wait("C:\\>", 20); v.type("poweroff\n"); v.p.wait(8)
@test
def trial_boot_good_system_is_kept():
    with agent_vm() as a:
        has(a.run("epoch status").output, "running A, good A"); ok, why = a.trial("C:\\"); assert ok, why
        has(a.run("epoch status").output, "running B, good B", "confirmed"); a.reboot(); has(a.run("epoch status").output, "running B")
        ok, why = a.trial("C:\\"); assert ok, why; has(a.run("epoch status").output, "running A, good A")
        eq(a.run("chkdsk c:").code, 0); eq(a.run("chkdsk e:").code, 0)
def broken(name, data, timeout=4):
    with agent_vm() as a:
        a.mkdir("D:\\NEW")
        for f in ("IO.SYS", "MSDOS.SYS", "COMMAND.COM"): a.write("D:\\NEW\\" + f, data if f == name else a.read("C:\\" + f))
        ok, why = a.trial("D:\\NEW", timeout=timeout); assert not ok; has(why, "did not come up")
        has(a.run("epoch status").output, "running A, good A", "reverted"); eq(a.run("ver").code, 0)
@test
def trial_boot_broken_kernel_is_undone(): broken("MSDOS.SYS", b"\xeb\xfe" * 20000)
@test
def trial_boot_broken_io_is_undone(): broken("IO.SYS", bytes(33000))
@test
def trial_boot_broken_shell_is_undone(): broken("COMMAND.COM", b"\xf4\xeb\xfd" * 9000)
@test
def trial_boot_failed_check_is_undone():
    with agent_vm() as a:
        ok, why = a.trial("C:\\", check="crashme exit 3"); assert not ok; has(why, "exit 3"); has(a.run("epoch status").output, "running A, good A", "reverted")
@test
def damaged_boot_state_is_repaired():
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as t:
        img = Path(t) / "d.img"; subprocess.run(["cp", "--sparse=always", IMG, img], check=True)
        with open(img, "r+b") as f: f.seek(512); f.write(os.urandom(512))
        with VM(img, agent=True) as v: has(Agent(v).run("epoch status").output, "running A, good A")
@test
def shift_key_offers_the_other_slot():
    with VM(IMG, agent=True, extra=("-S",)) as v:
        v.qmp("cont")
        shift = lambda down: v.qmp("input-send-event", events=[{"type": "key", "data": {"down": down, "key": {"type": "qcode", "data": "shift"}}}])
        v.wait("hold Shift", 10); shift(True); v.wait("press A or B", 3); shift(False)
        has(v.screen(), "press A or B"); v.type("b"); has(Agent(v).run("epoch status").output, "running B, good A")
@test
def workspace_checkpoint_and_rollback():
    env = dict(os.environ); w = f"test{os.getpid()}"
    def vm(*x, ok=True):
        r = subprocess.run([sys.executable, ROOT / "tools/vmctl.py", "-w", w, *x], capture_output=True, text=True, env=env, timeout=60)
        if ok: assert not r.returncode, (x, r.stdout, r.stderr)
        return r
    try:
        vm("start"); vm("save", "clean"); vm("run", "del c:\\autoexec.bat & del c:\\config.sys & echo x >d:\\src\\setenv.bat"); eq(vm("run", "crashme exit 9", ok=False).returncode, 9)
        assert "AUTOEXEC" not in vm("ls", "c:\\*.*").stdout; vm("back", "clean"); has(vm("ls", "c:\\*.*").stdout, "AUTOEXEC", "CONFIG")
        eq(vm("changes").stdout, "")
        vm("run", "echo ; new line>>d:\\src\\bios\\msload.asm"); has(vm("changes").stdout, "+++ b/src/dos/BIOS/MSLOAD.ASM", "+; new line")
        vm("stop"); vm("start"); has(vm("run", "type d:\\src\\bios\\msload.asm | find \"new line\"").stdout, "new line")
    finally: vm("stop", ok=False); vm("destroy", ok=False)

if __name__ == "__main__": sys.exit(main())
