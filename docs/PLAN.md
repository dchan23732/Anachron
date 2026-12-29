# Anachron: Evolving DOS 4.0 (draft 3, 2026-12-29)

**Anachron** (from *anachronism*): the OS that arrived in the wrong decade. Bootloader: **Epoch**.
A web search on 2026-12-29 found no OS or software with this name; do a proper trademark check before any public release.

**Pace:** no deadline. Meticulous over fast, and every milestone gets a polish pass before the next begins.

**Goal:** start from Microsoft's MIT-licensed DOS 4.0 source and evolve it, one bootable step at a time,
into a stable, multitasking, accelerated graphical OS. QEMU is the only target machine.

**Headline goal:** an AI agent running *inside* Anachron that can help build Anachron itself, down to the kernel.

**Non-goals:** real hardware, *guaranteed* compatibility with every Win32 program, 64-bit, security certified for hostile use.

## Core idea

DOS boots first, then loads a 32-bit kernel that takes over the CPU and turns DOS into a *guest* (virtual 8086 mode).
Services then move out of DOS one at a time, until DOS is only a compatibility layer.

Windows 9x took over from DOS in a similar way. The difference: **here, DOS and applications are never trusted.**
No shared writable system memory, no 16-bit code in the kernel, no global GUI lock.

    DOS programs (V86 boxes)     Native 32-bit programs
            |                            |
       DOS personality             system-call API
            +------------+---------------+
                  32-bit kernel
        memory, scheduler, files, drivers, graphics
                         |
                 QEMU virtual hardware

## Decisions (proposed defaults)

| Topic | Default | Why |
|---|---|---|
| CPU | 32-bit x86, i686 | Virtual 8086 mode does not exist in 64-bit mode; we need it for DOS programs |
| Machine | QEMU `pc`, pinned machine version, SeaBIOS | A machine that never changes underneath us |
| DOS code | Original assembler/compiler from the source tree | Prove the baseline before changing tools |
| New code | C + NASM, cross-compiled on Linux | Fast builds, good debugging |
| Native program format | PE | Leaves the door open to a small Win32 subset later |
| Filesystem | FAT16, then FAT32 + long names | Host tools can read it throughout |
| QEMU | Stock; fork only when a specific need is proven | Far less upkeep |

## The agent inside

The model runs on the host (for example Qwen) or in the cloud; its hands live in the VM. It grows with the system:

| Stage | What the agent can do |
|---|---|
| A0 (M1) | Resident guest program on a serial port: run commands, get true exit codes, read and write files |
| A1 (M1) | Rebuild DOS *inside* the VM: the original assembler, compiler and sources all run there |
| A2 (M2-M3) | Kernel debug port: read memory, registers, logs and crash dumps; survives crashed programs |
| A3 (M4-M6) | Native agent program with its own window; edits, builds and installs a new kernel |
| A4 (M8) | Talks to a model over Anachron's own network stack |

**It will break things, so breaking things must be cheap:**

- Milestone backups live outside the project folder, read-only, and can be restored without the network (`tools/milestone.py`).
- The agent works on a disposable copy of the disk, never the only one.
- From M1 on there are two system slots. A new kernel boots once on trial; if it does not report healthy, Epoch returns to the last good one.
- A host-side watchdog can always reset the VM, whatever the guest has done to itself.
- A change is accepted only after the full test suite passes on the host, outside the agent's reach.

### Local models

Provided by the user, 2026-12-29. Not yet tested on Anachron work.

| Model | Role | Limits |
|---|---|---|
| Qwen 3.8 Flash Next IQ3_S | Specialist for problems the others are stuck on | Uses almost all the hardware; 20-40 tok/s |
| Qwen4 35B A3B UD_Q4_K_XL | Default for all work | 3 parallel requests at 256k context, or 1 at up to 1M |

