"""Note type prompts, loaded from prompts.toml next to this file."""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

PROMPTS_FILE = Path(__file__).with_name("prompts.toml")

REFORMATTED = "reformatted"  # key of the default Note type


@dataclass
class NoteType:
    key: str  # fixed key, also the Note's file suffix: <note>-<key>.md
    name: str
    prompt: str
    model: str | None = None  # overrides Prompts.model for this Note type


@dataclass
class Prompts:
    system: str
    note_types: list[NoteType]
    model: str | None = None  # None = Claude Code's default model

    def model_for(self, note_type: NoteType | None) -> str | None:
        return (note_type.model if note_type else None) or self.model

    def note_type(self, key: str) -> NoteType:
        """The Note type with this key; PromptsError if the prompts file lacks it."""
        for note_type in self.note_types:
            if note_type.key == key:
                return note_type
        raise PromptsError(f"{PROMPTS_FILE}: no Note type with key '{key}'")


class PromptsError(Exception):
    pass


def load() -> Prompts:
    """Read and validate the prompts file."""
    try:
        data = tomllib.loads(PROMPTS_FILE.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise PromptsError(f"{PROMPTS_FILE}: {e}") from e

    system = str(data.get("system", "")).strip()
    if not system:
        raise PromptsError(f"{PROMPTS_FILE}: 'system' is missing or empty")

    note_types: list[NoteType] = []
    for i, raw in enumerate(data.get("note_type", []), 1):
        missing = [k for k in ("key", "name", "prompt") if not str(raw.get(k, "")).strip()]
        if missing:
            raise PromptsError(f"{PROMPTS_FILE}: Note type #{i} is missing {', '.join(missing)}")
        if not re.fullmatch(r"[a-z0-9-]+", raw["key"]):
            raise PromptsError(
                f"{PROMPTS_FILE}: Note type '{raw['name']}': key must be lowercase letters, digits or -"
            )
        if any(t.key == raw["key"] for t in note_types):
            raise PromptsError(f"{PROMPTS_FILE}: two Note types have the key '{raw['key']}'")
        note_types.append(NoteType(
            raw["key"], raw["name"].strip(), raw["prompt"].strip(),
            _model(raw.get("model"), f"Note type '{raw['name']}'"),
        ))
    return Prompts(system, note_types, _model(data.get("model"), "model"))


def _model(value, where: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._\[\]-]+", value.strip()):
        raise PromptsError(f"{PROMPTS_FILE}: {where}: model must be a model name like 'sonnet'")
    return value.strip()
