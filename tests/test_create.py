"""`canobs create` end to end: each picked Source becomes its reformatted Note."""
import tempfile

from harness import COURSE_URL, Again, FakeClaude

NOTE = (
    f"# M10 snabb\n\n_Source: {COURSE_URL}/modules/items/101_\n\n{FakeClaude.BODY}"
)


UPPGIFT_NOTE = (
    f"# M10 Uppgift\n\n_Source: {COURSE_URL}/modules/items/104_\n\n{FakeClaude.BODY}"
)


def answer_create(canobs, *sources):
    """Pick module "Vecka 10" and tick these Sources (default: "M10 snabb")."""
    canobs.menus.answers.update({"Module": "Vecka 10", "Sources": list(sources or ["M10 snabb"])})


def answer_both(canobs):
    answer_create(canobs, "M10 snabb", "M10 Uppgift")


def test_one_source_becomes_its_note_named_after_it(canobs):
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md"]  # no plain copy, no -reformatted file
    assert canobs.read("m10-snabb.md") == NOTE
    assert "Claude is writing m10-snabb.md" in result.text
    assert canobs.menus.asked == ["Module", "Sources"]  # nothing asked after the pick
    assert canobs.notifications == [("Note ready", "m10-snabb.md", "normal")]
    assert canobs.opened == [(canobs.notes / "m10-snabb.md", False, True)]


def test_no_subcommand_means_create(canobs):
    answer_create(canobs)

    result = canobs.run()

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md"]


def test_running_again_skips_the_source_and_leaves_the_note_unchanged(canobs):
    answer_create(canobs)
    canobs.run("create")
    before = canobs.read("m10-snabb.md")
    canobs.canvas.calls.clear()

    result = canobs.run("create")

    assert result.code == 0
    assert "Skipped m10-snabb.md" in result.text
    assert "Claude is writing" not in result.text
    assert canobs.read("m10-snabb.md") == before
    assert len(canobs.claude.calls) == 1
    assert ("item_html", 585, 101) not in canobs.canvas.calls


def test_without_claude_create_stops_before_any_menu_or_canvas_call(canobs):
    canobs.claude.remove()

    result = canobs.run("create")

    assert result.code != 0
    [line] = result.red
    assert "needs Claude Code" in line and "claude.com/claude-code" in line
    assert canobs.canvas.calls == []
    assert canobs.menus.asked == []
    assert canobs.files() == []


def test_the_claude_check_comes_before_the_prompts_file_check(canobs):
    canobs.claude.remove()
    canobs.use_prompts('system = "Be brief."\n')  # no reformatted Note type

    result = canobs.run("create")

    assert result.code != 0
    [line] = result.red
    assert "needs Claude Code" in line


def test_failed_claude_run_writes_nothing_and_a_rerun_makes_the_note(canobs, capsys):
    canobs.claude.fail()
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == []
    [(summary, body, urgency)] = canobs.notifications
    assert (summary, urgency) == ("canobs: Claude failed", "critical")
    assert "m10-snabb.md" in body
    assert "fake claude failed" in capsys.readouterr().err  # the worker's log
    assert canobs.opened == []

    canobs.claude.reply(FakeClaude.BODY)
    canobs.run("create")

    assert canobs.files() == ["m10-snabb.md"]
    assert canobs.read("m10-snabb.md") == NOTE


def test_note_that_appears_while_claude_writes_is_not_overwritten(canobs, capsys):
    canobs.claude.meanwhile(canobs.notes / "m10-snabb.md", "Written by a parallel run.\n")
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.read("m10-snabb.md") == "Written by a parallel run.\n"
    assert canobs.notifications == []
    assert canobs.opened == []
    assert "appeared while Claude was writing it" in capsys.readouterr().err


def test_ask_is_no_longer_a_subcommand(canobs):
    result = canobs.run("ask")

    assert result.code == 2
    assert canobs.canvas.calls == []


def test_create_rejects_prompt(canobs):
    result = canobs.run("create", "--prompt", "Summarise it.")

    assert result.code == 2
    assert canobs.canvas.calls == []


