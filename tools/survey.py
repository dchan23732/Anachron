#!/usr/bin/env python3
"""Make every command fail (and succeed) inside the VM and record its true exit code in docs/exit-codes.md."""
import concurrent.futures as cf, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT / "tools"))
from agent import Agent, GuestError, LinkDown; from vm import VM
SHOULD_FAIL = r"""nosuch|cd \nodir|q:|copy nofile.x y.x|copy c:\config.sys q:\|del nofile.x|dir nofile.x|dir q:|md c:\dos|md q:\x|rd nodir|rd c:\dos|ren nofile.x y.x|ren c:\config.sys autoexec.bat|type nofile.x|type q:\x|vol q:|verify maybe|break maybe|set|date 99-99-99 <nul|chcp 999
append q:\nodir|assign q=r|attrib nofile.x|attrib +r nofile.x|backup c:\nofile.x q:|chkdsk q:|comp nofile.a nofile.b <nul|debug nofile.x <nul|diskcomp q: r:|diskcopy q: r:|exe2bin nofile.exe|fastopen q:|fc nofile.a nofile.b|fc c:\config.sys c:\autoexec.bat|find "y" nofile.x|find "zzz" c:\config.sys|format q: <nul|join q: c:\x|keyb zz|label q:x|mem /zz|mode com9:|more <nofile.x|nlsfunc nofile.x|print nofile.x <nul|recover q:|replace c:\nofile.x d:\|restore q: c:|share /zz|sort <nofile.x|subst q: c:\nodir|sys q:|tree q:|xcopy c:\nofile.x d:\|xcopy c:\dos q:\x""".replace("\n", "|").split("|")
SHOULD_PASS = r"""ver|vol c:|dir c:\|cd c:\|copy c:\config.sys d:\temp\x|del d:\temp\x|type c:\config.sys|echo hello|set A=b|path|verify|break|rem x|attrib c:\*.*|chkdsk c:|fc c:\config.sys c:\config.sys|find "FILES" c:\config.sys|mem|mem /program|more <c:\config.sys|sort <c:\config.sys|tree c:\|xcopy c:\config.sys d:\temp\|crashme exit 0|md d:\temp\q|rd d:\temp\q|ren d:\temp\readme.txt r.txt""".split("|")

def go(cmds):
    out = []
    with VM(ROOT / "build/anachron.img", agent=True) as v:
        a = Agent(v)
        for c in cmds:
            try: r = a.run(c, timeout=2)
            except GuestError as e: out.append((c, str(e), "", "")); continue
            except LinkDown as e: out.append((c, "STUCK", "", " ".join(str(e).split())[-60:])); a.reset(); continue
            out.append((c, r.code, r.how, " ".join(r.output.split())[-60:]))
    return out

def survey():
    jobs = [("fail", SHOULD_FAIL[i::5]) for i in range(5)] + [("pass", SHOULD_PASS)]
    with cf.ThreadPoolExecutor(6) as ex: res = list(ex.map(lambda j: (j[0], go(j[1])), jobs))
    return sorted((x for k, r in res if k == "fail" for x in r), key=lambda x: x[0]), [x for k, r in res if k == "pass" for x in r]

if __name__ == "__main__":
    f, p = survey()
    for c, code, how, o in f: print(f"{'ok  ' if code else 'ZERO'} {code!s:>4} {how:9} {c:34} {o}")
    print("--- should succeed")
    for c, code, how, o in p: print(f"{'BAD ' if code or how != 'exit' else 'ok  '} {code!s:>4} {how:9} {c:34} {o}")
