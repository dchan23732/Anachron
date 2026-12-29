# Exit codes in original DOS 4.0 (measured 2026-12-29)

Each command was made to fail inside the VM. This is the baseline M1 has to improve on.

| Command | Failure | Exit code |
|---|---|---|
| XCOPY | source file missing | **0 (wrong)** |
| FIND | file missing | **0 (wrong)** |
| CHKDSK | invalid drive | **0 (wrong)** |
| (unknown command) | "Bad command or file name" | **0 (wrong)** |
| REPLACE | source file missing | 2 or 3 |
| ATTRIB | file missing | 1 |
| FC | file missing | 1 |
| DISKCOMP | invalid drive | 1 |
| COMP, RESTORE | prompt for input instead of failing | not measured |
