# Who owns what

| Path | License | Origin |
|---|---|---|
| `src/dos` | MIT, [src/dos-LICENSE](src/dos-LICENSE) | MS-DOS 4.0, (c) IBM and Microsoft Corporation, from [microsoft/MS-DOS](https://github.com/microsoft/MS-DOS) commit `2d04cac`, with changes made for Anachron (see the git history) |
| `src/dos/TOOLS` and the other binaries in `src/dos` | as above | The period assembler, compiler, linker and libraries, unchanged, as Microsoft published them in that repository |
| `src/kvikdos`, `tools/patches/kvikdos-anachron.patch` | GPL 2.0 or later, [src/kvikdos/COPYING](src/kvikdos/COPYING) | [pts/kvikdos](https://github.com/pts/kvikdos) by pts, changed for Anachron ([what changed](src/kvikdos/ANACHRON.md)) |
| everything else | MIT, [LICENSE](LICENSE) | written for Anachron |

kvikdos is a separate program that runs the period tools on Linux during a build. None of it is linked into Anachron or
copied to the disk image, so the image is under the MIT license. Both MIT notices are on it, in `C:\ANACHRON\LICENSE.TXT`.

The license of Anachron's own parts also covers the earlier milestones (`M0`, `M1`, `M1-agent`), which were tagged before this file existed.

**If you share a copy, fork or disk image:** keep the license files. If you share a changed kvikdos, share its source too, under the GPL.

## Names

Anachron is an independent hobby project. It is not made, endorsed or supported by Microsoft or IBM. MS-DOS, Microsoft and Windows are
trademarks of Microsoft; IBM is a trademark of IBM. They are used here only to say where the code came from. The MIT license gives no
right to their logos or artwork, and Anachron uses none.
