# Contributing

Forks, experiments and pull requests are welcome. So are bug reports: say which milestone or commit, what you did and what you saw.

1. Fork, branch, change.
2. `./anachron build`, then `./anachron test`. Add a test for what you changed; old tests keep running.
3. Open a pull request that says what changed and why. Small ones are easier to accept. For something big, open an issue first:
   [docs/PLAN.md](docs/PLAN.md) has the direction and [docs/JOURNAL.md](docs/JOURNAL.md) the dead ends.

## License of contributions

By opening a pull request you agree that your contribution is under the license of the files it changes (MIT, or GPL 2.0 or later in
`src/kvikdos`) and confirm that you have the right to give it. You keep your copyright.

**Do not contribute, or use as a reference, leaked or proprietary source code**, such as later MS-DOS or Windows sources that were never
openly licensed. Public documentation, your own experiments and openly licensed code are fine; name the source and its license.
Do not add games, commercial software, or artwork, icons, sounds or fonts copied from other systems.

AI-assisted work is welcome: most of this project is. Say so, and test it as you would your own.

## Good to know

- DOS sources keep their CR LF line endings and old character sets. Git is told not to touch them; check that your editor does not either.
- The original 1988 tools build DOS and the guest programs. C is pre-ANSI there: K&R style, 8.3 file names.
- Builds are reproducible: the same source gives the same image, byte for byte. The kernel is built by your own GCC, so there the version matters too.
- Workspaces and models are optional. No test needs a graphics card or a model.
