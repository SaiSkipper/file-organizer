import json
import os
from datetime import datetime
from pathlib import Path

import pytest

from file_organizer import duplicates
from file_organizer.demo import MARKER, create_demo_folder
from file_organizer.duplicates import DUPLICATES_FOLDER, find_duplicates, plan_duplicates
from file_organizer.history import apply, history_path, load_history, move_all, undo_last
from file_organizer.planner import Operation, plan_organize
from file_organizer.renamer import RenameOptions, plan_rename

from .conftest import make_file, names

# --------------------------------------------------------------------------- duplicates


def test_finds_identical_content_with_different_names(tmp_path):
    make_file(tmp_path, "original.jpg", "same", datetime(2025, 1, 1))
    make_file(tmp_path, "copy.jpg", "same", datetime(2026, 1, 1))
    make_file(tmp_path, "nested/another copy.jpg", "same", datetime(2026, 2, 1))
    make_file(tmp_path, "same size.jpg", "SAME")  # same size, different content
    make_file(tmp_path, "empty1.txt", "")
    make_file(tmp_path, "empty2.txt", "")  # empty files are ignored

    groups = find_duplicates(tmp_path)

    assert len(groups) == 1
    assert groups[0].keep.name == "original.jpg"  # the oldest is kept
    assert sorted(p.name for p in groups[0].extras) == ["another copy.jpg", "copy.jpg"]
    assert groups[0].wasted == 8


def test_duplicates_folder_and_hidden_files_are_ignored(tmp_path):
    make_file(tmp_path, "a.txt", "data")
    make_file(tmp_path, f"{DUPLICATES_FOLDER}/a.txt", "data")
    make_file(tmp_path, ".git/a.txt", "data")

    assert find_duplicates(tmp_path) == []


def test_plan_duplicates_moves_extras_without_overwriting(tmp_path):
    make_file(tmp_path, "a.txt", "data", datetime(2025, 1, 1))
    make_file(tmp_path, "sub/a.txt", "data", datetime(2026, 1, 1))
    make_file(tmp_path, f"{DUPLICATES_FOLDER}/a.txt", "older leftover")

    plan = plan_duplicates(tmp_path, find_duplicates(tmp_path))

    assert [(op.source.relative_to(tmp_path).as_posix(), op.target.name) for op in plan] == [("sub/a.txt", "a (2).txt")]
    assert plan[0].reason == "same as a.txt"


# --------------------------------------------------------------------------- apply & undo


def test_apply_and_undo_organize(messy):
    before = names(messy)

    count = apply(messy, plan_organize(messy), "Organize by file type")

    assert count == 5
    assert "Images/photo.jpg" in names(messy) and "photo.jpg" not in names(messy)
    batch = load_history(messy)[0]
    assert batch["action"] == "Organize by file type"
    assert ["photo.jpg", "Images/photo.jpg"] in batch["moves"]

    result = undo_last(messy)

    assert result.restored == 5 and result.missing == []
    assert names(messy) == before
    assert not (messy / "Images").exists()  # empty folders created by organize are removed
    assert (messy / "Projects").exists()  # folders that were there before stay
    assert not history_path(messy).exists()


def test_undo_goes_back_one_step_at_a_time(tmp_path):
    make_file(tmp_path, "a.jpg")
    apply(tmp_path, plan_rename(tmp_path, RenameOptions(case="upper")), "Rename files")
    apply(tmp_path, plan_organize(tmp_path), "Organize")

    assert undo_last(tmp_path).action == "Organize"
    assert names(tmp_path) == {"A.jpg"}
    assert undo_last(tmp_path).action == "Rename files"
    assert names(tmp_path) == {"a.jpg"}
    with pytest.raises(LookupError):
        undo_last(tmp_path)


def test_undo_reports_files_that_disappeared(tmp_path):
    make_file(tmp_path, "a.jpg")
    make_file(tmp_path, "b.jpg")
    apply(tmp_path, plan_organize(tmp_path), "Organize")
    (tmp_path / "Images" / "b.jpg").unlink()

    result = undo_last(tmp_path)

    assert result.restored == 1 and result.missing == ["Images/b.jpg"]
    assert names(tmp_path) == {"a.jpg"}


def test_case_only_rename_and_swap(tmp_path):
    make_file(tmp_path, "photo.jpg", "1")
    make_file(tmp_path, "x.txt", "x")
    make_file(tmp_path, "y.txt", "y")

    move_all([(tmp_path / "photo.jpg", tmp_path / "Photo.jpg"),
              (tmp_path / "x.txt", tmp_path / "y.txt"), (tmp_path / "y.txt", tmp_path / "x.txt")])

    assert "Photo.jpg" in [p.name for p in tmp_path.iterdir()]
    assert (tmp_path / "y.txt").read_text() == "x" and (tmp_path / "x.txt").read_text() == "y"


def test_failed_move_puts_everything_back(tmp_path):
    make_file(tmp_path, "a.txt", "a")
    make_file(tmp_path, "b.txt", "b")
    make_file(tmp_path, "taken.txt", "do not overwrite")

    with pytest.raises(FileExistsError):
        apply(tmp_path, [Operation(tmp_path / "a.txt", tmp_path / "new.txt"),
                         Operation(tmp_path / "b.txt", tmp_path / "taken.txt")], "Broken")

    assert {p.name: p.read_text() for p in tmp_path.iterdir()} == {
        "a.txt": "a", "b.txt": "b", "taken.txt": "do not overwrite"}
    assert load_history(tmp_path) == []


