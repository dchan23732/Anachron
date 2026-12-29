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

## M1: Reflexes (2026-12-29)

- **Correction to M0:** the boot loader's stack was not safe. 48 boots used 42 to 74 of its 128 bytes, depending on interrupts. It is 384 bytes now.
- Slots: DOS takes the first FAT partition as C:, so Epoch swaps systems by rewriting partition entries. The other slot is linked in as E:.
  Epoch marks a trial as started *before* starting it, so any failure falls back at the next reset. The state sector has a factory copy.
- The agent (AGENT.EXE) polls COM1. A crashed or hung program is ended from an interrupt handler; if DOS is busy, at its next DOS call.
  The host stops hangs with Ctrl-C, then NMI, which works even with interrupts off.
- QEMU's serial port stalls after its buffer is reset until the guest reads once. The agent does a dummy read.
- Ctrl-C sent to a hung program stayed in the keyboard buffer and killed the next one. The agent now clears it.
- Microsoft's NOSRVBLD reads memory it never set. It worked on Linux by luck (zeroed memory) and failed or hung in real DOS. CLEANRUN clears memory first.
- Making COMMAND /C honest broke makefiles that delete missing files; hence the DEL exception.
- With the default link options a C program holds a full 64 KB data segment. AGENT and ASH are linked with /CP:1, or MASM runs out of memory.
- Dead end: patching LOCATE.ASM (EXE2BIN). It is not used; E2BINIT.ASM is the live code.

## The agent moves in (2026-12-29)

- `AI.EXE` is an ordinary DOS program: screen, tools, approvals and the loop that decides when to go on. The relay on the host keeps the
  conversation, because the machine may crash at any moment, and because 640 KB cannot hold it.
- The guest asks and the host answers, on COM2. Requests are numbered and repeated until answered, so a lost byte or a restart does nothing twice.
- Scrolled-away lines live in the unused 28 KB of text video memory. Looking back costs no RAM.
- Results of several calls must reach the model in the order of the calls, also after a restart.
- Undo loads the checkpoint and then restarts: the program that was running belongs to a conversation that has moved on.
- QEMU's control socket serves one connection. A second one waits for ever.
- Tests use `tests/fake_model.py`; no graphics card needed.

## Choosing the models (2026-12-29)

- `./anachron exam PROFILE` gives a model four jobs through the real agent. Qwen4 Q4_K_XL (helper): chain, recall and bug passed; com was right
  by either reading of an ambiguous sentence. Flash Next (expert): chain passed; com was right but ran out of 20 minutes; bug was stopped after
  it had found the cause (step 11, the helper needed 33) and before it had changed anything; recall was not run.
- Qwen4 IQ4_XS: com, bug and recall passed, chain 4 of 5. About 35% more tokens per second, long jobs not reliably shorter. Dropped.
- First real job, done by the helper inside the machine in five and a half minutes: ASH now tries `.ASH` before `.BAT`. Twelve checks it could not see passed.
- Building ASH alone compiles `LIB` with ASH's options: works, but is not the same program. Build `LIB` first.
- Open: a COMMAND.COM started by ASH has little environment space (`SETENV.BAT` fails in it).

## Ready to share (2026-12-29)

- License files, notices and a contributor guide. The licenses are also on the disk image, `C:\ANACHRON\LICENSE.TXT`.
- A fresh clone builds the same image as the working copy, byte for byte; so do the tags M0, M1 and M1-agent, compared with their backups.
- `./anachron release TAG` packs ready-made images. They were started with the command in their README, without KVM.
