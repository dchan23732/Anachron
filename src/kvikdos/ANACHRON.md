kvikdos by pts, GPL-2.0-or-later, from https://github.com/pts/kvikdos commit a1c84a0d24f24b4699ef8c0336d24a8a2127f053.
A host-side build tool only: it is not part of Anachron itself. Changes (see tools/patches/kvikdos-anachron.patch):
nested program execution, --cwd, exit code of child (AH=4Dh), force-duplicate handle (AH=46h), raw environment
passthrough to children, and a fix for a character lost after each backslash in absolute paths.
