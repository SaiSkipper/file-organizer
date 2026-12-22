from datetime import datetime

import pytest

from file_organizer.renamer import RenameOptions, new_name, plan_rename

from .conftest import make_file


def renames(folder, **options):
    return {op.source.name: op.target.name for op in plan_rename(folder, RenameOptions(**options))}


def test_regex_find_and_replace_with_groups(tmp_path):
    make_file(tmp_path, "IMG_20260314_101500.jpg")
    make_file(tmp_path, "IMG_20260315_090000.jpg")

    result = renames(tmp_path, find=r"IMG_(\d{4})(\d\d)(\d\d)_\d+", replace=r"Photo \1-\2-\3")

    assert result == {"IMG_20260314_101500.jpg": "Photo 2026-03-14.jpg",
                      "IMG_20260315_090000.jpg": "Photo 2026-03-15.jpg"}


def test_template_with_counter_and_date(tmp_path):
    make_file(tmp_path, "b.jpg", modified=datetime(2026, 7, 1, 12))
    make_file(tmp_path, "a.jpg", modified=datetime(2026, 7, 2, 12))

    result = renames(tmp_path, template="Holiday {n:03} {date:%Y-%m-%d}", start=9)

    assert result == {"a.jpg": "Holiday 009 2026-07-02.jpg", "b.jpg": "Holiday 010 2026-07-01.jpg"}


def test_template_can_reuse_the_old_name(tmp_path):
    make_file(tmp_path, "notes.txt")

    assert renames(tmp_path, template="{n}. {name} ({ext})") == {"notes.txt": "1. notes (txt).txt"}


def test_case_and_spaces(tmp_path):
    make_file(tmp_path, "My  Holiday Photo.JPG")

    assert renames(tmp_path, case="lower", spaces="_") == {"My  Holiday Photo.JPG": "my_holiday_photo.jpg"}
    assert renames(tmp_path, case="title") == {}  # already in title case, so nothing to do
    assert renames(tmp_path, case="upper") == {"My  Holiday Photo.JPG": "MY  HOLIDAY PHOTO.JPG"}


def test_only_pattern_limits_files(tmp_path):
    make_file(tmp_path, "a.jpg")
    make_file(tmp_path, "b.png")

    assert renames(tmp_path, case="upper", only="*.JPG") == {"a.jpg": "A.jpg"}


def test_unchanged_files_are_left_out(tmp_path):
    make_file(tmp_path, "keep.txt")
    make_file(tmp_path, "draft-1.txt")

    assert renames(tmp_path, find="draft", replace="final") == {"draft-1.txt": "final-1.txt"}


def test_collisions_get_numbers(tmp_path):
    make_file(tmp_path, "report v1.txt")
    make_file(tmp_path, "report v2.txt")
    make_file(tmp_path, "report.txt")  # not renamed, so its name stays taken

    result = renames(tmp_path, find=r" v\d")

    assert result == {"report v1.txt": "report (2).txt", "report v2.txt": "report (3).txt"}


def test_case_only_rename_is_planned(tmp_path):
    make_file(tmp_path, "photo.jpg")

    assert renames(tmp_path, case="title") == {"photo.jpg": "Photo.jpg"}  # not "Photo (2).jpg"


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"find": "("}, "Invalid regular expression"),
        ({"find": "a", "replace": r"\5"}, "Invalid replacement"),
        ({"template": "{size}"}, "Unknown placeholder"),
        ({"template": "{"}, "Invalid template"),
        ({"find": ".+", "replace": ""}, "empty name"),
        ({"find": "a", "replace": "a/b"}, "not allowed"),
        ({"case": "sideways"}, "case must be"),
    ],
)
def test_invalid_options_raise_clear_errors(tmp_path, options, message):
    make_file(tmp_path, "a.txt")

    with pytest.raises(ValueError, match=message):
        plan_rename(tmp_path, RenameOptions(**options))


def test_is_empty():
    assert RenameOptions().is_empty()
    assert not RenameOptions(case="lower").is_empty()
    assert RenameOptions(only="*.jpg", start=5).is_empty()


def test_title_case_keeps_an_apostrophe_word_together(tmp_path):
    path = make_file(tmp_path, "don't stop the 3rd ALBUM.txt")
    assert new_name(path, 0, RenameOptions(case="title")) == "Don't Stop The 3rd Album.txt"


@pytest.mark.parametrize(("template", "message"), [
    ("CON", "reserved by Windows"), ("y" * 300, "too long"), ("{n[0]}", "Unknown placeholder"),
])
def test_names_that_would_fail_later_are_refused_now(tmp_path, template, message):
    path = make_file(tmp_path, "a.txt")
    with pytest.raises(ValueError, match=message):
        new_name(path, 0, RenameOptions(template=template))


def test_a_long_name_that_stays_does_not_block_the_others(tmp_path):
    path = tmp_path / ("x" * 250 + ".txt")  # not created: Windows may refuse such a long path
    assert new_name(path, 0, RenameOptions(find="abc", replace="d")) == path.name