def test_damaged_history_file(tmp_path):
    history_path(tmp_path).write_text("{not json", encoding="utf-8")

    with pytest.raises(ValueError, match="damaged"):
        undo_last(tmp_path)


def test_history_is_plain_json(tmp_path):
    make_file(tmp_path, "a.mp3")
    apply(tmp_path, plan_organize(tmp_path), "Organize")

    data = json.loads(history_path(tmp_path).read_text(encoding="utf-8"))
    assert data[0]["moves"] == [["a.mp3", "Audio/a.mp3"]]


# --------------------------------------------------------------------------- demo


def test_demo_folder_is_recreated_but_never_replaces_other_folders(tmp_path):
    demo = create_demo_folder(tmp_path / "demo")
    (demo / "extra.txt").write_text("added later")

    create_demo_folder(demo)

    assert (demo / MARKER).exists() and not (demo / "extra.txt").exists()
    assert len(find_duplicates(demo)) == 3

    (tmp_path / "mine").mkdir()
    with pytest.raises(FileExistsError):
        create_demo_folder(tmp_path / "mine")


@pytest.mark.parametrize("escape", ["../outside.txt", "sub/../../outside.txt"])
def test_undo_refuses_a_history_that_points_outside_the_folder(tmp_path, escape):
    # The history file sits in the folder, so a shared folder can bring a doctored one.
    folder = tmp_path / "shared"
    folder.mkdir()
    make_file(folder, "inside.txt")
    outside = tmp_path / "outside.txt"
    history_path(folder).write_text(json.dumps([{"time": "2026-12-01T10:00:00", "action": "organize",
                                                 "moves": [[escape, "inside.txt"]]}]), encoding="utf-8")

    with pytest.raises(ValueError):
        undo_last(folder)

    assert (folder / "inside.txt").exists() and not outside.exists()


def test_undo_refuses_an_absolute_path_in_the_history(tmp_path):
    folder = tmp_path / "shared"
    folder.mkdir()
    victim = make_file(tmp_path, "victim.txt")
    history_path(folder).write_text(json.dumps([{"time": "2026-12-01T10:00:00", "action": "organize",
                                                 "moves": [["stolen.txt", victim.as_posix()]]}]), encoding="utf-8")

    with pytest.raises(ValueError):
        undo_last(folder)

    assert victim.exists() and not (folder / "stolen.txt").exists()


@pytest.mark.parametrize("content", ["{oops", '{"a": 1}', '[{"time": 1}]', '[{"time": "", "action": "", "moves": [["a"]]}]'])
def test_nothing_moves_when_the_history_is_damaged(tmp_path, content):
    make_file(tmp_path, "a.jpg")
    history_path(tmp_path).write_text(content, encoding="utf-8")

    with pytest.raises(ValueError, match="damaged"):
        apply(tmp_path, plan_organize(tmp_path), "Organize")

    assert names(tmp_path) == {"a.jpg"}


def test_files_called_like_the_folders(tmp_path):
    before = {"Images", "Other", "Documents", "a.jpg", "b.pdf"}
    for name in before:
        make_file(tmp_path, name, name)

    apply(tmp_path, plan_organize(tmp_path), "Organize")
    assert names(tmp_path) == {"Other/Images", "Other/Other", "Other/Documents", "Images/a.jpg", "Documents/b.pdf"}

    assert undo_last(tmp_path).missing == []
    assert {name: (tmp_path / name).read_text() for name in names(tmp_path)} == {name: name for name in before}


def test_a_failed_move_leaves_no_folders_and_no_history(tmp_path, monkeypatch):
    for name in ("a.jpg", "b.pdf", "c.mp3"):
        make_file(tmp_path, name)
    plan = plan_organize(tmp_path)
    real = Path.rename

    def rename(self, target):
        if self.name == "c.mp3":
            raise PermissionError("in use")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(PermissionError):
        apply(tmp_path, plan, "Organize")

    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.jpg", "b.pdf", "c.mp3"]


def test_an_action_cut_short_can_be_undone(tmp_path, monkeypatch):
    before = {f"{n}.jpg" for n in range(6)}
    for name in before:
        make_file(tmp_path, name)
    plan = plan_organize(tmp_path)
    real, moves = Path.rename, []

    def rename(self, target):
        if len(moves) == 3:
            raise KeyboardInterrupt  # not an OSError, so nothing is put back: like the program being killed
        moves.append(target)
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(KeyboardInterrupt):
        apply(tmp_path, plan, "Organize")
    monkeypatch.undo()
    assert names(tmp_path) != before

    result = undo_last(tmp_path)

    assert names(tmp_path) == before
    assert (result.restored, result.missing) == (3, [])


def test_a_file_that_cannot_be_read_does_not_stop_the_search(tmp_path, monkeypatch):
    for name in ("a", "b", "locked"):
        make_file(tmp_path, name, "same")
    real = duplicates.file_hash

    def file_hash(path):
        if path.name == "locked":
            raise PermissionError("in use")
        return real(path)

    monkeypatch.setattr(duplicates, "file_hash", file_hash)
    skipped = []
    [group] = find_duplicates(tmp_path, skipped)

    assert {p.name for p in group.files} == {"a", "b"}
    assert [p.name for p in skipped] == ["locked"]


def test_two_names_of_one_file_are_not_duplicates(tmp_path):
    make_file(tmp_path, "a.jpg", "data")
    os.link(tmp_path / "a.jpg", tmp_path / "b.jpg")
    assert find_duplicates(tmp_path) == []
