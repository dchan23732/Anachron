# Changes

Newest first. **Big change** marks a point where the system works differently from there on; the version to stay on if you prefer the old way is named.
Each tag can be [downloaded ready to run](../../releases) or built: `git checkout TAG && ./anachron build`.

## In progress: M2, "New heart"

**Big change: a 32-bit kernel has the machine, and DOS is its guest** (from `m2-step2` on). To stay with DOS in charge, use `M1-agent` or `M1`.
Design and progress: [docs/M2.md](docs/M2.md).

- `m2-step3`: DOS has an interrupt controller and an A20 line of its own, made by the kernel, and restarting goes through the kernel.
  `HEART` tells whether the kernel runs, `HEART COUNT` what it has done, `HEART LOG` its messages. The agent says at start which system it is in.
- `m2-step2`: DOS, the BIOS and all programs run inside the kernel, in virtual 8086 mode. Hold Ctrl at start for DOS without it.
  RAM disks above 1 MB (`RAMDRIVE /E`) work and stay out of the kernel. Do not load `EMM386` together with the kernel.
- The agent no longer loses letters typed while it is busy.
- `m2-step1`: the kernel, Heart, is loaded at start, runs in 32-bit mode and hands the machine back. DOS is still in charge.
- ASH tries `.ASH` before `.BAT` when a name is typed without its extension.

## M1-agent (2026-12-29)

- An AI agent lives inside the machine: `./anachron ai`, [docs/AI.md](docs/AI.md). Optional; nothing else depends on it.

## M1, "Reflexes" (2026-12-29)

**Big change: a new shell and a new disk layout.** To stay with plain DOS 4.0, use `M0`.

- ASH, the new shell. `COMMAND` still starts the old one.
- Epoch, the boot loader, keeps two complete systems and goes back to the working one if a new one fails.
- Crashed programs are ended and reported. Exit codes are reliable. The system can rebuild itself from inside.
- The work disk is `D:`, the other system `E:`.

## M0, "Operating table" (2026-12-29)

- MS-DOS 4.0 built from Microsoft's source with the original tools, with the damage in the release repaired. The version closest to 1988.
