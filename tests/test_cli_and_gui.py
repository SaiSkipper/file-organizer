import pytest

from file_organizer.cli import EXIT_ERROR, EXIT_OK, human_size, main
from file_organizer.gui import CASE_LABELS, duplicates_summary, organize_summary, rename_options
from file_organizer.planner import plan_organize

from .conftest import make_file, names

# --------------------------------------------------------------------------- command line


def test_organize_dry_run_changes_nothing(messy, capsys):
    before = names(messy)

    assert main(["organize", str(messy), "--dry-run"]) == EXIT_OK

    assert names(messy) == before
    out = capsys.readouterr().out
    assert "5 file(s) will be moved" in out and "Images/" in out and "Dry run" in out


def test_organize_then_undo(messy, capsys):
    before = names(messy)

    assert main(["organize", str(messy), "--by", "type-date", "--yes"]) == EXIT_OK
    assert "Images/2026/photo.jpg" in names(messy)

    main(["history", str(messy)])
    assert "Organize by type, then year" in capsys.readouterr().out

    assert main(["undo", str(messy)]) == EXIT_OK
    assert names(messy) == before
    assert "5 file(s) put back" in capsys.readouterr().out


def test_confirmation_can_be_declined(messy, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    before = names(messy)

    main(["organize", str(messy)])

    assert names(messy) == before
    assert "Cancelled" in capsys.readouterr().out


def test_rename_command(tmp_path, capsys):
    make_file(tmp_path, "My File.TXT")

    assert main(["rename", str(tmp_path), "--case", "lower", "--spaces", "-", "-y"]) == EXIT_OK

    assert names(tmp_path) == {"my-file.txt"}


def test_rename_needs_an_option(tmp_path, capsys):
    assert main(["rename", str(tmp_path)]) == EXIT_ERROR
    assert "give at least one" in capsys.readouterr().err


def test_rename_reports_bad_regex(tmp_path, capsys):
    make_file(tmp_path, "a.txt")

    assert main(["rename", str(tmp_path), "--find", "[", "-y"]) == EXIT_ERROR
    assert "Invalid regular expression" in capsys.readouterr().err


def test_duplicates_command(tmp_path, capsys):
    make_file(tmp_path, "a.txt", "same")
    make_file(tmp_path, "b.txt", "same")

    main(["duplicates", str(tmp_path)])
    assert "1 duplicate file(s)" in capsys.readouterr().out
    assert names(tmp_path) == {"a.txt", "b.txt"}

    main(["duplicates", str(tmp_path), "--move", "-y"])
    assert len(names(tmp_path) & {"Duplicates/a.txt", "Duplicates/b.txt"}) == 1


def test_errors(tmp_path, capsys):
    assert main(["organize", str(tmp_path / "missing")]) == EXIT_ERROR
    assert main(["undo", str(tmp_path)]) == EXIT_ERROR
    assert "nothing to undo" in capsys.readouterr().err


@pytest.mark.parametrize(("size", "text"), [(0, "0 B"), (1536, "1.5 KB"), (5 * 1024**3, "5.0 GB")])
def test_human_size(size, text):
    assert human_size(size) == text


# --------------------------------------------------------------------------- desktop app


def test_summaries(messy, tmp_path):
    assert organize_summary(plan_organize(messy)) == "5 files will be sorted into 5 folders"
    assert organize_summary([]) == "This folder has no loose files to organize."
    assert duplicates_summary([]) == "No duplicate files found."


def test_rename_options_from_form():
    options = rename_options("a", "b", "", CASE_LABELS["lower"], "Replace with _", "", "7")

    assert (options.find, options.replace, options.case, options.spaces, options.only, options.start) == (
        "a", "b", "lower", "_", "*", 7)
    with pytest.raises(ValueError):
        rename_options("", "", "", "Keep case", "Keep spaces", "*", "seven")


def test_window_preview_and_apply(messy, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    root.withdraw()
    monkeypatch.setattr("tkinter.messagebox.askyesno", lambda *args, **kwargs: True)

    from file_organizer.gui import App

    try:
        app = App(root)
        app.set_folder(messy)
        assert len(app.organize_table.tree.get_children()) == 5

        app.rename_vars["find"].set("(")
        app.refresh_rename()
        assert "Invalid regular expression" in app.rename_error.cget("text")

        app.run_organize()
        assert "Images/photo.jpg" in names(messy)
        assert str(app.undo_button.cget("state")) == "normal"

        app.undo()
        assert "photo.jpg" in names(messy)
    finally:
        root.destroy()


def test_an_unexpected_error_is_shown_once(monkeypatch):
    import types

    from file_organizer import gui as module

    shown = []
    window = types.SimpleNamespace()
    module.show_errors(window)
    error = ValueError("odd file")

    def showerror(title, text):
        shown.append(text)
        window.report_callback_exception(ValueError, error, None)  # it repeats while the message is open

    monkeypatch.setattr(module.messagebox, "showerror", showerror)
    window.report_callback_exception(ValueError, error, None)
    assert len(shown) == 1 and "ValueError: odd file" in shown[0]
