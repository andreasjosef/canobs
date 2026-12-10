"""Have Claude Code write a Note from a Source in the background.

`spawn()` detaches a worker (`python -m canobs.agent ...`) so the CLI returns
immediately. The worker's input is a Source, not a note file: the job (the
Source, the Note type's prompt and model, the Note's path) reaches it as JSON
in a temporary file outside the notes folder, which it deletes once read. It runs `claude -p` with no tools, no MCP servers and no
settings/CLAUDE.md, so the Source is pure input and can't make the agent
touch or reveal anything. canobs, not Claude, writes the Note.

Set `SYNC = True` (tests do) to run the worker in this process and wait for
it, instead of detaching it. It is not a user-facing option.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from . import obsidian, prompts, windows

LOG = Path.home() / ".cache" / "canobs" / "agent.log"
TIMEOUT = 600
SYNC = False  # run the worker in-process and synchronously (for tests)


@dataclass
class Source:
    """What the worker needs of a Source: its markdown, cleaned title and Canvas URL."""
    markdown: str
    title: str
    url: str


def _claude() -> str | None:
    """Full path to claude; on Windows it may be claude.cmd, which needs the path."""
    return shutil.which("claude")


def available() -> bool:
    return _claude() is not None


# Detach the worker so it outlives the terminal: a new session on macOS/Linux,
# a new process group without a console on Windows.
if sys.platform == "win32":
    _DETACH = dict(creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    _NO_WINDOW = dict(creationflags=subprocess.CREATE_NO_WINDOW)  # claude.cmd would open a console
else:
    _DETACH = dict(start_new_session=True)
    _NO_WINDOW = {}


def spawn(source: Source, note_type: prompts.NoteType, note_path: Path,
          open_note: bool) -> None:
    """Have the worker write `source`'s Note of `note_type` to `note_path`,
    detached from this terminal (or now, in this process, if SYNC)."""
    job = {"source": asdict(source), "prompt": note_type.prompt, "model": note_type.model,
           "note_path": str(note_path), "open_note": open_note}
    fd, tmp = tempfile.mkstemp(prefix="canobs-job-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(job, f)
    if SYNC:
        _work(tmp)
        return
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as log:
            subprocess.Popen(
                [sys.executable, "-m", "canobs.agent", tmp],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                **_DETACH,
            )
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# A toast via Windows PowerShell's WinRT API. Shown under PowerShell's app ID,
# since Windows only shows toasts for registered apps.
_TOAST_PS = """
$m = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = $m::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode((& $d '{summary}')))
[void]$t.Item(1).AppendChild($x.CreateTextNode((& $d '{body}')))
$id = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
$m::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def _toast(summary: str, body: str) -> None:
    """Windows toast, from native Windows or from WSL."""
    cmd = windows.powershell(windows.DECODE + _TOAST_PS.format(summary=windows.b64(summary),
                                              body=windows.b64(body)))
    if not cmd:
        return
    try:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       timeout=30, **_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"toast failed: {e}", file=sys.stderr)


def _notify(summary: str, body: str, urgency: str = "normal") -> None:
    """Desktop notification: toast on Windows/WSL, osascript on macOS, notify-send on Linux."""
    if sys.platform == "win32" or windows.is_wsl():
        _toast(summary, body)
    elif sys.platform == "darwin":
        subprocess.run(["osascript",
                        "-e", "on run argv",
                        "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
                        "-e", "end run",
                        summary, body])
    elif shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "canobs", "-u", urgency, summary, body])


def _claude_env() -> dict[str, str]:
    """This environment minus CLAUDECODE, so claude runs even when canobs was
    launched from inside Claude Code."""
    return {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}


def _work(tmp: str) -> None:
    """The worker's entry point: read the job from its temp file, delete that
    file, then write the Note."""
    try:
        job = json.loads(Path(tmp).read_text(encoding="utf-8"))
    finally:
        Path(tmp).unlink(missing_ok=True)
    _run(Source(**job["source"]), job["prompt"], job["model"], Path(job["note_path"]),
         job["open_note"])


def _run(source: Source, prompt: str, model: str | None, note_path: Path,
         open_note: bool) -> None:
    try:
        system = prompts.load().system
    except prompts.PromptsError as e:
        print(e, file=sys.stderr)
        _notify("canobs: bad prompts file", str(e), "critical")
        return
    message = (f"{prompt}\n\n<source_material>\n# {source.title}\n\n"
               f"{source.markdown.strip()}\n</source_material>")
    try:
        r = subprocess.run(
            [_claude() or "claude", "-p",
             *(["--model", model] if model else []),
             "--tools", "",
             "--strict-mcp-config",
             "--setting-sources=",  # no CLAUDE.md, memory, hooks or user settings
             "--no-session-persistence",
             "--system-prompt", system],
            input=message, capture_output=True, text=True, encoding="utf-8",
            timeout=TIMEOUT, cwd=tempfile.gettempdir(), env=_claude_env(), **_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        print(f"claude timed out after {TIMEOUT}s for {note_path}", file=sys.stderr)
        _notify("canobs: Claude timed out", note_path.name, "critical")
        return

    body = r.stdout.strip()
    if r.returncode != 0 or not body:
        print(f"claude failed ({r.returncode}) for {note_path}:\n{r.stderr}", file=sys.stderr)
        _notify("canobs: Claude failed", f"{note_path.name}\nSee {LOG}", "critical")
        return

    # A parallel run may have written this Note while Claude was working;
    # open with "x" so it is never overwritten.
    note_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(note_path, "x", encoding="utf-8") as f:
            f.write(f"# {source.title}\n\n_Source: {source.url}_\n\n{body}\n")
    except FileExistsError:
        print(f"{note_path} appeared while Claude was writing it; left it as it is", file=sys.stderr)
        return
    _notify("Note ready", note_path.name)
    if open_note:
        obsidian.open_note(note_path, focus=False, new_tab=True)


if __name__ == "__main__":
    _work(sys.argv[1])
