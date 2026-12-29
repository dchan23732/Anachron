# Exit codes

Every command below was made to fail (or succeed) inside the VM by `tools/survey.py`; the M1 tests repeat this.

Changed from original DOS 4.0: COMMAND /C always returned 0. Unknown commands, failed built-ins, XCOPY, FIND, CHKDSK, FORMAT, SYS, RECOVER and
EXE2BIN reported success when they failed. MEM and ATTRIB reported random codes when they succeeded.

Deliberate: deleting a file that is not there is not a failure (makefiles rely on it). A built-in that succeeds leaves ERRORLEVEL alone, as always.
FIND returns 0 found, 1 not found, 2 cannot read. `date` and `debug` below were stopped by the host while waiting for input.

| Command | Exit code | Ended by |
|---|---|---|
| `append q:\nodir` | 0 | exit |
| `assign q=r` | 10 | exit |
| `attrib +r nofile.x` | 1 | exit |
| `attrib nofile.x` | 1 | exit |
| `backup c:\nofile.x q:` | 4 | exit |
| `break maybe` | 1 | exit |
| `cd \nodir` | 1 | exit |
| `chcp 999` | 1 | exit |
| `chkdsk q:` | 255 | exit |
| `comp nofile.a nofile.b <nul` | 1 | timeout |
| `copy c:\config.sys q:\` | 1 | exit |
| `copy nofile.x y.x` | 1 | exit |
| `date 99-99-99 <nul` | 0 | timeout |
| `debug nofile.x <nul` | STUCK | - |
| `del nofile.x` | 0 | exit |
| `dir nofile.x` | 1 | exit |
| `dir q:` | 1 | exit |
| `diskcomp q: r:` | 1 | exit |
| `diskcopy q: r:` | 1 | exit |
| `exe2bin nofile.exe` | 1 | exit |
| `fastopen q:` | 1 | exit |
| `fc c:\config.sys c:\autoexec.bat` | 1 | exit |
| `fc nofile.a nofile.b` | 1 | exit |
| `find "y" nofile.x` | 2 | exit |
| `find "zzz" c:\config.sys` | 1 | exit |
| `format q: <nul` | 4 | exit |
| `join q: c:\x` | 1 | exit |
| `keyb zz` | 1 | exit |
| `label q:x` | 1 | exit |
| `md c:\dos` | 1 | exit |
| `md q:\x` | 1 | exit |
| `mem /zz` | 1 | exit |
| `mode com9:` | 1 | exit |
| `more <nofile.x` | 1 | exit |
| `nlsfunc nofile.x` | 2 | exit |
| `nosuch` | 127 | exit |
| `print nofile.x <nul` | 255 | timeout |
| `q:` | 1 | exit |
| `rd c:\dos` | 1 | exit |
| `rd nodir` | 1 | exit |
| `recover q:` | 255 | exit |
| `ren c:\config.sys autoexec.bat` | 1 | exit |
| `ren nofile.x y.x` | 1 | exit |
| `replace c:\nofile.x d:\` | 2 | exit |
| `restore q: c:` | 4 | exit |
| `set` | 0 | exit |
| `share /zz` | 255 | exit |
| `sort <nofile.x` | 1 | exit |
| `subst q: c:\nodir` | 1 | exit |
| `sys q:` | 1 | exit |
| `tree q:` | 1 | exit |
| `type nofile.x` | 1 | exit |
| `type q:\x` | 1 | exit |
| `verify maybe` | 1 | exit |
| `vol q:` | 1 | exit |
| `xcopy c:\dos q:\x` | 4 | exit |
| `xcopy c:\nofile.x d:\` | 1 | exit |
| `ver` | 0 | exit |
| `vol c:` | 0 | exit |
| `dir c:\` | 0 | exit |
| `cd c:\` | 0 | exit |
| `copy c:\config.sys d:\temp\x` | 0 | exit |
| `del d:\temp\x` | 0 | exit |
| `type c:\config.sys` | 0 | exit |
| `echo hello` | 0 | exit |
| `set A=b` | 0 | exit |
| `path` | 0 | exit |
| `verify` | 0 | exit |
| `break` | 0 | exit |
| `rem x` | 0 | exit |
| `attrib c:\*.*` | 0 | exit |
| `chkdsk c:` | 0 | exit |
| `fc c:\config.sys c:\config.sys` | 0 | exit |
| `find "FILES" c:\config.sys` | 0 | exit |
| `mem` | 0 | exit |
| `mem /program` | 0 | exit |
| `more <c:\config.sys` | 0 | exit |
| `sort <c:\config.sys` | 0 | exit |
| `tree c:\` | 0 | exit |
| `xcopy c:\config.sys d:\temp\` | 0 | exit |
| `crashme exit 0` | 0 | exit |
| `md d:\temp\q` | 0 | exit |
| `rd d:\temp\q` | 0 | exit |
| `ren d:\temp\readme.txt r.txt` | 0 | exit |
