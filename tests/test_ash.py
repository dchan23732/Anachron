#!/usr/bin/env python3
"""Tests for the Anachron shell: scripts through the agent, editing through the real keyboard."""
import sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
from kit import test, main, agent_vm, booted, has, eq

def sh(a, text, args="", **kw): return a.script(text, args, **kw)
def key(v, *k): v.qmp("send-key", keys=[{"type": "qcode", "data": x} for x in k]); time.sleep(0.06)

@test
def chains_and_exit_codes():
    with agent_vm() as a:
        eq(sh(a, "crashme exit 0 && echo yes || echo no").output, "yes\n")
        eq(sh(a, "crashme exit 3 && echo yes || echo no %?%").output, "no 3\n")
        eq(sh(a, "crashme exit 3 & echo after %?%").output, "after 3\n")
        eq(sh(a, "crashme exit 9").code, 9)
        r = sh(a, "nosuchthing"); eq(r.code, 127); has(r.output, "command not found")
        eq(sh(a, "crashme exit 5\nreturn 42").code, 42)
        eq(sh(a, 'echo "a && b" | find "&&"').output, '"a && b"\n')
@test
def names_without_extension():
    """Programs first, then ASH's own scripts, then old batch files."""
    with agent_vm() as a:
        a.write("D:\\TEMP\\N.ASH", b"echo ash %1\r\n"); a.write("D:\\TEMP\\N.BAT", b"@echo bat %1\r\n"); a.write("D:\\TEMP\\B.BAT", b"@echo bat %1\r\n")
        a.write("D:\\TEMP\\P.COM", bytes.fromhex("b8074ccd21")); a.write("D:\\TEMP\\P.ASH", b"echo wrong\r\n")
        for c in ("d:\\temp\\n", "call d:\\temp\\n", "d:\\temp\\n.ash", "path d:\\temp;c:\\dos\nn"): eq(sh(a, c + " hi").output, "ash hi\n")
        for c in ("d:\\temp\\n.bat", "d:\\temp\\b"): has(sh(a, c + " hi").output, "bat hi")
        eq(sh(a, "d:\\temp\\p").code, 7)
        has(sh(a, "call d:\\src\\setenv\nset").output, "INCLUDE=")
@test
def pipes_and_redirection():
    with agent_vm() as a:
        eq(sh(a, "echo zebra>d:\\temp\\z\necho apple>>d:\\temp\\z\nsort <d:\\temp\\z | find \"e\" | sort /r").output, "zebra\napple\n")
        eq(sh(a, "nosuch 2>d:\\temp\\e\necho [%?%]\ntype d:\\temp\\e").output, "[127]\nnosuch: command not found\n")
        eq(sh(a, "nosuch >d:\\temp\\e 2>&1\ntype d:\\temp\\e").output, "nosuch: command not found\n")
        eq(sh(a, "crashme exit 1 | crashme exit 4").code, 4)
        r = sh(a, "type <q:\\nofile"); assert r.code, r
        assert not [e for e in a.list("D:\\TEMP\\ASH*.TMP")], "pipe files left behind"
@test
def if_else_while_for():
    with agent_vm() as a:
        eq(sh(a, """if 1 == 2
  echo wrong
else if exist c:\\config.sys
  echo second
  if not exist c:\\nofile
    echo nested
  end
else
  echo wrong
end""").output, "second\nnested\n")
        eq(sh(a, "let n = 0\nwhile %n% lss 5\n let n = n + 1\n if %n% equ 2\n  continue\n end\n if %n% equ 4\n  break\n end\n echo n=%n%\nend\necho done").output, "n=1\nn=3\ndone\n")
        eq(sh(a, "for f in one c:\\*.sys two\necho %f%\nend").output, "one\nc:\\CONFIG.SYS\ntwo\n")
        eq(sh(a, "if crashme exit 0\necho ran\nend\nif crashme exit 1\necho no\nelse\necho else\nend").output, "ran\nelse\n")
        r = sh(a, "if 1 == 1\necho x"); assert r.code; has(r.output, "no END")
@test
def variables_and_arithmetic():
    with agent_vm() as a:
        eq(sh(a, "set A=hello world\necho [%a%] [%nosuch%] 100%% %0 done").output.split("] ", 1)[0], "[hello world")
        eq(sh(a, "let x = (2 + 3) * 4 - 100 / 7\nlet y = 17 \\ 5\nlet z = -x + 1\necho %x% %y% %z%").output, "6 2 -5\n")
        r = sh(a, "let x = 1 / 0"); assert r.code; has(r.output, "division by zero")
        eq(sh(a, "echo %1-%2-%3-%*\nshift\necho %1", 'a "b c" d').output, 'a-"b c"-d-a "b c" d\n"b c"\n')
        eq(sh(a, "set A=passed on\ncommand /c echo %a%").output, "passed on\n")
@test
def long_lines():
    with agent_vm() as a:
        w = "x" * 300
        eq(sh(a, f"set V={w}\necho %v%%v%").output, w * 2 + "\n")
        eq(sh(a, " && ".join(f"echo part{i:02}" for i in range(50))).output, "".join(f"part{i:02}\n" for i in range(50)))
        r = sh(a, "mem " + w); eq(r.code, 125); has(r.output, "too long")
        r = sh(a, f"set V={w}\necho %v%%v%%v%%v%"); assert r.code; has(r.output, "too long")