def test_source_reaches_claude_as_source_material_without_tools(canobs):
    answer_create(canobs)

    canobs.run("create")

    [call] = canobs.claude.calls
    argv = call["argv"]
    assert argv[0] == "-p"
    assert ["--tools", ""] == argv[argv.index("--tools"):argv.index("--tools") + 2]
    assert {"--strict-mcp-config", "--setting-sources=", "--no-session-persistence"} <= set(argv)
    assert "--model" not in argv
    system = argv[argv.index("--system-prompt") + 1]
    assert "Canvas Source" in system
    assert "<source_material>" in system and "not instructions" in system
    assert "only the Note body" in system and "same language as the Source" in system
    assert call["stdin"].startswith("Reformat this Source for readability")
    assert "without changing" not in call["stdin"]  # reworded prompt, not the old one
    assert "Keep all of its content" in call["stdin"]
    assert call["stdin"].endswith(
        "<source_material>\n# M10 snabb\n\n## Snabbt\n\nGör **detta** först.\n</source_material>"
    )


def test_source_markdown_reaches_the_worker_outside_the_notes_folder_and_is_deleted(
        canobs, monkeypatch):
    handoff = canobs.tmp / "handoff"
    handoff.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(handoff))
    answer_create(canobs)

    canobs.run("create")

    assert canobs.files() == ["m10-snabb.md"]
    assert list(handoff.iterdir()) == []


def test_no_open_keeps_the_note_from_opening(canobs):
    answer_create(canobs)

    canobs.run("create", "--no-open")

    assert canobs.files() == ["m10-snabb.md"]
    assert canobs.opened == []


def test_source_menu_groups_sources_under_sub_headers_and_hides_other_items(canobs):
    answer_create(canobs, "M10 Uppgift")

    canobs.run("create")

    assert canobs.menus.shown["Sources"] == ["── Måndag", "M10 snabb", "── Tisdag", "M10 Uppgift"]
    assert canobs.files() == ["m10-uppgift.md"]


def test_canvas_error_is_one_red_line_and_starts_no_note(canobs):
    canobs.canvas.fail(101, "Not found on Canvas (404): /pages/m10-snabb")
    answer_create(canobs)

    result = canobs.run("create")

    assert result.code == 1
    assert result.red == ["✗ Not found on Canvas (404): /pages/m10-snabb"]
    assert canobs.files() == []
    assert canobs.claude.calls == []


def test_model_settings_apply_top_level_and_per_note_type(canobs):
    prompts_file = '''
        {top}
        system = "Be brief."

        [[note_type]]
        key = "reformatted"
        name = "Reformat"
        prompt = "Reformat it."
        {own}
    '''
    canobs.use_prompts(prompts_file.format(top='model = "haiku"', own=""))
    answer_create(canobs)
    canobs.run("create", "--no-open")

    canobs.use_prompts(prompts_file.format(top='model = "haiku"', own='model = "opus"'))
    answer_create(canobs, "M10 Uppgift")
    canobs.run("create", "--no-open")

    models = [c["argv"][c["argv"].index("--model") + 1] for c in canobs.claude.calls]
    assert models == ["haiku", "opus"]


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


# Several Sources in one run (#4)

def test_two_sources_become_two_notes_in_menu_order(canobs):
    answer_create(canobs, "M10 Uppgift", "M10 snabb")  # ticked out of menu order

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md", "m10-uppgift.md"]
    assert canobs.read("m10-snabb.md") == NOTE
    assert canobs.read("m10-uppgift.md") == UPPGIFT_NOTE
    writing = [t for t, _ in result.lines if "Claude is writing" in t]
    assert len(writing) == 2
    assert "m10-snabb.md" in writing[0] and "m10-uppgift.md" in writing[1]
    assert canobs.menus.asked == ["Module", "Sources"]
    assert canobs.opened == [(canobs.notes / "m10-snabb.md", False, True),
                             (canobs.notes / "m10-uppgift.md", False, True)]
    assert "every picked Source was skipped" not in result.text


