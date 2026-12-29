# Heart, the 32-bit kernel

Design and steps: [docs/M2.md](../../docs/M2.md). Built on Linux by `tools/heart.py` as `HEART.SYS`, a DOS device driver loaded by CONFIG.SYS.

| File | What |
|---|---|
| `stub.S` | the driver DOS sees: copies the kernel above 1 MB, switches to 32-bit, and goes on as the guest |
| `entry.S`, `heart.ld` | kernel entry, fault entry points, memory layout |
| `main.c` | what the kernel does |
| `trap.c` | faults and interrupts: where they go, and the crash report |
| `vm86.c` | DOS as a guest: its interrupt flag, its interrupts, instructions done for it |
| `paging.c` | the memory map |
| `pic.c` | the interrupt controllers: the real pair, and the one DOS sees |
| `ports.c` | ports DOS may not reach directly; A20 and restart |
| `service.c` | what the kernel tells programs about itself (`HEART`) |
| `memory.c` | the BIOS calls for memory above 1 MB |
| `log.c` | the log, in memory and on QEMU's debug port (E9h) |

Rules: plain C that GCC and TCC both accept, no libraries, file names that fit DOS (8.3).
