# Working inside Anachron: guide for an agent

You work in a **workspace**: a private virtual machine that keeps running between commands. Nothing you do in it can
change the project's files or its backups. Break things freely; checkpoint first.

    ./anachron vm start                      create or start the workspace "main" (-w NAME for another)
    ./anachron vm run 'dir c:\'              run a command line; the exit code is the guest's own
    ./anachron vm script fix.ash             run a script (- for standard input); see SHELL.md
    ./anachron vm put file.c 'd:\src\x.c'    copy in; `get` copies out; `ls` lists
    ./anachron vm save before-edit           checkpoint memory, disk and running programs (0.2 s)
    ./anachron vm back before-edit           undo everything since (0.1 s)
    ./anachron vm trial 'd:\new'             boot new system files once; undone unless they work
    ./anachron vm changes > my.patch         your source edits as a patch for the host
    ./anachron vm screen | reset | stop      look, press reset, switch off

One request runs at a time per workspace. Parallel workers: one workspace each, each has its own source tree.

## Drives

| Drive | Contents |
|---|---|
| C: | the running system |
| D: | shared work disk; full sources and the original tools in `D:\SRC` |
| E: | the other system slot |

## Results

| Exit code | Meaning |
|---|---|
| 0 | success |
| 99 | `vm` itself had trouble: read stderr, then try `reset` or `back` |
| 125, 126, 127 | arguments too long, could not start, no such command |
| 130 | Ctrl-C |
| 253 | stopped after the time limit (`-t SECONDS`, default 60) |
| 254 | crashed; registers and code bytes are printed and kept in `C:\CRASH.LOG` |

Do not trust a build because it printed nothing alarming; check its exit code. Start scripts with `strict on`.

## Changing the system

1. `save` a checkpoint.
2. Edit under `D:\SRC`. DOS sources use CR/LF line endings and 8.3 names.
3. Rebuild: `call d:\src\setenv.ash`, `cd /d d:\src\dos`, `nmake`. A fresh tree needs `messages mapper boot inc bios dos`
   once, in that order, before anything in `cmd` (`inc` needs `nmake -i`). `tests/test_selfhost.py` shows the whole loop.
4. Put `IO.SYS`, `MSDOS.SYS` and `COMMAND.COM` in one directory and run `vm trial` on it.
5. `vm changes` gives the patch. A person or the host applies it to the project and runs `./anachron test`. Only that makes it real.

## Limits

- Programs see 640 KB. Memory at 0 (null pointers) is writable, and there is no protection: a bad program can still corrupt DOS. When results
  look strange, go `back` rather than debugging a damaged machine.
- A crash inside DOS itself, or a program that turns off everything, ends in "not answering": `reset` or `back`.
- Programs that read an empty input forever (for example `debug <nul`) can need a `reset`.

This guide is for an agent that works from the host. The agent that lives in the machine is described in AI.md.
