# canobs

Turns Canvas course material into markdown notes in an Obsidian vault, and optionally has Claude write extra material from those notes.

## Language

### Canvas

**Module item**:
Anything listed in a Canvas module, such as a sub-header, link, clip, quiz, Page or Assignment. This is Canvas's own term.
_Avoid_: entry, resource

**Source**:
A Module item that is a Page or an Assignment, the only kinds a Note can be made from.
_Avoid_: resource, item, page (unless it really is a Page)

### Notes

**Note**:
A markdown file made from one Source, with a link back to that Source in Canvas. One Source can have several Notes, and none of them is a plain copy of the Source.
_Avoid_: page, document, resource, companion, follow-up file, output

**Note type**:
One way of making a Note from a Source, such as reformatted (the default), checklist, summary or study questions. A custom prompt counts as a one-off Note type.
_Avoid_: job, preset, prompt, task
