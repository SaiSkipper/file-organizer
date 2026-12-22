import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from file_organizer.categories import OTHER, Rules
from file_organizer.planner import free_name, list_files, plan_organize

from .conftest import make_file


@pytest.mark.parametrize(
    ("name", "category"),
    [("a.JPG", "Images"), ("b.pdf", "Documents"), ("c.xlsx", "Spreadsheets"), ("d.mp3", "Audio"),
     ("e.tar.gz", "Archives"), ("f.py", "Code"), ("g.exe", "Installers"), ("h.xyz", OTHER), ("README", OTHER)],
)
def test_default_categories(name, category):
    assert Rules().category_for(Path(name)) == category


def test_custom_rules_from_json(tmp_path):
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(json.dumps({"Books": ["epub", ".MOBI"], "Data": [".csv"]}), encoding="utf-8")

    rules = Rules.from_json(rules_file)

    assert rules.category_for(Path("novel.epub")) == "Books"  # moved out of Documents
    assert rules.category_for(Path("novel.mobi")) == "Books"
    assert rules.category_for(Path("table.csv")) == "Data"
    assert rules.category_for(Path("photo.png")) == "Images"  # defaults still apply


@pytest.mark.parametrize("content", ["not json", '["a list"]', '{"Books": ".epub"}', '{"": [".x"]}'])
def test_bad_rules_file(tmp_path, content):
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(content, encoding="utf-8")

    with pytest.raises(ValueError):
        Rules.from_json(rules_file)


def test_list_files_skips_folders_hidden_and_system_files(messy):
    assert [p.name for p in list_files(messy)] == ["data.csv", "mystery.xyz", "photo.jpg", "Report.PDF", "song.mp3"]


def test_free_name_adds_a_number():
    assert free_name("a.txt", set()) == "a.txt"
    assert free_name("a.txt", {"a.txt"}) == "a (2).txt"
    assert free_name("A.TXT", {"a.txt", "a (2).txt"}) == "A (3).TXT"


def test_organize_by_type(messy):
    plan = {op.source.name: op for op in plan_organize(messy, "type")}

    assert plan["photo.jpg"].target == messy / "Images" / "photo.jpg"
    assert plan["Report.PDF"].target == messy / "Documents" / "Report.PDF"
    assert plan["mystery.xyz"].reason == "Other"
    assert len(plan) == 5


def test_organize_by_date_and_by_type_then_year(messy):
    by_date = {op.source.name: op.reason for op in plan_organize(messy, "date")}
    by_type_year = {op.source.name: op.reason for op in plan_organize(messy, "type-date")}

    assert by_date["photo.jpg"] == "2026/03 March"
    assert by_date["Report.PDF"] == "2025/12 December"
    assert by_type_year["photo.jpg"] == "Images/2026"
    assert by_type_year["Report.PDF"] == "Documents/2025"


def test_organize_never_overwrites(tmp_path):
    make_file(tmp_path, "Images/photo.jpg", "already there")
    make_file(tmp_path, "photo.jpg", "new")
    make_file(tmp_path, "PHOTO (2).jpg", "another")

    targets = sorted(op.target.name for op in plan_organize(tmp_path, "type"))

    assert targets == ["PHOTO (2).jpg", "photo (3).jpg"]


def test_unknown_strategy(messy):
    with pytest.raises(ValueError):
        plan_organize(messy, "colour")


def test_empty_folder(tmp_path):
    assert plan_organize(tmp_path) == []


def test_rules_add_to_a_folder_that_exists(tmp_path):
    rules_file = tmp_path / "rules.json"
    rules_file.write_text('{"images": [".fig"], "Work/Invoices": [".pdf"]}', encoding="utf-8-sig")  # with a BOM

    rules = Rules.from_json(rules_file)

    assert rules.category_for(Path("a.fig")) == rules.category_for(Path("a.jpg")) == "Images"
    assert rules.category_for(Path("a.pdf")) == "Work/Invoices"


@pytest.mark.parametrize("name", ["../out", "a/../../b", "C:/x", "/etc", "a:b", "CON", "x" * 300])
def test_rules_cannot_send_files_elsewhere(tmp_path, name):
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(json.dumps({name: [".psd"]}), encoding="utf-8")

    with pytest.raises(ValueError, match="folder name"):
        Rules.from_json(rules_file)


def test_unfinished_downloads_are_left_alone(tmp_path):
    for name in ("movie.mp4.crdownload", "song.mp3.part", "a.jpg"):
        make_file(tmp_path, name)
    assert [p.name for p in list_files(tmp_path)] == ["a.jpg"]


@pytest.mark.skipif(sys.platform != "win32", reason="the hidden attribute exists only on Windows")
def test_files_marked_hidden_in_windows_are_left_alone(tmp_path):
    make_file(tmp_path, "secret.jpg")
    subprocess.run(["attrib", "+h", str(tmp_path / "secret.jpg")], check=True)
    assert list_files(tmp_path) == []


def test_numbers_in_names_sort_as_numbers(tmp_path):
    for name in ("photo10.jpg", "photo2.jpg", "1.jpg", "photo1.jpg", "photo.jpg"):
        make_file(tmp_path, name)
    assert [p.name for p in list_files(tmp_path)] == ["1.jpg", "photo.jpg", "photo1.jpg", "photo2.jpg", "photo10.jpg"]


def test_a_date_before_1970(tmp_path):
    path = make_file(tmp_path, "old.jpg")
    os.utime(path, (-86_400 * 400, -86_400 * 400))
    [op] = plan_organize(tmp_path, "type-date")
    assert op.reason == "Images/1968"
