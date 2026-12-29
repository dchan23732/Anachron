# Anachron

The OS that arrived in the wrong decade. Anachron starts from Microsoft's MIT-licensed MS-DOS 4.0 source and evolves it, one bootable
step at a time, towards a modern graphical system that runs only in QEMU, with an AI agent inside that helps build it.

It is an unofficial hobby project, not connected with or endorsed by Microsoft or IBM. It is early, experimental, and made for a virtual
machine: do not put it on a real computer.

## Try it

You need Linux on x86-64 with KVM, QEMU 9.2 or newer (`qemu-system-i386`), gcc and binutils, mtools and Python 3.12 or newer. No root, no network.
Developed on Arch Linux with QEMU 11.1 and Python 3.14; other versions are untested.

    ./anachron build      build DOS and the disk image (about ten seconds)
    ./anachron run        open it in a window (changes are thrown away)
    ./anachron run --keep keep changes, on your own copy of the disk (build/my-disk.img)
    ./anachron test       run the tests

Type `HELP` inside for what the shell can do.

**Without Linux, or without building:** look under Releases for a ready disk image of each milestone. It needs only QEMU, on any system; the
README inside the archive has the command.

**Your own version:** fork the repository, change what you like and run `./anachron build`. Everything it needs is in the repository, the
original 1988 compiler and assembler included. `./anachron release NAME` packs a tag or branch of yours as an archive to share.

## Choose a milestone

Every milestone is a git tag that builds and boots by itself, so you can stay on the one you like:

    git checkout M1 && ./anachron build && ./anachron run

| Tag | What it is |
|---|---|
| [`M0`](../../releases/tag/M0) | DOS 4.0 as released, repaired where the release was damaged, built from source and booting |
| [`M1`](../../releases/tag/M1) | Still DOS, with a new shell, two system slots with automatic fallback, crash reports, and it can rebuild itself from inside |
| [`M1-agent`](../../releases/tag/M1-agent) | M1 with an AI agent that lives inside the machine |
| `main` | Work in progress towards M2, the 32-bit kernel |

**What changed, and when: [CHANGELOG.md](CHANGELOG.md).** It marks every big change and the last version before it, so you can stay on that side of it.

`git checkout main` returns to the newest state. The road ahead is in [docs/PLAN.md](docs/PLAN.md).

## More

    ./anachron vm         workspaces for an agent (or you): docs/AGENT.md
    ./anachron ai         the agent inside Anachron, in a window: docs/AI.md
    ./anachron exam NAME  test how well a model works as that agent (about half an hour)
    ./anachron selfbuild  rebuild the system inside itself and compare with the Linux build
    ./anachron release TAG  pack ready-to-run images of tags, in build/release
    ./anachron save NAME, backups, verify NAME, restore NAME FOLDER     milestone backups outside the project folder

The agent needs a language model on your own computer; everything else works without one. See [docs/AI.md](docs/AI.md) for which servers fit.
Guides: [shell](docs/SHELL.md), [exit codes](docs/exit-codes.md), [journal of findings and dead ends](docs/JOURNAL.md).

## How it was made

Directed by dchan and written with AI: Claude Opus 5.6 by Anthropic, working in Claude Code, wrote nearly all of the new code, tests and
documentation. A local Qwen4 model, running as the agent inside Anachron, found and fixed its first bug there. DOS itself is the work of
people at Microsoft and IBM, and kvikdos is by pts.

## License

Anachron's own parts and DOS 4.0 are under the MIT license; `src/kvikdos`, a build tool that is not part of the OS, is under the GPL, version 2
or later. You may use, change, share and fork all of it under those terms. Details: [NOTICE.md](NOTICE.md). Pull requests: [CONTRIBUTING.md](CONTRIBUTING.md).