- Run only one at a time, with ComfyUI closed. Batch work to limit model swaps.
- Parallel workers each need their own copy of the source tree.
- Before relying on either: 20 tool calls in a row, a small DOS .COM program, finding a planted bug, recall at long context.
- Load a model around the end of M1, not before.
- **Changed with the user, 2026-12-29, after the first exam:** Qwen4 35B is the default for all work; the user calls in Flash Next by hand for problems the others are stuck on.
- Profiles and switching: `config/models.toml`. Flash Next runs at 128K; Qwen4 at 256K with 3 requests or 1M with 1.
- Strata's plan says it ignores `--parallel 3` for the Qwen4 GGUF, though the IQ4_XS GGUF ran with 2 slots. To be settled at the first start.

## Compatibility ladder

The aim is as much old software as possible, without ever letting it weaken the kernel. Each kind of program
gets its own sealed environment. If a program can only work by breaking that rule, it goes to an emulator instead.

| Rung | Software | What it needs | Earliest | Test case |
|---|---|---|---|---|
| C1 | DOS text programs, utilities | V86 boxes, DOS 5/6-level system calls, EMS/XMS | M3 | Period editors, compilers, utilities |
| C2 | DOS-extender programs | DPMI host | M3 | DOS/4GW test programs |
| C3 | DOS games | Virtual VGA, VESA, Sound Blaster/AdLib, timer, joystick | M5 | **Descent** (needs DOS 5.0+, uses DOS/4GW) |
| C4 | Windows 3.x programs | 16-bit Windows API layer | M6 | **The Adventures of Hyperman** |
| C5 | Windows 95-era programs | Win32 subset, then DirectDraw/DirectSound/DirectInput | M7 | **Doom 95** |
| C6 | Everything else in computing history | Emulators ported as ordinary programs | M8 | CP/M, 8-bit home computers, consoles |

- DOS 4.0 is the *starting point*; it must grow to DOS 5/6-level behaviour and be able to report a chosen version per program.
- C4 and C5 are large projects of their own. Wine is the reference, and possibly a code source (LGPL; decide on that before mixing any in).
- Copy protection, unusual drivers and undocumented tricks will defeat some programs. We keep a public-style compatibility list: works / partly / no, and why.
- Games are the user's own copies. They stay out of the source repo and test images.

## Look and feel

Recognizably Windows-inspired, with our own artwork: taskbar, launcher menu, title bars and desktop icons, but no copied Microsoft logos, icons, sounds or fonts.

- **Motif:** an hourglass made of four window panes, drawn in amber and cyan phosphor glow.
- **Epoch boot sequence:** begins as 1981-style green text, passes through 16 and 256 colours, and ends in full true colour,
  so each boot replays the evolution of the PC. It must be skippable, and must show real boot progress and errors.
- **Modes:** normal, safe, DOS only, previous good kernel.
- **Themes:** the desktop can switch era: 1990 grey, 1995 classic, modern Anachron.
- Epoch grows with the project: plain text in M0, colour in M1, full graphics in M5.

## Milestones

Each one ends with a bootable image, passing tests and a git tag.

**M0. Operating table.** Build unmodified DOS 4.0 from source and boot it. Fix the known release damage
(line endings, character encoding; the small boot stack was enlarged in M1). Build the test harness: boot, type, read serial, screenshot, power off.
*Done when:* one command builds, boots, runs DIR and reports pass/fail, repeatably.

**M1. Reflexes.** Agent stages A0 and A1, two-slot trial boot, serial console, reliable exit codes, new shell (history, completion, long command lines, better batch files), crash logging, clean power-off.
*Done when:* a failing program's exit code reaches the host every time.

**M2. New heart.** 32-bit kernel loads from DOS: paging, interrupts, timer, DOS moved into V86.
`v4.0/src/MEMM` in the source tree is a useful period reference. *Hardest step; expect the most debugging.*
*Done when:* the M1 tests still pass with DOS running as a guest.

**M3. New brain.** Preemptive multitasking, isolated processes, several DOS boxes, native programs and system calls.
DOS grows to 5/6-level system calls; DPMI host (rungs C1 and C2).
*Done when:* a deliberately crashing program and a hung DOS box both die without disturbing anything else.

**M4. Bloodstream.** Native disk driver, cache and filesystem; PCI; virtio disk. DOS file calls are routed to the kernel.
*Done when:* no disk access goes through DOS or the BIOS, and files survive power-cut tests.

