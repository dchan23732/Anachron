# Journal

Decisions and dead ends, newest last.

## M0: Operating table (2026-12-29)

- Source: microsoft/MS-DOS commit 2d04cacc5322951f187bb17e017c12920ac8ebe2, directory v4.0/src, stored in src/dos.
- Built with the original 1980s MASM, C 5.1 and LINK, run on Linux through a patched kvikdos. `tools/dosmake.py` reads the
  original makefiles. Clean builds are byte-for-byte reproducible, serial or parallel.
- kvikdos could not run the C compiler: it needed nested programs, handle duplication, raw environments, and a path bug fixed.
- Release damage: see release-damage.md. No line of code had to change for the parts we use.
- SELECT (original installer) is skipped: we never use it, its text is damaged, and its COMPRESS step hits an unsupported call.
- Images are made with mtools, the original FDISK master boot record and the original boot sector. IO.SYS must be the *first*
  directory entry, so the volume label is written last. (Dead end: letting mformat write the label gave "Non-System disk".)
- The widely reported "boot stack too small" bug does not bite on QEMU's SeaBIOS: about 41 of 128 bytes are used. Not patched.
  The test `boot_stack_has_margin` fails if use ever passes half.
- Volumes over 32 MB need SHARE, loaded with INSTALL= in CONFIG.SYS.
