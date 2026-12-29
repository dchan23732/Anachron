# ASH, the Anachron shell

Starts by itself. `HELP` shows a summary. `COMMAND` starts the old shell; `.BAT` files always run in it, so variables they set are lost
when they end (use an `.ASH` script to set variables). A name typed without its
extension is tried as `.COM`, `.EXE`, `.ASH`, then `.BAT`.

**Keys:** Tab completes, twice lists. Up/Down walk the history, limited to entries beginning with what you typed. Esc clears. Ctrl-Left/Right move
by word, Ctrl-W deletes one, Ctrl-K cuts to the end, F3 repeats. History is kept in `D:\ASH.HIS`.

**Lines** (1023 characters at most): `a && b`, `a || b`, `a & b`, `a | b`, `<in`, `>out`, `>>add`, `2>errors`, `2>&1`. DOS programs accept 126 characters
of arguments; longer ones are refused with exit code 125, never cut.

**Values:** `%name%`, `%1`..`%9`, `%*`, `%?%` (last exit code), `%%`.

**Scripts** (`.ASH`):

    strict on
    for f in one.txt d:\src\*.asm
      if exist %f%
        echo %f%
      else if %count% gtr 10
        break
      else
        let count = count + 1
      end
    end
    while not find "done" log.txt >nul
      call wait.ash
    end
    return 3

Tests: `exist f`, `a == b`, `a != b`, `a equ|neq|lss|leq|gtr|geq b` (numbers), `not ...`, or any command (true when it returns 0).
Typed at the prompt, `if` and `for` are COMMAND.COM's.
