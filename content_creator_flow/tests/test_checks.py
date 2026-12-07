"""The checks on what the agents write: plain functions, so they are tested with plain inputs."""

import pytest

from content_creater_flow.flows import checks
from content_creater_flow.models import Scene, Storyboard


def words(n: int, word: str = "word") -> str:
    return " ".join([word] * n)


def scene(number, narration="some narration", seconds=30, direction="a view", keywords=("a",)):
    return Scene(number=number, narration=narration, visual_direction=direction, footage_keywords=list(keywords), duration_seconds=seconds)


# ---- the script ----------------------------------------------------------------------------


@pytest.mark.parametrize("count,ok", [(150, True), (128, True), (172, True), (127, False), (173, False), (0, False)])
def test_a_one_minute_script_may_be_within_15_percent_of_150_words(count, ok):
    assert (checks.check_script(words(count), 1) == []) is ok


def test_the_problem_says_which_way_to_go_and_by_how_much():
    short = checks.check_script(words(100), 2)[0]
    assert "100 words" in short and "about 300" in short and "Add about 200" in short
    long = checks.check_script(words(400), 2)[0]
    assert "Cut about 100" in long
    assert checks.check_script("", 2) == ["The script is empty."]


def test_punctuation_and_headings_do_not_change_the_word_count():
    script = "## Hook\n" + "Hello, world! " * 75  # 150 words plus one heading word
    assert checks.check_script(script, 1) == []


# ---- the storyboard ------------------------------------------------------------------------

SCRIPT = words(150, "alpha")


def good_board():
    half = words(75, "alpha")
    return Storyboard(scenes=[scene(1, half, 30), scene(2, half, 30)])


def test_a_good_storyboard_has_no_problems():
    assert checks.check_storyboard(good_board(), SCRIPT, 1) == []


def test_missing_parts_name_the_scenes():
    board = Storyboard(scenes=[scene(1, words(75, "alpha"), 30), scene(2, "", 30, direction="", keywords=())])
    problems = " | ".join(checks.check_storyboard(board, SCRIPT, 1))
    assert "Scene(s) 2 have no narration" in problems
    assert "Scene(s) 2 have no visual direction" in problems
    assert "Scene(s) 2 have no footage keywords" in problems


def test_scene_numbers_must_run_in_order():
    board = Storyboard(scenes=[scene(1, words(75, "alpha")), scene(3, words(75, "alpha"))])
    assert "run 1 to 2 in order; they are 1, 3" in checks.check_storyboard(board, SCRIPT, 1)[0]


def test_durations_must_add_up_to_the_length():
    board = Storyboard(scenes=[scene(1, words(75, "alpha"), 10), scene(2, words(75, "alpha"), 10)])
    assert "add up to 20 seconds, but the video should run about 60" in checks.check_storyboard(board, SCRIPT, 1)[0]


def test_dropping_lines_of_the_script_is_caught():
    board = Storyboard(scenes=[scene(1, words(40, "alpha"), 30), scene(2, words(10, "alpha"), 30)])
    problem = checks.check_storyboard(board, SCRIPT, 1)[0]
    assert "covers only 33%" in problem and "word for word" in problem


def test_an_empty_storyboard():
    assert checks.check_storyboard(Storyboard(scenes=[]), SCRIPT, 1) == ["The storyboard has no scenes."]


# ---- the package ---------------------------------------------------------------------------

PACKAGE = """# Package

## Best title
**{title}** - clear and honest

## Description
A hook.

## Tags
{tags}

## Thumbnail concept
A blue sky
"""


def test_a_good_package_passes():
    assert checks.check_package(PACKAGE.format(title="Why Is the Sky Blue?", tags="sky, science, kids, light, colour, physics")) == []


def test_a_long_title_and_too_few_tags_are_reported():
    problems = checks.check_package(PACKAGE.format(title="x" * 70, tags="one, two"))
    assert "70 characters; keep it under 60" in problems[0] and "Only 2 tag(s)" in problems[1]


def test_tags_as_a_bullet_list_are_counted():
    tags = "\n".join(f"- tag{i}" for i in range(6))
    assert checks.check_package(PACKAGE.format(title="Short", tags=tags)) == []


def test_when_it_cannot_find_a_title_or_tags_it_says_nothing():
    assert checks.check_package("Just some free text with no headings at all.") == []
    assert checks.check_package("") == []


# ---- the dispatcher and the notes ----------------------------------------------------------


def test_check_step_picks_the_right_check_and_ignores_research():
    assert checks.check_step("research", "anything", script="", minutes=1) == []
    assert checks.check_step("script", words(10), script="", minutes=1)
    assert checks.check_step("storyboard", good_board(), script=SCRIPT, minutes=1) == []
    assert checks.check_step("packaging", "", script="", minutes=1) == []


def test_revision_notes_list_the_problems_and_include_the_earlier_attempt():
    notes = checks.revision_notes(["Too short.", "No hook."], "my old draft")
    assert "- Too short." in notes and "- No hook." in notes and "my old draft" in notes and notes.startswith("REVISION")


def test_a_very_long_earlier_attempt_is_cut():
    notes = checks.revision_notes(["x"], "y" * 50_000)
    assert len(notes) < 13_000 and "(cut)" in notes
