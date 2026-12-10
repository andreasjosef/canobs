"""`canobs create` end to end, as it works before v0.1 changes it."""
from harness import Again, COURSE_URL, FakeClaude

REFORMAT = "Reformat an assignment"


def answer_create(canobs, source="M10 snabb", note_types=(REFORMAT,)):
    canobs.menus.answers.update({
        "Module": "Vecka 10",
        "Sources": source,
        "Note name": None,  # accept the suggested name
        "Claude": list(note_types),
    })


def test_create_saves_the_source_and_has_claude_write_the_reformatted_note(canobs):
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["m10-snabb-reformatted.md", "m10-snabb.md"]
    assert canobs.read("m10-snabb.md") == (
        f"# M10 snabb\n\n_Source: {COURSE_URL}/modules/items/101_\n\n"
        "## Snabbt\n\nGör **detta** först.\n"
    )
    assert canobs.read("m10-snabb-reformatted.md") == (
        f"# M10 snabb – Reformatted\n\n_Source: [[m10-snabb]]_\n\n{FakeClaude.BODY}"
    )
    assert "Claude is writing m10-snabb-reformatted.md" in result.text
    assert [(p.name, focus, tab) for p, focus, tab in canobs.opened] == [
        ("m10-snabb.md", True, False),
        ("m10-snabb-reformatted.md", False, True),
    ]
    assert canobs.notifications == [("Reformatted ready", "m10-snabb-reformatted.md", "normal")]
    assert canobs.menus.asked == ["Module", "Sources", "Note name", "Claude"]


def test_claude_runs_without_tools_and_gets_the_note_as_source_material(canobs):
    answer_create(canobs)

    canobs.run("create")

    [call] = canobs.claude.calls
    argv = call["argv"]
    assert argv[0] == "-p"
    assert ["--tools", ""] == argv[argv.index("--tools"):argv.index("--tools") + 2]
    assert {"--strict-mcp-config", "--setting-sources=", "--no-session-persistence"} <= set(argv)
    assert "--system-prompt" in argv
    assert "--model" not in argv
    assert call["stdin"].startswith("Reformat this note for readability")
    assert "<note>\n# M10 snabb\n" in call["stdin"]
    assert call["stdin"].endswith("</note>")


def test_source_menu_groups_sources_under_sub_headers_and_hides_other_items(canobs):
    answer_create(canobs, source="M10 Uppgift", note_types=())

    canobs.run("create", "--no-open")

    assert canobs.menus.shown["Sources"] == ["── Måndag", "M10 snabb", "── Tisdag", "M10 Uppgift"]
    assert canobs.files() == ["m10-uppgift.md"]
    assert canobs.opened == []


def test_failed_claude_run_writes_nothing_and_notifies_in_red(canobs):
    canobs.claude.fail()
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md"]
    [(summary, _, urgency)] = canobs.notifications
    assert (summary, urgency) == ("canobs: Claude failed", "critical")


def test_canvas_error_is_one_red_line_and_saves_nothing(canobs):
    canobs.canvas.fail(101, "Not found on Canvas (404): /pages/m10-snabb")
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 1
    assert result.red == ["✗ Not found on Canvas (404): /pages/m10-snabb"]
    assert canobs.files() == []
    assert canobs.claude.calls == []


def test_without_claude_the_note_type_menu_is_skipped(canobs):
    canobs.claude.remove()
    canobs.menus.answers.update({"Module": "Vecka 10", "Sources": "M10 snabb", "Note name": None})

    result = canobs.run()  # no subcommand means create

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md"]
    assert "Claude" not in canobs.menus.asked


def test_model_settings_apply_top_level_and_per_note_type(canobs):
    canobs.use_prompts('''
        model = "haiku"
        system = "Be brief."

        [[note_type]]
        key = "reformatted"
        name = "Reformat"
        prompt = "Reformat it."

        [[note_type]]
        key = "summary"
        name = "Summary"
        prompt = "Sum it up."
        model = "opus"
    ''')
    answer_create(canobs, note_types=("Reformat", "Summary"))

    canobs.run("create", "--no-open")

    models = {c["stdin"].split("\n")[0]: c["argv"][c["argv"].index("--model") + 1]
              for c in canobs.claude.calls}
    assert models == {"Reformat it.": "haiku", "Sum it up.": "opus"}
    assert canobs.files() == ["m10-snabb-reformatted.md", "m10-snabb-summary.md", "m10-snabb.md"]


def test_missing_reformatted_note_type_stops_with_a_red_message_naming_the_prompts_file(canobs):
    path = canobs.use_prompts('''
        system = "Be brief."

        [[note_type]]
        key = "summary"
        name = "Summary"
        prompt = "Sum it up."
    ''')

    result = canobs.run("create")

    assert result.code == 1
    [line] = result.red
    assert str(path) in line and "reformatted" in line
    assert canobs.canvas.calls == []
    assert canobs.files() == []


def test_menu_validation_refusal_is_retried(canobs):
    """The harness replays a refused answer like a user who reads the hint."""
    canobs.menus.answers.update({"Note": "m10-snabb", "Claude": Again([[], [REFORMAT]])})
    canobs.notes.mkdir()
    (canobs.notes / "m10-snabb.md").write_text("# M10 snabb\n\nText.\n", encoding="utf-8")

    result = canobs.run("ask", "--no-open")

    assert result.code == 0
    assert canobs.menus.refused == ["Pick at least one Note type"]
    assert "m10-snabb-reformatted.md" in canobs.files()
