"""Desktop app for File Organizer, built with Tkinter (part of the Python standard library).

Start it with:  file-organizer-app   or   python -m file_organizer.gui
"""

from __future__ import annotations

import queue
import sys
import threading
import tkinter as tk
import traceback
from collections import Counter
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .cli import human_size
from .demo import create_demo_folder
from .duplicates import DUPLICATES_FOLDER, DuplicateGroup, find_duplicates, plan_duplicates
from .history import apply, load_history, undo_last
from .planner import STRATEGIES, Operation, plan_organize
from .renamer import CASES, TEMPLATE_HELP, RenameOptions, plan_rename

COLORS = {
    "bg": "#f3f4f6",
    "card": "#ffffff",
    "border": "#e5e7eb",
    "text": "#111827",
    "muted": "#6b7280",
    "accent": "#2563eb",
    "good": "#16a34a",
    "bad": "#dc2626",
}
FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI Semibold", 10)
FONT_TITLE = ("Segoe UI Semibold", 16)

SPACE_OPTIONS = {"Keep spaces": "", "Replace with _": "_", "Replace with -": "-"}
CASE_LABELS = {"keep": "Keep case", "lower": "lowercase", "upper": "UPPERCASE", "title": "Title Case"}


# --------------------------------------------------------------------------- pure helpers


def organize_summary(plan: list[Operation]) -> str:
    if not plan:
        return "This folder has no loose files to organize."
    folders = Counter(op.reason.split("/")[0] for op in plan)
    return f"{len(plan)} files will be sorted into {len(folders)} folders"


def duplicates_summary(groups: list[DuplicateGroup]) -> str:
    if not groups:
        return "No duplicate files found."
    copies = sum(len(g.extras) for g in groups)
    wasted = sum(g.wasted for g in groups)
    return f"{copies} duplicate files in {len(groups)} groups, wasting {human_size(wasted)}"


def rename_options(find: str, replace: str, template: str, case_label: str, spaces_label: str,
                   only: str, start: str) -> RenameOptions:
    """Turn the values typed in the Rename tab into options. Raises ValueError for bad input."""
    try:
        start_number = int(start or 1)
    except ValueError:
        raise ValueError("Start number must be a whole number") from None
    case = next((key for key, label in CASE_LABELS.items() if label == case_label), "keep")
    spaces = SPACE_OPTIONS.get(spaces_label, "")
    return RenameOptions(find=find, replace=replace, template=template, case=case, spaces=spaces,
                         only=only.strip() or "*", start=start_number)


def relative(folder: Path, path: Path) -> str:
    return path.relative_to(folder).as_posix()


# --------------------------------------------------------------------------- widgets


class Table(ttk.Frame):
    """A Treeview with a scrollbar."""

    def __init__(self, master: tk.Misc, columns: list[tuple[str, int, str]], height: int = 14) -> None:
        super().__init__(master)
        names = [name for name, _, _ in columns]
        self.tree = ttk.Treeview(self, columns=names, show="headings", height=height)
        for name, width, anchor in columns:
            self.tree.heading(name, text=name)
            self.tree.column(name, width=width, anchor=anchor, stretch=anchor == "w")
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def set_rows(self, rows: list[tuple[tuple, str | None]]) -> None:
        self.tree.delete(*self.tree.get_children())
        for values, tag in rows:
            self.tree.insert("", "end", values=values, tags=(tag,) if tag else ())


