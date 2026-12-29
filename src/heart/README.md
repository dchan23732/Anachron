# Heart, the 32-bit kernel

Design and steps: [docs/M2.md](../../docs/M2.md). Built on Linux by `tools/heart.py` as `HEART.SYS`, a DOS device driver loaded by CONFIG.SYS.

| File | What |
|---|---|
| `stub.S` | the driver DOS sees: copies the kernel above 1 MB, switches to 32-bit and back |
| `entry.S`, `heart.ld` | kernel entry, fault entry points, memory layout |
| `main.c` | what the kernel does |
| `trap.c` | processor faults and the crash report |
| `log.c` | the log, in memory and on QEMU's debug port (E9h) |

Rules: plain C that GCC and TCC both accept, no libraries, file names that fit DOS (8.3).