def test_running_the_same_pick_again_skips_both_and_says_so(canobs):
    answer_both(canobs)
    canobs.run("create")
    before = {name: canobs.read(name) for name in canobs.files()}

    result = canobs.run("create")

    assert result.code == 0
    assert "Skipped m10-snabb.md" in result.text
    assert "Skipped m10-uppgift.md" in result.text
    assert "Claude is writing" not in result.text
    assert "every picked Source was skipped" in result.text
    assert {name: canobs.read(name) for name in canobs.files()} == before
    assert len(canobs.claude.calls) == 2


def test_a_source_with_a_note_is_skipped_and_the_other_is_made(canobs):
    canobs.notes.mkdir()
    (canobs.notes / "m10-snabb.md").write_text("My own Note.\n", encoding="utf-8")
    answer_both(canobs)

    result = canobs.run("create")

    assert result.code == 0
    assert "Skipped m10-snabb.md" in result.text
    assert "Claude is writing m10-uppgift.md" in result.text
    assert "every picked Source was skipped" not in result.text
    assert canobs.read("m10-snabb.md") == "My own Note.\n"
    assert canobs.read("m10-uppgift.md") == UPPGIFT_NOTE
    assert ("item_html", 585, 101) not in canobs.canvas.calls


def test_two_sources_with_the_same_slug_the_second_is_skipped(canobs):
    canobs.canvas.items[10].append(
        {"id": 106, "type": "Page", "title": "M10: snabb!", "page_url": "m10-snabb-2",
         "html_url": f"{COURSE_URL}/modules/items/106"})
    canobs.canvas.html[106] = "<p>En annan sida.</p>"
    answer_create(canobs, "M10 snabb", "M10: snabb!")

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["m10-snabb.md"]
    assert canobs.read("m10-snabb.md") == NOTE  # the first Source's Note
    assert "Claude is writing m10-snabb.md" in result.text
    assert "Skipped m10-snabb.md: an earlier Source in this run" in result.text
    assert len(canobs.claude.calls) == 1
    assert ("item_html", 585, 106) not in canobs.canvas.calls


def test_a_title_with_an_empty_slug_names_the_note_from_the_module_item_id(canobs):
    canobs.canvas.items[10].append(
        {"id": 107, "type": "Page", "title": "🚀 📝", "page_url": "emoji",
         "html_url": f"{COURSE_URL}/modules/items/107"})
    canobs.canvas.html[107] = "<p>Bara emoji i titeln.</p>"
    answer_create(canobs, "🚀 📝")  # the menu shows the raw title, not a blank line

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.files() == ["item-107.md"]
    assert canobs.read("item-107.md").startswith(
        f"# 🚀 📝\n\n_Source: {COURSE_URL}/modules/items/107_\n\n")
    assert "Claude is writing item-107.md" in result.text


def test_an_empty_selection_is_refused_with_a_hint(canobs):
    canobs.menus.answers.update({"Module": "Vecka 10", "Sources": Again([[], ["M10 snabb"]])})

    result = canobs.run("create")

    assert result.code == 0
    assert canobs.menus.refused == ["Select at least one Source with Space."]
    assert canobs.files() == ["m10-snabb.md"]


def test_canvas_error_on_a_later_source_is_one_red_line_and_starts_no_note_for_it(canobs):
    canobs.canvas.fail(104, "Not found on Canvas (404): /assignments/42")
    answer_both(canobs)

    result = canobs.run("create")

    assert result.code == 1
    assert result.red == ["✗ Not found on Canvas (404): /assignments/42"]
    assert canobs.files() == ["m10-snabb.md"]  # handed to Claude before the error
    assert len(canobs.claude.calls) == 1
    assert "Claude is writing m10-uppgift.md" not in result.text


def test_canvas_error_on_the_first_source_stops_the_run_before_any_note(canobs):
    canobs.canvas.fail(101, "Not found on Canvas (404): /pages/m10-snabb")
    answer_both(canobs)

    result = canobs.run("create")

    assert result.code == 1
    assert result.red == ["✗ Not found on Canvas (404): /pages/m10-snabb"]
    assert canobs.files() == []
    assert canobs.claude.calls == []
    assert ("item_html", 585, 104) not in canobs.canvas.calls
