"""Test harness: drive `canobs` end to end with fakes at the edges only.

Tests use the `canobs` fixture (see conftest.py), a Harness with:

- `notes`          the notes folder (empty temp dir, set as NOTES_DIR)
- `canvas`         FakeCanvas: canned modules, Module items and Source HTML
- `menus`          FakeMenus: canned answers, keyed by the menu's message
- `claude`         FakeClaude: a fake `claude` executable, alone on PATH
- `opened`         paths asked to open in Obsidian, as (path, focus, new_tab)
- `notifications`  desktop notifications, as (summary, body, urgency)
- `run(*args)`     run `canobs *args`; returns a Result (exit code, printed lines)
- `use_prompts(t)` swap in a prompts file with text t

The background worker runs in-process and synchronously (`agent.SYNC`), so
the notes folder is final when `run()` returns. No network: Canvas requests
fail the test.
"""
import json
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

import questionary
from questionary import Choice, Separator

from canobs import agent, canvas, cli, obsidian, prompts

COURSE_URL = "https://canvas.test/courses/585"

MODULES = [
    {"id": 10, "name": "10. Vecka 10 🚀"},
    {"id": 11, "name": "11. Vecka 11"},
]

# Module 10 has every kind of Module item the menus must handle.
ITEMS = {
    10: [
        {"id": 100, "type": "SubHeader", "title": "Måndag ☀️"},
        {"id": 101, "type": "Page", "title": "M10 snabb", "page_url": "m10-snabb",
         "html_url": f"{COURSE_URL}/modules/items/101"},
        {"id": 102, "type": "ExternalUrl", "title": "Länk till klipp",
         "html_url": f"{COURSE_URL}/modules/items/102"},
        {"id": 103, "type": "SubHeader", "title": "Tisdag"},
        {"id": 104, "type": "Assignment", "title": "M10 Uppgift 📝", "content_id": 42,
         "html_url": f"{COURSE_URL}/modules/items/104"},
        {"id": 105, "type": "Quiz", "title": "Quiz vecka 10",
         "html_url": f"{COURSE_URL}/modules/items/105"},
    ],
    11: [],
}

HTML = {
    101: "<h2>Snabbt</h2><p>Gör <strong>detta</strong> först.</p>",
    104: "<p>Lämna in uppgiften.</p><ul><li>Steg ett</li><li>Steg två</li></ul>",
}


class FakeCanvas:
    """Stands in for canvas.modules, canvas.module_items and canvas.item_html.

    Edit `modules`, `items` (module id -> Module items) and `html` (Module item
    id -> HTML) to change what Canvas returns. `fail(item_id, message)` makes
    fetching that Source raise CanvasError. Every call is logged in `calls`.
    """

    def __init__(self):
        self.modules = [dict(m) for m in MODULES]
        self.items = {k: [dict(i) for i in v] for k, v in ITEMS.items()}
        self.html = dict(HTML)
        self.errors: dict[int, str] = {}
        self.calls: list[tuple] = []

    def fail(self, item_id: int, message: str = "Not found on Canvas (404): test") -> None:
        self.errors[item_id] = message

    def install(self, monkeypatch) -> None:
        monkeypatch.setattr(canvas, "modules", self._modules)
        monkeypatch.setattr(canvas, "module_items", self._module_items)
        monkeypatch.setattr(canvas, "item_html", self._item_html)
        monkeypatch.setattr(canvas, "_request", _no_network)

    def _modules(self, course_id):
        self.calls.append(("modules", course_id))
        return self.modules

    def _module_items(self, course_id, module_id):
        self.calls.append(("module_items", course_id, module_id))
        return self.items[module_id]

    def _item_html(self, course_id, item):
        self.calls.append(("item_html", course_id, item["id"]))
        if item["id"] in self.errors:
            raise canvas.CanvasError(self.errors[item["id"]])
        return self.html[item["id"]]


def _no_network(url):
    raise AssertionError(f"test tried to reach Canvas: {url}")


class FakeMenus:
    """Answers questionary prompts from `answers`, keyed by the prompt's message.

    For select and checkbox menus give the choice titles as shown (cleaned,
    e.g. "Vecka 10", "M10 Uppgift"); the fake returns the matching values. A
    checkbox takes a list of titles. A text prompt takes a string, or None to
    accept its default. A confirm takes a bool.

    An answer may be an `Again([...])` of several answers, used in turn: if a
    menu's `validate` refuses one, the refusal message is logged in `refused`
    and the next is tried, as a user would after seeing the hint.

    `asked` lists every message in order and `shown[message]` the lines a menu
    showed (titles, separators as "── header"). A prompt with no answer fails
    the test, so a test also proves nothing else was asked.
    """

    def __init__(self):
        self.answers: dict[str, object] = {}
        self.asked: list[str] = []
        self.shown: dict[str, list[str]] = {}
        self.refused: list[str] = []

    def install(self, monkeypatch) -> None:
        for kind in ("select", "checkbox", "text", "confirm"):
            monkeypatch.setattr(questionary, kind, self._prompt(kind))

    def _prompt(self, kind):
        def make(message, choices=None, default=None, validate=None, **_):
            return _Question(lambda: self._answer(kind, message, choices, default, validate))
        return make

    def _answer(self, kind, message, choices, default, validate):
        self.asked.append(message)
        if message not in self.answers:
            raise AssertionError(f"unexpected {kind} prompt {message!r}; asked so far: {self.asked}")
        given = self.answers[message]
        tries = list(given.answers) if isinstance(given, Again) else [given]
        if choices is not None:
            self.shown[message] = [_line(c) for c in choices]
        for raw in tries:
            value = self._value(kind, message, choices, default, raw)
            ok = validate(value) if validate else True
            if ok is True:
                return value
            self.refused.append(ok)
        raise AssertionError(f"menu {message!r} refused every answer: {self.refused}")

    def _value(self, kind, message, choices, default, raw):
        if kind == "select":
            return _pick(message, choices, raw)
        if kind == "checkbox":
            return [_pick(message, choices, title) for title in raw]
        if kind == "text":
            return default if raw is None else raw
        return raw


