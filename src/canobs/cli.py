import argparse
import re
import sys
import unicodedata
from pathlib import Path
from typing import NoReturn

import questionary
from questionary import Choice, Separator, Style

from . import agent, canvas, config, prompts
from .convert import to_markdown

COURSE_ID = 585

SOURCE_TYPES = ("Page", "Assignment")  # the Module item types a Note can be made from

# Colours (Tokyo Night)
BLUE = "fg:#7aa2f7"
GREEN = "fg:#9ece6a"
PURPLE = "fg:#bb9af7"
YELLOW = "fg:#e0af68"
RED = "fg:#f7768e"
GREY = "fg:#565f89"

STYLE = Style([
    ("qmark", f"{BLUE} bold"),
    ("question", "bold"),
    ("answer", f"{GREEN} bold"),
    ("pointer", f"{PURPLE} bold"),
    ("highlighted", f"{PURPLE} bold"),
    ("separator", YELLOW),
    ("instruction", f"{GREY} italic"),
    ("search_success", GREEN),
    ("search_none", RED),
    ("text", ""),
])


def clean(text: str) -> str:
    """Drop emoji/symbols and collapse whitespace."""
    kept = "".join(
        c for c in text
        if unicodedata.category(c) not in ("So", "Sk", "Cf", "Cs")
        and c not in "️⃣"
    )
    return re.sub(r"\s+", " ", kept).strip()


def clean_module(name: str) -> str:
    """Clean a module title and drop its leading course number ("8. ")."""
    return re.sub(r"^\d+\.\s*", "", clean(name))


def slugify(text: str) -> str:
    """Code-friendly filename: ASCII, lowercase, words joined by '-'."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


def say(text: str, style: str = f"{GREY} italic") -> None:
    questionary.print(text, style=style)


def fail(msg: str) -> NoReturn:
    """Print `msg` as one red line and exit with status 1."""
    say(msg, f"{RED} bold")
    sys.exit(1)


def answer(question: questionary.Question):
    """Run a prompt; Ctrl-C exits cleanly."""
    result = question.ask()
    if result is None:
        sys.exit(1)
    return result


def select(message: str, choices: list):
    return answer(questionary.select(
        message,
        choices=choices,
        style=STYLE,
        qmark="›",
        pointer="❯",
        use_search_filter=True,
        use_jk_keys=False,
        instruction="(↑↓ to move, type to search)",
    ))


def source_title(source: dict) -> str:
    """A Source's cleaned title, or its raw title if cleaning leaves nothing."""
    return clean(source["title"]) or source["title"].strip()


def source_choices(module_items: list) -> list:
    """Sources (Pages/Assignments), grouped under the SubHeader they sit beneath."""
    choices, header = [], None
    for module_item in module_items:
        if module_item["type"] == "SubHeader":
            header = clean(module_item["title"])
        elif module_item["type"] in SOURCE_TYPES:
            if header:
                choices.append(Separator(f"── {header}"))
                header = None
            choices.append(Choice(source_title(module_item), value=module_item))
    return choices


def checkbox(message: str, choices: list, required: str) -> list:
    """A checkbox menu; confirming with nothing selected shows `required`."""
    return answer(questionary.checkbox(
        message,
        choices=choices,
        style=STYLE,
        qmark="›",
        pointer="❯",
        use_search_filter=True,
        use_jk_keys=False,
        instruction="(Space to select, Enter to confirm, type to search)",
        validate=lambda picked: True if picked else required,
    ))


def select_sources() -> list[dict]:
    """Pick a module, then one or more Sources within it, in menu order."""
    say("Fetching modules…")
    mods = canvas.modules(COURSE_ID)
    mod = select("Module", [Choice(clean_module(m["name"]), value=m) for m in mods])

    say("Fetching module items…")
    choices = source_choices(canvas.module_items(COURSE_ID, mod["id"]))
    if not choices:
        fail("No Sources (Pages or Assignments) in that module.")
    picked = checkbox("Sources", choices, "Select at least one Source with Space.")
    order = [c.value["id"] for c in choices if not isinstance(c, Separator)]
    return sorted(picked, key=lambda source: order.index(source["id"]))


def load_prompts() -> prompts.Prompts:
    """The prompts file; a bad one stops canobs with a red message."""
    try:
        return prompts.load()
    except prompts.PromptsError as e:
        fail(str(e))


def require_note_type(loaded: prompts.Prompts, key: str) -> prompts.NoteType:
    """The Note type with this key; a missing one stops canobs with a red
    message naming the prompts file."""
    try:
        return loaded.note_type(key)
    except prompts.PromptsError as e:
        fail(str(e))


def require_claude() -> None:
    """Stop with a red message if Claude Code isn't installed."""
    if not agent.available():
        fail("✗ canobs needs Claude Code, and the claude command was not found on PATH. "
             "Install it from https://claude.com/claude-code and sign in, then run canobs again.")


def note_path(notes_dir: Path, source: dict) -> Path:
    """Where the Note made from this Source goes: named after the Source, or
    after its Module item id if the title gives no filename (only emoji, say)."""
    name = slugify(source_title(source)) or f"item-{source['id']}"
    return notes_dir / f"{name}.md"


def create(notes_dir: Path, open_note: bool = True) -> None:
    """Turn each picked Source into its reformatted Note, written by Claude in
    the background. A Canvas error stops the run at the failing Source, before
    its Note is started; Notes already handed to Claude go ahead."""
    # Stop before any menu or Canvas call if Claude Code or the reformatted
    # Note type is missing.
    require_claude()
    note_type = require_note_type(load_prompts(), prompts.REFORMATTED)

    taken: set[Path] = set()  # Note paths claimed earlier in this run
    for source in select_sources():
        path = note_path(notes_dir, source)
        # Checked first: Claude may not have written the earlier Note yet.
        if path in taken:
            say(f"↷ Skipped {path.name}: an earlier Source in this run has that name.", YELLOW)
            continue
        if path.exists():
            say(f"↷ Skipped {path.name}: that Note already exists.", YELLOW)
            continue

        markdown = to_markdown(canvas.item_html(COURSE_ID, source))
        agent.spawn(agent.Source(markdown, source_title(source), source["html_url"]),
                    note_type, path, open_note)
        taken.add(path)
        say(f"⠿ Claude is writing {path.name} in the background. You'll get a notification.",
            BLUE)

    if not taken:
        say("Nothing to do: every picked Source was skipped.", YELLOW)


def main() -> None:
    parser = argparse.ArgumentParser(prog="canobs", description="Canvas Sources to Obsidian Notes.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("create", help="turn Sources (Canvas Pages and Assignments) into Notes (default)")
    p.add_argument("--no-open", action="store_true", help="don't open Notes in Obsidian")
    p.add_argument("--dir", metavar="PATH",
                   help="notes folder (default: NOTES_DIR in .env, else ~/notes/chas)")
    args = parser.parse_args()

    notes_dir = config.notes_dir(getattr(args, "dir", None))
    open_note = not getattr(args, "no_open", False)
    try:
        create(notes_dir, open_note=open_note)
    except canvas.CanvasError as e:
        fail(f"✗ {e}")
