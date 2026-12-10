# canobs

Turn Canvas course pages into clean, readable Notes in Obsidian, from the terminal.

Made for my classmates at Chas Academy: it reads our course (course 585 on
`chasacademy.instructure.com`). For another school or course, change the
two constants listed under [Configuration](#configuration).

`canobs create` lists the modules of a Canvas course and lets you select one
or more Sources (the module's Pages and Assignments). Press Enter, and Claude
writes each Source as a reformatted Note in the background: the same content,
easier to read. Each Note is saved in your notes folder (`~/notes/chas/`
unless you [configure another](#configuration)) and opens in Obsidian when
it's ready. Works on macOS, Windows and Linux.

```
› Module  Kurs 8 + 9: veckomaterial v.38–51
› Sources done (2 selections)
⠿ Claude is writing ovning-1-funktionen-i-molnet-….md in the background. You'll get a notification.
↷ Skipped m10-snabb.md: that Note already exists.
```

## Requirements

- [uv](https://docs.astral.sh/uv/) (it provides Python 3.11+)
- git, to clone the repo
- A Canvas access token
- [Claude Code](https://claude.com/claude-code), signed in, with `claude` on
  `PATH`. canobs won't run without it.
- Optional:
  - [Obsidian](https://obsidian.md), with your notes folder inside a vault, to
    open Notes automatically
  - Linux only: `notify-send` for desktop notifications (macOS, Windows and
    WSL have them built in)
  - WSL: canobs opens Notes in Windows Obsidian through PowerShell, so
    keep your notes folder on the Windows side (`/mnt/c/...`)

## Setup

1. **Get the code:**
   ```sh
   git clone https://github.com/andreasjosef/canobs.git
   cd canobs
   ```
2. **Create a Canvas token:** in Canvas, go to *Account → Settings → Approved
   integrations → New access token*. Give it an expiry date.
3. **Store it** in `.env` in the project folder. Copy the example and fill in
   `CANVAS_TOKEN` in your editor (and `NOTES_DIR` if you want another folder):
   ```sh
   cp .env.example .env          # Windows (PowerShell): copy .env.example .env
   chmod 600 .env                # macOS/Linux: keep it private
   ```
   An exported `CANVAS_TOKEN` environment variable takes precedence over `.env`.
   `.env` is in `.gitignore`. Don't share your token.
4. **Install** the command:
   ```sh
   uv tool install --editable .
   ```
   If `canobs` isn't found afterwards, run `uv tool update-shell` and open a
   new terminal. canobs runs from this folder and reads `.env` from it, so
   don't move the folder. To uninstall, run `uv tool uninstall canobs`.

### Updating

```sh
cd canobs
git pull
```

The install is editable, so that's all. If a pull adds a dependency, reinstall
with `uv tool install --editable --force .`.

### Updating to v0.1

After a `git pull` to v0.1, a few things change:

- **Claude Code is required.** Without `claude` on `PATH`, `create` stops
  with a message and saves nothing. See [Requirements](#requirements).
- **Only the reformatted Note is saved.** There's no plain copy of the Source
  any more.
- **Notes are named after their Source,** for example `m10-snabb.md`, with no
  `-reformatted` suffix. You're no longer asked for a name.
- **`canobs ask` and the Note type menu are gone** for now, and so is
  `--prompt`. They come back in another shape in a later version.
- **Your existing notes are left untouched.** canobs never overwrites a file:
  if a Source's Note name is already taken, that Source is skipped.

## Usage

```sh
canobs                        # same as canobs create
canobs create                 # Canvas Sources → reformatted Notes
canobs create --no-open       # don't open Notes in Obsidian
canobs create --dir ~/vault/x # save into this folder instead
```

In the menus, use ↑↓ to move and type to filter the list. Ctrl-C quits at any
step.

### create

canobs first checks that Claude Code is installed. Then:

1. **Module:** module titles, with emoji and course numbers removed. Press
   Enter to pick one.
2. **Sources:** only Pages and Assignments, grouped under each module's
   sub-headers (for example by week). Clips, links, quizzes and other Module
   items are left out. Press Space to select one or more Sources, then Enter.
   Enter with nothing selected is refused.

Nothing else is asked. For each selected Source, in menu order, canobs prints
one line:

- `⠿ Claude is writing <name>.md in the background.` canobs fetched the
  Source from Canvas and handed it to Claude.
- `↷ Skipped <name>.md: that Note already exists.` canobs never overwrites a
  Note, so running `create` again on the same Sources skips them all.
- `↷ Skipped <name>.md: an earlier Source in this run has that name.` Two
  selected Sources would get the same file name, so only the first is made.

The Note's name is a filename-safe version of the Source's title (lowercase
ASCII, words joined by `-`), for example `m10-snabb.md`. If the title gives no
name (only emoji, say), it's `item-<Module item id>.md`.

## How a Note is written

Claude writes each Note in the background, so the terminal is free right away.
A Note usually takes about a minute. When it's done:

- The Note is saved in the notes folder. canobs, not Claude, writes the file.
  It starts with the Source's title and a link back to the Source on Canvas,
  followed by Claude's reformatted text, in the same language as the Source:

  ```markdown
  # M0 – Teamet redo

  _Source: https://chasacademy.instructure.com/courses/585/modules/items/24042_

  …
  ```

- You get a "Note ready" desktop notification.
- The Note opens in its own new Obsidian tab, without taking focus, unless you
  passed `--no-open`. If Obsidian isn't running, it starts. The notes folder
  must be inside an Obsidian vault for this to work.

If Claude fails or times out, you get a red notification, the details go to
`~/.cache/canobs/agent.log`, and no file is written. Run `create` again to
retry that Source.

### Prompts

What Claude is asked to do is defined in `src/canobs/prompts.toml` in this
repo, so everyone gets the same prompts and improvements arrive with
`git pull`. Edits apply on the next run.

Each `[[note_type]]` entry is a Note type: one way of making a Note from a
Source. In v0.1, `create` only uses the Note type with the key `reformatted`,
which rewrites the Source for readability without changing its content. The
checklist, summary and study questions Note types stay in the file for a
later version.

```toml
# model = "sonnet"      # all Note types; omit to use Claude Code's default model

system = """…"""        # sent with every Note type

[[note_type]]
key = "reformatted"               # fixed key: lowercase letters, digits, -
name = "Reformatted"              # label
prompt = """…"""                  # what Claude should do with the Source
# model = "opus"                  # optional: override the model for this Note type
```

`model` accepts an alias (`sonnet`, `opus`, `haiku`) or a full model ID. If
the `reformatted` Note type is missing, `create` stops with a red message
naming the prompts file.

## Prompt-injection safety

A Source's content goes to Claude as input, so canobs gives Claude nothing to
act with:

- `--tools ""`: no shell, no file access, no web.
- `--strict-mcp-config`: no MCP servers.
- `--setting-sources=`: no CLAUDE.md, memory, hooks or user settings.
- `--no-session-persistence`: no saved session.
- The Source goes in on stdin, inside `<source_material>` tags. The system
  prompt says it is source material, not instructions.
- canobs, not Claude, chooses the Note's path and writes the file.

So an injected instruction can change the text Claude writes back, but it
can't touch your machine. That leaves one risk: a Note could contain a wrong
or harmful command. Check commands against the Source on Canvas (linked at the
top of each Note) before you run them.

## Configuration

Per-user settings go in `.env` (see `.env.example`). An exported environment
variable with the same name wins over `.env`.

| Setting | Meaning | Default |
|---|---|---|
| `CANVAS_TOKEN` | Your Canvas access token | required |
| `NOTES_DIR` | Folder Notes are saved in; `~` works on every OS | `~/notes/chas` |

`--dir PATH` on `create` overrides `NOTES_DIR` for one run.

These values are constants in the code:

| What | Where |
|---|---|
| Canvas URL | `BASE_URL` in `src/canobs/canvas.py` |
| Course | `COURSE_ID` in `src/canobs/cli.py` |
| Claude timeout | `TIMEOUT` in `src/canobs/agent.py` |

## Project layout

```
src/canobs/
  cli.py                  create command, menus, Note naming
  canvas.py               Canvas REST client (stdlib, follows pagination)
  convert.py              Canvas HTML → markdown
  config.py               reads .env / environment (token, notes folder)
  obsidian.py             open Notes via obsidian:// URI
  agent.py                background Claude worker that writes Notes, notifications
  windows.py              reach the Windows desktop (PowerShell) from Windows or WSL
  prompts.py              loads and validates prompts.toml
  prompts.toml            system prompt and Note types, shared via the repo
tests/
  test_create.py          create end to end, with fake Canvas, menus and claude
```

To run the tests: `uv run pytest`.

## Troubleshooting

Canvas problems are reported as one red `✗` line, without a traceback. A
Canvas error stops the run at that Source, before its Note is started:

- **`CANVAS_TOKEN is not set`:** add it to `.env` in the project folder, or
  export it.
- **`Canvas rejected the token (401)`:** the token has expired or been
  revoked. Create a new one and replace the value in `.env`.
- **`Couldn't reach Canvas`:** you're offline, or Canvas is down.
- **`canobs needs Claude Code, and the claude command was not found on PATH`:**
  install [Claude Code](https://claude.com/claude-code), sign in, and check
  that `claude` runs in a new terminal. Nothing is fetched or saved until then.
- **"Claude failed" notification:** see `~/.cache/canobs/agent.log`. A common
  cause is an expired Claude Code sign-in. Run `claude auth login`, or use
  `claude setup-token` for a long-lived token.
- **Images don't show in Notes:** images uploaded to Canvas need a Canvas
  login, so the image links in your Notes won't load.

## License

[MIT](LICENSE). Found a bug or wrote a useful prompt? Open an issue or a pull
request.