@test
def strict_scripts_stop():
    with agent_vm() as a:
        r = sh(a, "strict on\necho one\ncrashme exit 7\necho never"); eq(r.code, 7); has(r.output, "one", "line 3", "exit code 7"); assert "never" not in r.output
        r = sh(a, "strict on\nif crashme exit 7\nend\necho reached"); has(r.output, "reached")
@test
def scripts_call_scripts():
    with agent_vm() as a:
        a.write("D:\\TEMP\\IN.ASH", b"echo in %1\r\nset FROMIN=yes\r\nreturn 6\r\n")
        eq(sh(a, "d:\\temp\\in hello\necho %?% %fromin% %1", "outer").output, "in hello\n6 yes outer\n")
        a.write("D:\\TEMP\\B.BAT", b"@echo off\r\necho bat %1\r\ncrashme exit 8\r\n")
        eq(sh(a, "d:\\temp\\b hi\necho %?%").output, "bat hi\n8\n")
        a.write("D:\\TEMP\\R.ASH", b"d:\\temp\\r\r\n"); r = sh(a, "d:\\temp\\r"); assert r.code; has(r.output, "nested too deeply")
@test
def classic_commands_work():
    with agent_vm() as a:
        eq(sh(a, "cd\\dos\ncd\ncd..\ncd\nd:\ncd\nc:").output, "C:\\DOS\nC:\\\nD:\\\n")
        has(sh(a, "dir/w c:\\").output, "CONFIG", "free")
        eq(sh(a, "copy/b c:\\config.sys d:\\temp\\c >nul && fc c:\\config.sys d:\\temp\\c >nul && echo same").output, "same\n")
        r = sh(a, "cd \\nodir"); eq(r.code, 1)
        eq(sh(a, "echo.\necho off\necho /slash").output, "\n/slash\n")
        has(sh(a, "which mem\nwhich cd\nset").output, "C:\\DOS\\MEM.EXE", "cd is built in", "COMSPEC=")
@test
def crash_is_reported_and_shell_survives():
    with agent_vm() as a:
        r = sh(a, "divzero\necho code %?%\ncrashme opcode\necho code %?%"); has(r.output, "Divide error", "code 254", "Invalid opcode", "CRASH.LOG")
        eq(r.output.count("code 254"), 2)
@test
def editing_keys():
    with booted() as v:
        v.type("cls\n"); time.sleep(0.3)
        v.type("echo held"); key(v, "left"); key(v, "left"); key(v, "left"); key(v, "delete"); v.type("ELLO wor"); key(v, "end"); key(v, "backspace"); key(v, "home"); key(v, "end"); v.type("!\n")
        has(v.wait("\nhELLO worl!"), "C:\\>echo hELLO worl!")
        v.type("garbage"); key(v, "esc"); v.type("echo clean\n"); has(v.wait("\nclean"), "C:\\>echo clean\nclean")
@test
def history_keys():
    with booted() as v:
        v.type("echo first\necho second\nver\n"); time.sleep(0.3); v.type("cls\n"); time.sleep(0.3)
        v.type("echo"); key(v, "up"); key(v, "up"); key(v, "ret"); has(v.wait("\nfirst"), "C:\\>echo first\nfirst")
        key(v, "up"); key(v, "up"); key(v, "up"); key(v, "down"); time.sleep(0.2); assert v.screen().endswith("C:\\>cls"), v.screen()
        key(v, "esc"); v.type("history\n"); has(v.wait("1  "), "echo first", "echo second", "ver")
@test
def tab_completion():
    with booted() as v:
        v.type("cls\n"); time.sleep(0.2)
        v.type("type c:\\conf\t"); has(v.wait("config.sys"), "C:\\>type c:\\config.sys"); key(v, "esc")
        v.type("dir c:\\ana\t"); has(v.wait("anachron\\"), "dir c:\\anachron\\"); v.type("ep\t"); has(v.wait("epoch.exe"), "dir c:\\anachron\\epoch.exe"); key(v, "esc")
        v.type("histo\t"); has(v.wait("C:\\>history"), "C:\\>history"); key(v, "esc")
        v.type("disk\t"); v.type("\t\t"); s = v.wait("diskcopy"); has(s, "diskcomp", "diskcopy"); assert s.endswith("C:\\>diskco"), s
@test
def editing_a_line_longer_than_the_screen():
    with booted() as v:
        v.type("cls\n"); time.sleep(0.2)
        for i in range(24): v.type("ver\n" if i < 9 else "\n")
        t = "".join(f"{i:03}." for i in range(60)); v.type("echo " + t); time.sleep(0.4)
        s = v.screen().replace("\n", ""); has(s, "echo " + t)
        key(v, "home"); 
        for _ in range(5): key(v, "delete")
        v.type("echo X"); key(v, "end"); v.type("Y\n"); time.sleep(0.4)
        eq(v.screen().replace("\n", "").count("X" + t + "Y"), 2)
@test
def ctrl_c_stops_a_program_at_the_prompt():
    with booted() as v:
        v.type("sort\n"); time.sleep(0.4); key(v, "ctrl", "c"); time.sleep(0.4); v.type("echo code %?%\n"); has(v.wait("code 1"), "code 130")

if __name__ == "__main__": sys.exit(main())
