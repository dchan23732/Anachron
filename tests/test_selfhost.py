#!/usr/bin/env python3
"""The point of the project: Anachron changes, rebuilds, installs and boots itself, from the inside."""
import subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from kit import agent_vm, eq, has, main, test

@test
def rebuilds_itself_byte_for_byte():
    r = subprocess.run([sys.executable, ROOT / "tools/selfbuild.py"], capture_output=True, text=True); assert not r.returncode, r.stdout[-3000:] + r.stderr[-500:]
    print("     ", r.stdout.strip().splitlines()[-2])
@test
def edits_rebuilds_and_boots_its_own_system():
    with agent_vm() as a:
        f = "D:\\SRC\\MESSAGES\\USA-MS.MSG"; old, new = b"Bad command or file name", b"Anachron rebuilt itself!"
        eq(len(old), len(new)); t = a.read(f); assert old in t; a.write(f, t.replace(old, new))
        r = a.script("""strict on
call d:\\src\\setenv.ash
md d:\\new
for d in messages mapper boot inc bios dos cmd\\command
  cd /d d:\\src\\%d%
  if %d% == inc
    nmake -i >d:\\temp\\%d%.log
  else
    echo building %d%
    nmake >d:\\temp\\build.log
  end
end
copy d:\\src\\bios\\io.sys d:\\new >nul
copy d:\\src\\dos\\msdos.sys d:\\new >nul
copy d:\\src\\cmd\\command\\command.com d:\\new >nul
""", timeout=100)
        assert r.code == 0, r
        has(a.run("nosuch").output, "Bad command"); ok, why = a.trial("D:\\NEW"); assert ok, why
        has(a.run("epoch status").output, "running B, good B"); has(a.run("nosuch").output, "Anachron rebuilt itself!")
        a.reboot(); has(a.run("nosuch").output, "Anachron rebuilt itself!"); eq(a.run("chkdsk c:").code, 0)

if __name__ == "__main__": sys.exit(main())
