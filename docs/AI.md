# The agent inside Anachron

    ./anachron ai                         open the workspace "main" with the agent in it
    ./anachron ai -w two --model helper   another workspace, another model
    ./anachron ai --task @job.txt --headless --load     no window, ends when done; may start the model by itself

Type what you want done. It works on the machine it runs in: edits `D:\SRC`, builds with the original tools, installs the result in the spare slot and
restarts on it. The conversation survives crashes and restarts.

| Command | Effect |
|---|---|
| `/model`, `/model helper`, `/model off` | show, start or switch, stop the model |
| `/undo` | machine and conversation as before the last request (ten steps back at most) |
| `/new`, `/compact` | new conversation; shorten this one by a summary (happens by itself at 80%) |
| `/ask on` | confirm every step |
| `/send FILE` | send a text file as the request |
| `/shell`, `/quit` | a command prompt; leave the agent |

Esc stops the model, Ctrl-C the program it started. PgUp looks back. The full transcript is in `build/work/NAME/ai.log`.

## Models

Only one model runs at a time. `config/models.toml` names the profiles, each a saved Strata preset; add a section to add a model. The agent may ask to
switch (`use_model`); you confirm, unless `switch = "auto"`. A switch is refused while another workspace is using the model or ComfyUI is running.
The relay talks to an OpenAI-style server (`/v1/chat/completions`, with tool calls). It recognises the running model by `GET /health`, which must
report `model` and `max_context` as Strata does; with another server you need a small adapter for that, and your own `start` and `stop` commands.
`./anachron exam NAME` tests a profile on four jobs. The standing instructions for the agent are in `config/ai-prompt.md`.

## When things go wrong

| What happens | What the relay does |
|---|---|
| a program runs past its time | Ctrl-C, then NMI; the agent is told |
| the machine hangs | reset; the agent goes on and is told why |
| a new system does not start | reset, Epoch returns to the old one; the agent is told |
| the machine no longer starts at all | disk back to the checkpoint before the request |

Nothing the agent does reaches the project by itself. To take over its source changes: `/quit`, close the window, then
`./anachron vm -w NAME start` and `./anachron vm -w NAME changes > my.patch`. A workspace keeps the system it was created with; for a newer build,
save its changes, then `./anachron vm -w NAME destroy`.

## Parts

`src/anachron/AI`: AI.C (link, loop, commands), SCREEN.C, TOOLS.C. `tools/ai.py`: the relay. `tests/test_ai.py`: the tests.
