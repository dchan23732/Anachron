# Damage in Microsoft's DOS 4.0 release, and what we did

The release passed through a UTF-8 conversion that replaced many CP437 characters with U+FFFD (3 bytes), which breaks
MASM's line-length limit. Line endings were also changed to LF; `tools/dosmake.py` restores CR/LF when staging.

- **Restored:** box-border strings. The surviving `C4 BF` pair and the "8 log border characters" comment identify the original.
- **Replaced with `#`:** everything else. Mostly comments. Exceptions, all in SELECT (the original installer, which Anachron
  does not use): box art in USA.INF, a pointer glyph in SCROLL.ASM, and accepted-character ranges in INPUT.ASM.
  Those originals are unknown, so SELECT should be treated as cosmetically damaged and untested.

| File | Borders restored | Replaced with # |
|---|---|---|
| DEV/DISPLAY/INT10COM.INC | 0 | 36 |
| MAPPER/GETMSG.ASM | 0 | 66 |
| SELECT/COLORS.ASM | 0 | 24 |
| SELECT/DATA.MAC | 3 | 0 |
| SELECT/INPUT.ASM | 0 | 7 |
| SELECT/PANELS.ASM | 103 | 0 |
| SELECT/ROUTINES.ASM | 0 | 2 |
| SELECT/SCROLL.ASM | 0 | 1 |
| SELECT/SELECT0.ASM | 0 | 6 |
| SELECT/SELECT1.ASM | 0 | 156 |
| SELECT/SELECT2.ASM | 0 | 878 |
| SELECT/SELECT2A.ASM | 0 | 240 |
| SELECT/SELECT3.ASM | 0 | 318 |
| SELECT/SELECT4.ASM | 0 | 474 |
| SELECT/SELECT5.ASM | 0 | 484 |
| SELECT/SELECT5A.ASM | 0 | 84 |
| SELECT/SELECT6.ASM | 0 | 1 |
| SELECT/SELECT7.ASM | 0 | 1 |
| SELECT/SELECT9.ASM | 0 | 6 |
| SELECT/USA.INF | 0 | 1033 |