@dataclass
class Again:
    """Several answers to one menu, tried in turn (see FakeMenus)."""
    answers: list


class _Question:
    def __init__(self, ask):
        self.ask = ask


def _title(choice) -> str:
    return choice.title if isinstance(choice, Choice) else str(choice)


def _line(choice) -> str:
    return choice.line if isinstance(choice, Separator) else _title(choice)


def _pick(message, choices, title):
    for c in choices:
        if not isinstance(c, Separator) and _title(c) == title:
            return c.value if isinstance(c, Choice) else c
    raise AssertionError(f"menu {message!r} has no choice {title!r}; it shows "
                         f"{[_line(c) for c in choices]}")


FAKE_CLAUDE = """\
#!{python}
# Fake `claude` for the canobs tests: logs its call, then acts per config.json.
import json, sys
from pathlib import Path
here = Path(__file__).parent
config = json.loads((here / "config.json").read_text(encoding="utf-8"))
stdin = sys.stdin.read()
with open(here / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "stdin": stdin}}) + "\\n")
for path, text in config.get("meanwhile", {{}}).items():
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")
if config["exit"]:
    sys.stderr.write(config["stderr"])
    sys.exit(config["exit"])
sys.stdout.write(config["body"])
"""


class FakeClaude:
    """A fake `claude` executable, the only thing on PATH.

    It prints `body` and exits 0, or after `fail()` prints to stderr and exits
    non-zero. `meanwhile(path, text)` makes it also write a file while it
    runs, as a parallel canobs run would. `remove()` takes it off PATH, as on
    a machine without Claude Code. `calls` lists each run as {"argv": [...], "stdin": "..."}.
    """

    BODY = "## Reformatted\n\nFake Claude body.\n"

    def __init__(self, tmp: Path):
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.empty = tmp / "empty-bin"
        self.empty.mkdir()
        self.script = self.bin / "claude"
        self.script.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
        self.script.chmod(0o755)
        self._config = {}
        self.reply(self.BODY)

    def install(self, monkeypatch) -> None:
        self._monkeypatch = monkeypatch
        monkeypatch.setenv("PATH", str(self.bin))

    def _configure(self, **config) -> None:
        self._config.update(config)
        (self.bin / "config.json").write_text(json.dumps(self._config), encoding="utf-8")

    def reply(self, body: str) -> None:
        self._configure(body=body, exit=0, stderr="")

    def fail(self, code: int = 1, stderr: str = "fake claude failed\n") -> None:
        self._configure(body="", exit=code, stderr=stderr)

    def meanwhile(self, path: Path, text: str) -> None:
        self._configure(meanwhile={**self._config.get("meanwhile", {}), str(path): text})

    def remove(self) -> None:
        self._monkeypatch.setenv("PATH", str(self.empty))

    @property
    def calls(self) -> list[dict]:
        log = self.bin / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


@dataclass
class Result:
    code: int
    lines: list[tuple[str, str]] = field(default_factory=list)  # (text, style)

    @property
    def text(self) -> str:
        return "\n".join(t for t, _ in self.lines)

    @property
    def red(self) -> list[str]:
        """Lines printed in red (errors)."""
        return [t for t, style in self.lines if "f7768e" in style]


class Harness:
    def __init__(self, tmp: Path, monkeypatch):
        self.monkeypatch = monkeypatch
        self.tmp = tmp
        self.notes = tmp / "notes"
        self.canvas = FakeCanvas()
        self.menus = FakeMenus()
        self.claude = FakeClaude(tmp)
        self.opened: list[tuple[Path, bool, bool]] = []
        self.notifications: list[tuple[str, str, str]] = []
        self._lines: list[tuple[str, str]] = []

        monkeypatch.setenv("NOTES_DIR", str(self.notes))
        monkeypatch.delenv("CLAUDECODE", raising=False)
        self.canvas.install(monkeypatch)
        self.menus.install(monkeypatch)
        self.claude.install(monkeypatch)
        monkeypatch.setattr(agent, "SYNC", True)
        monkeypatch.setattr(agent, "LOG", tmp / "agent.log")
        monkeypatch.setattr(agent, "_notify", self._notify)
        monkeypatch.setattr(obsidian, "open_note", self._open_note)
        monkeypatch.setattr(questionary, "print", self._print)

    def _notify(self, summary, body, urgency="normal"):
        self.notifications.append((summary, body, urgency))

    def _open_note(self, path, focus=True, new_tab=False):
        self.opened.append((Path(path), focus, new_tab))
        return True

    def _print(self, text, style=None, **_):
        self._lines.append((text, style or ""))

    def use_prompts(self, text: str) -> Path:
        path = self.tmp / "prompts.toml"
        path.write_text(textwrap.dedent(text), encoding="utf-8")
        self.monkeypatch.setattr(prompts, "PROMPTS_FILE", path)
        return path

    def run(self, *args: str) -> Result:
        """Run `canobs *args` in-process. SystemExit becomes Result.code."""
        self._lines = []
        self.monkeypatch.setattr(sys, "argv", ["canobs", *args])
        code = 0
        try:
            cli.main()
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        return Result(code, self._lines)

    def files(self) -> list[str]:
        """Names of the files in the notes folder, sorted."""
        if not self.notes.exists():
            return []
        return sorted(p.name for p in self.notes.iterdir())

    def read(self, name: str) -> str:
        return (self.notes / name).read_text(encoding="utf-8")
