import argparse
import re
import sys
import unicodedata
from pathlib import Path

import questionary
from questionary import Choice, Separator, Style

from . import agent, canvas, config, prompts
from .convert import to_markdown

COURSE_ID = 585

SOURCE_TYPES = ("Page", "Assignment")  # the Module item types a Note can be made from

STYLE = Style([
    ("qmark", "fg:#7aa2f7 bold"),
    ("question", "bold"),
    ("answer", "fg:#9ece6a bold"),
    ("pointer", "fg:#bb9af7 bold"),
    ("highlighted", "fg:#bb9af7 bold"),
    ("separator", "fg:#e0af68"),
    ("instruction", "fg:#565f89 italic"),
    ("search_success", "fg:#9ece6a"),
    ("search_none", "fg:#f7768e"),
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


def say(text: str, style: str = "fg:#565f89 italic") -> None:
    questionary.print(text, style=style)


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


def source_title(item: dict) -> str:
    """A Source's cleaned title, or its raw title if cleaning leaves nothing."""
    return clean(item["title"]) or item["title"].strip()


def source_choices(items: list) -> list:
    """Sources (Pages/Assignments), grouped under the SubHeader they sit beneath."""
    choices, header = [], None
    for item in items:
        if item["type"] == "SubHeader":
            header = clean(item["title"])
        elif item["type"] in SOURCE_TYPES:
            if header:
                choices.append(Separator(f"── {header}"))
                header = None
            choices.append(Choice(source_title(item), value=item))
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
        say("No pages or assignments in that module.", "fg:#f7768e")
        sys.exit(1)
    picked = checkbox("Sources", choices, "Select at least one Source with Space.")
    order = [c.value["id"] for c in choices if not isinstance(c, Separator)]
    return sorted(picked, key=lambda item: order.index(item["id"]))


def load_prompts() -> prompts.Prompts:
    """The prompts file; a bad one stops canobs with a red message."""
    try:
        return prompts.load()
    except prompts.PromptsError as e:
        say(str(e), "fg:#f7768e")
        sys.exit(1)


def require_note_type(config: prompts.Prompts, key: str) -> prompts.NoteType:
    """The Note type with this key; a missing one stops canobs with a red
    message naming the prompts file."""
    try:
        return config.note_type(key)
    except prompts.PromptsError as e:
        say(str(e), "fg:#f7768e")
        sys.exit(1)


def require_claude() -> None:
    """Stop with a red message if Claude Code isn't installed."""
    if not agent.available():
        say("✗ canobs needs Claude Code, and the claude command was not found on PATH. "
            "Install it from https://claude.com/claude-code and sign in, then run canobs again.",
            "fg:#f7768e bold")
        sys.exit(1)


def note_path(notes_dir: Path, item: dict) -> Path:
    """Where the Note made from this Source goes: named after the Source, or
    after its Module item id if the title gives no filename (only emoji, say)."""
    name = slugify(clean(item["title"])) or f"item-{item['id']}"
    return notes_dir / f"{name}.md"


def create(notes_dir: Path, open_note: bool = True) -> None:
    """Turn each picked Source into its reformatted Note, written by Claude in
    the background. A Canvas error stops the run at the failing Source, before
    its Note is started; Notes already handed to Claude go ahead."""
    # Stop before any menu or Canvas call if Claude Code or the reformatted
    # Note type is missing.
    require_claude()
    settings = load_prompts()
    note_type = require_note_type(settings, prompts.REFORMATTED)

    taken: set[Path] = set()  # Note paths claimed earlier in this run
    for item in select_sources():
        path = note_path(notes_dir, item)
        # Checked first: Claude may not have written the earlier Note yet.
        if path in taken:
            say(f"↷ Skipped {path.name}: an earlier Source in this run has that name.",
                "fg:#e0af68")
            continue
        if path.exists():
            say(f"↷ Skipped {path.name}: that Note already exists.", "fg:#e0af68")
            continue

        title = source_title(item)
        markdown = to_markdown(canvas.item_html(COURSE_ID, item))
        agent.spawn(agent.Source(markdown, title, item["html_url"]), path,
                    note_type.prompt, open_note, settings.model_for(note_type))
        taken.add(path)
        say(f"⠿ Claude is writing {path.name} in the background. You'll get a notification.",
            "fg:#7aa2f7")

    if not taken:
        say("Nothing to do: every picked Source was skipped.", "fg:#e0af68")


def main() -> None:
    parser = argparse.ArgumentParser(prog="canobs", description="Canvas Sources to Obsidian Notes.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("create", help="turn Canvas pages and assignments into Notes (default)")
    p.add_argument("--no-open", action="store_true", help="don't open Notes in Obsidian")
    p.add_argument("--dir", metavar="PATH",
                   help="notes folder (default: NOTES_DIR in .env, else ~/notes/chas)")
    args = parser.parse_args()

    notes_dir = config.notes_dir(getattr(args, "dir", None))
    open_note = not getattr(args, "no_open", False)
    try:
        create(notes_dir, open_note=open_note)
    except canvas.CanvasError as e:
        say(f"✗ {e}", "fg:#f7768e bold")
        sys.exit(1)