# --------------------------------------------------------------------------- main window


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.folder: Path | None = None
        self.organize_plan: list[Operation] = []
        self.rename_plan: list[Operation] = []
        self.duplicate_groups: list[DuplicateGroup] = []
        self._jobs: queue.Queue = queue.Queue()
        self._rename_after: str | None = None

        root.title("File Organizer")
        root.geometry("1100x760")
        root.minsize(900, 600)
        root.configure(bg=COLORS["bg"])
        self._setup_style()
        self._build()
        self._show(self.welcome)

    # ------------------------------------------------------------------ layout

    def _setup_style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=FONT, background=COLORS["bg"], foreground=COLORS["text"])
        style.configure("Muted.TLabel", foreground=COLORS["muted"])
        style.configure("Error.TLabel", foreground=COLORS["bad"])
        style.configure("Title.TLabel", font=FONT_TITLE)
        style.configure("Folder.TLabel", font=FONT_BOLD)
        style.configure("TButton", padding=(12, 6))
        style.configure("Accent.TButton", background=COLORS["accent"], foreground="white", borderwidth=0)
        style.map("Accent.TButton", background=[("active", "#1d4ed8"), ("disabled", "#93c5fd")],
                  foreground=[("disabled", "#eff6ff")])
        style.configure("Treeview", rowheight=28, background=COLORS["card"], fieldbackground=COLORS["card"])
        style.configure("Treeview.Heading", font=FONT_BOLD, background="#f9fafb", relief="flat")
        style.map("Treeview", background=[("selected", "#dbeafe")], foreground=[("selected", COLORS["text"])])
        style.configure("TNotebook.Tab", padding=(16, 8), font=FONT_BOLD)
        style.map("TNotebook.Tab", background=[("selected", COLORS["card"])])
        style.configure("TRadiobutton", background=COLORS["bg"])

    def _build(self) -> None:
        header = ttk.Frame(self.root, padding=(16, 12, 16, 4))
        header.pack(fill="x")
        ttk.Label(header, text="File Organizer", style="Title.TLabel").pack(side="left")
        self.undo_button = ttk.Button(header, text="↶ Undo last change", command=self.undo, state="disabled")
        self.undo_button.pack(side="right")
        ttk.Button(header, text="Choose folder…", style="Accent.TButton",
                   command=self.choose_folder).pack(side="right", padx=8)

        self.folder_label = ttk.Label(self.root, style="Folder.TLabel", padding=(16, 0, 16, 8))
        self.folder_label.pack(fill="x")

        self.status = tk.StringVar(value="Choose a folder to start")
        ttk.Label(self.root, textvariable=self.status, style="Muted.TLabel",
                  padding=(16, 4)).pack(side="bottom", fill="x")

        self.body = ttk.Frame(self.root, padding=(16, 0, 16, 8))
        self.body.pack(fill="both", expand=True)
        self._build_welcome()
        self._build_tabs()

    def _build_welcome(self) -> None:
        self.welcome = ttk.Frame(self.body)
        inner = ttk.Frame(self.welcome)
        inner.place(relx=0.5, rely=0.42, anchor="center")
        ttk.Label(inner, text="Tidy up a messy folder", style="Title.TLabel").pack()
        ttk.Label(inner, style="Muted.TLabel", justify="center", text=(
            "Sort files into folders by type or date, rename many files at once and find duplicates.\n"
            "You always see a preview first, and every change can be undone."
        )).pack(pady=(6, 18))
        buttons = ttk.Frame(inner)
        buttons.pack()
        ttk.Button(buttons, text="Choose folder…", style="Accent.TButton",
                   command=self.choose_folder).pack(side="left")
        ttk.Button(buttons, text="Try a demo folder", command=self.open_demo).pack(side="left", padx=8)

    def _build_tabs(self) -> None:
        self.tabs = ttk.Notebook(self.body)
        self._build_organize_tab()
        self._build_rename_tab()
        self._build_duplicates_tab()

    def _build_organize_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=12)
        options = ttk.Frame(tab)
        options.pack(fill="x", pady=(0, 10))
        ttk.Label(options, text="Sort files", style="Folder.TLabel").pack(side="left", padx=(0, 12))
        self.strategy = tk.StringVar(value="type")
        for key, label in STRATEGIES.items():
            ttk.Radiobutton(options, text=label, value=key, variable=self.strategy,
                            command=self.refresh_organize).pack(side="left", padx=(0, 14))

        self.organize_table = Table(tab, [("File", 420, "w"), ("Moves to", 300, "w")])
        self.organize_table.pack(fill="both", expand=True)

        footer = ttk.Frame(tab)
        footer.pack(fill="x", pady=(10, 0))
        self.organize_summary = ttk.Label(footer, style="Muted.TLabel")
        self.organize_summary.pack(side="left")
        self.organize_button = ttk.Button(footer, text="Organize files", style="Accent.TButton",
                                          command=self.run_organize)
        self.organize_button.pack(side="right")
        self.tabs.add(tab, text="Organize")

    def _build_rename_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=12)
        form = ttk.Frame(tab)
        form.pack(fill="x")
        for column in (1, 3):
            form.columnconfigure(column, weight=1)

        self.rename_vars = {name: tk.StringVar() for name in ("find", "replace", "template", "only", "start")}
        self.rename_vars["only"].set("*")
        self.rename_vars["start"].set("1")
        self.case_var = tk.StringVar(value=CASE_LABELS["keep"])
        self.spaces_var = tk.StringVar(value="Keep spaces")

        def field(row: int, column: int, label: str, widget: tk.Widget) -> None:
            ttk.Label(form, text=label).grid(row=row, column=column, sticky="w", padx=(0 if column == 0 else 16, 8),
                                             pady=4)
            widget.grid(row=row, column=column + 1, sticky="ew", pady=4)

        field(0, 0, "Find (regex)", ttk.Entry(form, textvariable=self.rename_vars["find"]))
        field(0, 2, "Replace with", ttk.Entry(form, textvariable=self.rename_vars["replace"]))
        field(1, 0, "New name template", ttk.Entry(form, textvariable=self.rename_vars["template"]))
        field(1, 2, "Only files matching", ttk.Entry(form, textvariable=self.rename_vars["only"]))
        field(2, 0, "Letter case", ttk.Combobox(form, textvariable=self.case_var, state="readonly",
                                                 values=[CASE_LABELS[c] for c in CASES]))
        field(2, 2, "Spaces", ttk.Combobox(form, textvariable=self.spaces_var, state="readonly",
                                           values=list(SPACE_OPTIONS)))
        field(3, 0, "Start number at", ttk.Spinbox(form, from_=0, to=99999, width=8,
                                                     textvariable=self.rename_vars["start"]))
        ttk.Label(form, text="Template: " + TEMPLATE_HELP, style="Muted.TLabel").grid(
            row=3, column=2, columnspan=2, sticky="w", padx=(16, 0))

        for var in (*self.rename_vars.values(), self.case_var, self.spaces_var):
            var.trace_add("write", lambda *_: self._schedule_rename_preview())

        self.rename_error = ttk.Label(tab, style="Error.TLabel")
        self.rename_error.pack(fill="x", pady=(6, 4))
        self.rename_table = Table(tab, [("Current name", 420, "w"), ("New name", 420, "w")], height=11)
        self.rename_table.pack(fill="both", expand=True)

        footer = ttk.Frame(tab)
        footer.pack(fill="x", pady=(10, 0))
        self.rename_summary = ttk.Label(footer, style="Muted.TLabel")
        self.rename_summary.pack(side="left")
        self.rename_button = ttk.Button(footer, text="Rename files", style="Accent.TButton", command=self.run_rename)
        self.rename_button.pack(side="right")
        self.tabs.add(tab, text="Rename")

    def _build_duplicates_tab(self) -> None:
        tab = ttk.Frame(self.tabs, padding=12)
        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 10))
        self.scan_button = ttk.Button(top, text="Scan for duplicates", command=self.scan_duplicates)
        self.scan_button.pack(side="left")
        ttk.Label(top, style="Muted.TLabel",
                  text="Compares file contents (not names), including sub-folders.").pack(side="left", padx=12)

        self.duplicates_table = Table(tab, [("Group", 60, "center"), ("File", 520, "w"), ("Size", 100, "e"),
                                            ("Action", 160, "w")])
        self.duplicates_table.tree.tag_configure("keep", foreground=COLORS["good"])
        self.duplicates_table.tree.tag_configure("move", foreground=COLORS["bad"])
        self.duplicates_table.pack(fill="both", expand=True)

        footer = ttk.Frame(tab)
        footer.pack(fill="x", pady=(10, 0))
        self.duplicates_summary = ttk.Label(footer, style="Muted.TLabel",
                                            text="Click “Scan for duplicates” to start.")
        self.duplicates_summary.pack(side="left")
        self.move_duplicates_button = ttk.Button(footer, text=f"Move copies to “{DUPLICATES_FOLDER}”",
                                                 style="Accent.TButton", command=self.run_duplicates,
                                                 state="disabled")
        self.move_duplicates_button.pack(side="right")
        self.tabs.add(tab, text="Duplicates")

    def _show(self, frame: ttk.Frame) -> None:
        for child in (self.welcome, self.tabs):
            child.pack_forget()
        frame.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ folder

    def choose_folder(self) -> None:
        chosen = filedialog.askdirectory(title="Choose a folder to organize", mustexist=True)
        if chosen:
            self.set_folder(Path(chosen))

    def open_demo(self) -> None:
        try:
            self.set_folder(create_demo_folder())
        except OSError as error:
            messagebox.showerror("File Organizer", f"Could not create the demo folder:\n\n{error}")

    def set_folder(self, folder: Path) -> None:
        self.folder = folder.resolve()
        self.folder_label.configure(text=f"📁  {self.folder}")
        self.duplicate_groups = []
        self.duplicates_table.set_rows([])
        self.duplicates_summary.configure(text="Click “Scan for duplicates” to start.")
        self.move_duplicates_button.configure(state="disabled")
        self._show(self.tabs)
        self.refresh_all()

    def refresh_all(self) -> None:
        try:
            self.refresh_organize()
            self.refresh_rename()
        except OSError as error:  # deleted, unplugged or not allowed
            self.status.set(f"Could not read the folder: {error}")
        self._refresh_undo()

    def _refresh_undo(self) -> None:
        try:
            has_history = bool(self.folder and load_history(self.folder))
        except ValueError:
            has_history = False
        self.undo_button.configure(state="normal" if has_history else "disabled")

    # ------------------------------------------------------------------ organize

    def refresh_organize(self) -> None:
        if not self.folder:
            return
        self.organize_plan = plan_organize(self.folder, self.strategy.get())
        self.organize_table.set_rows([
            ((op.source.name, f"{op.reason}/" + ("" if op.target.name == op.source.name
                                                 else f"  (as {op.target.name})")), None)
            for op in self.organize_plan
        ])
        self.organize_summary.configure(text=organize_summary(self.organize_plan))
        self.organize_button.configure(state="normal" if self.organize_plan else "disabled")
        self.status.set(f"{len(self.organize_plan)} loose files in this folder")

    def run_organize(self) -> None:
        label = STRATEGIES[self.strategy.get()].lower()
        self._apply(self.organize_plan, f"Organize {label}", f"Move {len(self.organize_plan)} files into folders?")

    # ------------------------------------------------------------------ rename

    def _schedule_rename_preview(self) -> None:
        """Update the preview shortly after the user stops typing."""
        if self._rename_after:
            self.root.after_cancel(self._rename_after)
        self._rename_after = self.root.after(250, self.refresh_rename)

    def refresh_rename(self) -> None:
        self._rename_after = None
        if not self.folder:
            return
        values = {name: var.get() for name, var in self.rename_vars.items()}
        self.rename_plan = []
        nothing_chosen = False
        try:
            options = rename_options(values["find"], values["replace"], values["template"], self.case_var.get(),
                                     self.spaces_var.get(), values["only"], values["start"])
            nothing_chosen = options.is_empty()
            if not nothing_chosen:
                self.rename_plan = plan_rename(self.folder, options)
            self.rename_error.configure(text="")
        except ValueError as error:
            self.rename_error.configure(text=f"⚠ {error}")

        self.rename_table.set_rows([((op.source.name, op.target.name), None) for op in self.rename_plan])
        if self.rename_plan:
            text = f"{len(self.rename_plan)} files will be renamed"
        elif nothing_chosen:
            text = "Type a pattern or template above to see a preview."
        else:
            text = "" if self.rename_error.cget("text") else "No names would change."
        self.rename_summary.configure(text=text)
        self.rename_button.configure(state="normal" if self.rename_plan else "disabled")

    def run_rename(self) -> None:
        self._apply(self.rename_plan, "Rename files", f"Rename {len(self.rename_plan)} files?")

    # ------------------------------------------------------------------ duplicates

    def scan_duplicates(self) -> None:
        if not self.folder:
            return
        self.scan_button.configure(state="disabled")
        self.root.config(cursor="watch")
        self.status.set("Comparing files…")
        threading.Thread(target=self._scan_worker, args=(self.folder,), daemon=True).start()
        self.root.after(100, self._check_scan)

    def _scan_worker(self, folder: Path) -> None:
        skipped: list[Path] = []
        try:
            self._jobs.put((folder, find_duplicates(folder, skipped), len(skipped)))
        except Exception as error:  # whatever it is, the window must stop waiting and say so
            self._jobs.put((folder, error, 0))

    def _check_scan(self) -> None:
        try:
            folder, payload, skipped = self._jobs.get_nowait()
        except queue.Empty:
            self.root.after(100, self._check_scan)
            return
        self.scan_button.configure(state="normal")
        self.root.config(cursor="")
        if folder != self.folder:  # another folder was opened during the scan
            self.status.set("The scan was for another folder. Scan again for this one.")
            return
        if isinstance(payload, Exception):
            messagebox.showerror("File Organizer", f"Could not read some files:\n\n{payload}")
            return
        self.duplicate_groups = payload
        self._show_duplicates()
        if skipped:
            self.status.set(f"{duplicates_summary(payload)} · {skipped} files could not be compared "
                            "(in use, no permission, or only online)")

    def _show_duplicates(self) -> None:
        assert self.folder is not None
        rows = []
        for number, group in enumerate(self.duplicate_groups, 1):
            rows.append(((number, relative(self.folder, group.keep), human_size(group.size), "Keep (oldest)"), "keep"))
            rows += [((number, relative(self.folder, extra), human_size(group.size),
                       f"Move to {DUPLICATES_FOLDER}"), "move") for extra in group.extras]
        self.duplicates_table.set_rows(rows)
        summary = duplicates_summary(self.duplicate_groups)
        self.duplicates_summary.configure(text=summary)
        self.move_duplicates_button.configure(state="normal" if self.duplicate_groups else "disabled")
        self.status.set(summary)

    def run_duplicates(self) -> None:
        assert self.folder is not None
        plan = plan_duplicates(self.folder, self.duplicate_groups)
        if self._apply(plan, "Move duplicates", f"Move {len(plan)} copies into the “{DUPLICATES_FOLDER}” folder?\n"
                                                 "Nothing is deleted."):
            self.duplicate_groups = []
            self.duplicates_table.set_rows([])
            self.duplicates_summary.configure(text="Copies moved. Scan again to check.")
            self.move_duplicates_button.configure(state="disabled")

    # ------------------------------------------------------------------ apply / undo

    def _apply(self, plan: list[Operation], action: str, question: str) -> bool:
        if not self.folder or not plan or not messagebox.askyesno("File Organizer", question):
            return False
        try:
            count = apply(self.folder, plan, action)
        except (OSError, ValueError) as error:
            messagebox.showerror("File Organizer", f"Nothing was changed because of an error:\n\n{error}")
            self.refresh_all()
            return False
        self.refresh_all()
        self.status.set(f"Done: {count} files changed. Use “Undo last change” to revert.")
        return True

    def undo(self) -> None:
        if not self.folder:
            return
        try:
            batches = load_history(self.folder)
        except ValueError as error:
            messagebox.showerror("File Organizer", str(error))
            return
        if not batches:
            return
        last = batches[-1]
        when = last["time"].replace("T", " at ")
        if not messagebox.askyesno("Undo", f"Undo “{last['action']}” ({len(last['moves'])} files) from {when}?"):
            return
        try:
            result = undo_last(self.folder)
        except (OSError, LookupError, ValueError) as error:
            messagebox.showerror("File Organizer", f"Could not undo:\n\n{error}")
            return
        self.refresh_all()
        note = f" {len(result.missing)} files could not be found." if result.missing else ""
        self.status.set(f"Undone: {result.restored} files put back.{note}")


def show_errors(root: tk.Tk) -> None:
    """Show an unexpected error in the window: the Windows download has no console to print one to."""
    showing = False

    def show(_kind: type[BaseException], error: BaseException, _trace: object) -> None:
        nonlocal showing
        if sys.stderr:
            traceback.print_exception(error)
        if not showing:  # an error that repeats must not pile up windows
            showing = True
            messagebox.showerror("Something went wrong",
                                 f"That did not work because of an unexpected error:\n\n{type(error).__name__}: {error}")
            showing = False

    root.report_callback_exception = show


def main() -> None:
    try:  # sharp text on high-DPI Windows screens; must happen before the window exists
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError, OSError):
        pass
    root = tk.Tk()
    if getattr(sys, "frozen", False):
        root.iconbitmap(default=sys.executable)
    show_errors(root)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
