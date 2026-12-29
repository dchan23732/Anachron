# Anachron

The OS that arrived in the wrong decade: Microsoft's MIT-licensed DOS 4.0, evolved step by step into a modern graphical
system that runs only in QEMU, with an AI agent inside that helps build it. Plan: [docs/PLAN.md](docs/PLAN.md).

    ./anachron build      build DOS and the disk image
    ./anachron run        open it in a window (changes are thrown away)
    ./anachron run --keep keep changes, on your own copy of the disk (build/my-disk.img)
    ./anachron test       run the tests
    ./anachron backups    list milestone backups

    ./anachron selfbuild  rebuild the system inside itself and compare with the Linux build
    ./anachron ai         the agent inside Anachron, in a window: see docs/AI.md
    ./anachron vm         workspaces for an agent (or you): see docs/AGENT.md

Restore a milestone into a new folder (never overwrites): `./anachron restore M0 ~/Anachron-M0`

Needs: QEMU, KVM, gcc, mtools, Python 3, gdb. No root, no network.

`src/dos` is under the MIT license (src/dos-LICENSE). `src/kvikdos` is a GPL host-side build tool, not part of the OS.