**M5. Eyes.** Linear framebuffer on the standard QEMU VGA: 256 colours, then true colour. Fonts, mouse, software drawing.
Virtual VGA and a basic sound driver with virtual Sound Blaster, moved up from M8 so Descent can run (rung C3). Graphical Epoch.
*Done when:* 1024x768x32 text and shapes match reference screenshots.

**M6. Face.** Window system: compositor, window manager, controls, desktop, file manager, terminal, DOS programs in windows.
*Done when:* a frozen app's window can still be moved and closed.

**M7. Muscles.** virtio-gpu, hardware cursor, faster screen updates, video modes that follow the QEMU window.
3D (virtio-gpu GL, which needs a large graphics library port) is a stretch goal. Compatibility rung C5 starts here.
*Done when:* dragging windows is smooth and measurably faster than M6.

**M8. Voice.** Full sound mixer, networking (virtio-net, ported TCP/IP stack), ported TLS library, simple network tools.
*Done when:* it downloads a file over HTTPS while two programs play sound at once.

**M9. Beyond.** Options, chosen later: wider Win32 coverage, multiple CPUs, 3D, built-in AI agent, self-hosted development tools.

## Virtual hardware growth

| Stage | Adds |
|---|---|
| M0-M1 | 486-class CPU, 16 MB RAM, IDE, VGA text, serial, debug-exit port |
| M2-M4 | i686 CPU, 64-256 MB, PCI, virtio disk |
| M5-M6 | Standard VGA linear framebuffer, tablet pointer, AC97 sound |
| M7-M8 | virtio-gpu, virtio-net |
| M9 | Multiple CPUs, GL graphics, shared memory with host, custom devices |

Every stage keeps a boot test on the older configuration until we retire it deliberately.

## How we work

- Tests come first in every milestone, and old tests keep running.
- One change, one boot, one result. Disk images are rebuilt from source and never hand-edited.
- TCG for debugging (tracing, unlimited breakpoints), KVM for speed. Both must pass.
- Decisions and dead ends are logged in the repo, so any later session can pick up the work.
- The agent gets limited actions (build, boot, screenshot, debug), not raw QEMU control.

## Risks

| Risk | Response |
|---|---|
| V86/BIOS quirks in M2 | Small steps; full tracing in TCG |
| DOS is not re-entrant, which hurts M3 | One DOS instance per box, then move services to the kernel in M4 |
| GUI scope creep | Terminal, file manager and editor only until M7; Windows layers (C4, C5) are separate tracks |
| Rare timing bugs | Stress runs; record/replay where devices allow |
| Losing interest mid-way | Every milestone is usable and showable by itself |

**Exit ramp:** M1 alone is a nicer DOS. M3 alone is a real multitasking DOS. Neither needs the later steps.

## Status

- **M0: done 2026-12-29.** See `docs/JOURNAL.md`.

- **M1: done 2026-12-29.** Agent stages A0 and A1 work. Shell: `docs/SHELL.md`. Agent guide: `docs/AGENT.md`.
- **Agent inside the machine: text version built 2026-12-29**, ahead of A3 and without changing the roadmap: `docs/AI.md`. Not yet tried with a real model.

## Settled with the user (2026-12-29)

- Compatibility: as much DOS software as possible without undermining the design; the named games can come much later.
- Look: recognizably Windows-inspired.
- Name: Anachron, confirmed.
- Every milestone is backed up before the next begins.

## Sources

- https://github.com/microsoft/MS-DOS (source and MIT license)
- https://virtuallyfun.com/2024/04/ (boot stack problem and fix)
- https://www.os2museum.com/wp/how-not-to-release-historic-source-code/ (damage in the release)
- https://github.com/tgies/MS-DOS (community build system, useful reference)
- https://github.com/pts/kvikdos (runs DOS tools on Linux)
- https://dosdays.co.uk/topics/Games/game_descent.php (Descent requirements)
- https://doomwiki.org/wiki/Doom_95 (Doom 95 background)
- https://www.myabandonware.com/game/the-adventures-of-hyperman-dr6 (Hyperman listed as Windows 3.x)
