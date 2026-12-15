"""Proofreader desktop GUI (Tkinter).

Run from source:  python run.py
Packaged on Windows with PyInstaller (see proofreader.spec).

V1 is fully offline: checking happens on this PC, no network calls are
made, and no API keys are requested. The "Optional AI check" button is a
disabled placeholder for the planned hybrid second phase.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))

from proofreader import (  # noqa: E402
    PersonalDictionary,
    SpellingService,
    apply_fix,
    apply_safe_fixes,
    check_text,
    compute_stats,
)
from proofreader.ai import DisabledAIChecker  # noqa: E402
from proofreader.engine import SPELLING, Issue  # noqa: E402
from proofreader.files_io import (  # noqa: E402
    DocumentError,
    build_report,
    read_document,
    write_docx,
    write_txt,
)

NAVY = "#14324f"
TEAL = "#0e7c7b"
LIGHT = "#eef3f7"
HIGHLIGHT = "#ffe08a"
ISSUE_BG = "#fde8e8"

SAMPLE_TEXT = (
    "Paste your text here, or open a .txt, .docx or .pdf file.\n\n"
    "Then click Check. Issues will appear on the right; click one to see "
    "it in the text, then accept or dismiss the suggested fix."
)


class ProofreaderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Proofreader")
        self.root.geometry("1180x720")
        self.root.minsize(860, 540)

        self.personal = PersonalDictionary()
        self.spelling = SpellingService(self.personal.words)
        self.ai_checker = DisabledAIChecker()

        self.issues: list[Issue] = []
        self.checked_text: str | None = None
        self.dismissed_signatures: set = set()
        self.accepted_count = 0
        self.dismissed_count = 0
        self.source_name = "Pasted text"
        self._checking = False

        self._build_style()
        self._build_widgets()
        self.text.insert("1.0", SAMPLE_TEXT)
        self._update_stats()

    # -- layout ------------------------------------------------------------
    def _build_style(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background=LIGHT)
        style.configure("Header.TLabel", background=NAVY, foreground="white",
                        font=("Segoe UI", 16, "bold"), padding=(14, 10))
        style.configure("Sub.TLabel", background=NAVY, foreground="#cfe0ee",
                        font=("Segoe UI", 10), padding=(14, 0))
        style.configure("TLabel", background=LIGHT, font=("Segoe UI", 10))
        style.configure("Small.TLabel", background=LIGHT,
                        font=("Segoe UI", 9), foreground="#44586b")
        style.configure("TButton", font=("Segoe UI", 10), padding=(10, 6))
        style.configure("Accent.TButton", background=TEAL, foreground="white",
                        font=("Segoe UI", 10, "bold"), padding=(12, 7))
        style.configure("Treeview", font=("Segoe UI", 10), rowheight=26)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"),
                        background=NAVY, foreground="white")

    def _build_widgets(self) -> None:
        header = ttk.Frame(self.root)
        header.pack(fill="x")
        ttk.Label(header, text="Proofreader", style="Header.TLabel").pack(
            side="left", fill="x", expand=True)
        ttk.Label(header, text="offline checking  ·  Irish/UK English",
                  style="Sub.TLabel").pack(side="left")

        # Footer first so it stays pinned when the window is resized.
        footer = ttk.Frame(self.root, padding=(10, 6))
        footer.pack(side="bottom", fill="x")
        self.stats_label = ttk.Label(footer, text="", style="Small.TLabel")
        self.stats_label.pack(side="left")
        ai_button = ttk.Button(
            footer, text="Optional AI check — coming later",
            state="disabled")
        ai_button.pack(side="right")
        ttk.Label(
            footer,
            text="V1 is fully offline: your text never leaves this PC.  ",
            style="Small.TLabel").pack(side="right")

        toolbar = ttk.Frame(self.root, padding=10)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Open file…", command=self.open_file).pack(
            side="left")
        self.check_button = ttk.Button(
            toolbar, text="Check", style="Accent.TButton",
            command=self.run_check)
        self.check_button.pack(side="left", padx=8)
        ttk.Button(toolbar, text="Apply all safe fixes",
                   command=self.apply_all_safe).pack(side="left")
        ttk.Button(toolbar, text="Export corrected .txt",
                   command=lambda: self.export_corrected(".txt")).pack(
                       side="left", padx=(16, 0))
        ttk.Button(toolbar, text="Export corrected .docx",
                   command=lambda: self.export_corrected(".docx")).pack(
                       side="left", padx=8)
        ttk.Button(toolbar, text="Export report",
                   command=self.export_report).pack(side="left")
        self.status_label = ttk.Label(toolbar, text="", style="Small.TLabel")
        self.status_label.pack(side="left", padx=12)

        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        left = ttk.Frame(body)
        self.text = tk.Text(left, wrap="word", font=("Segoe UI", 11),
                            undo=True, padx=10, pady=10)
        self.text.tag_configure("issue", background=ISSUE_BG)
        self.text.tag_configure("selected", background=HIGHLIGHT)
        text_scroll = ttk.Scrollbar(left, orient="vertical",
                                    command=self.text.yview)
        self.text.configure(yscrollcommand=text_scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        text_scroll.pack(side="right", fill="y")
        body.add(left, weight=3)

        right = ttk.Frame(body, padding=(10, 0, 0, 0))
        ttk.Label(right, text="Issues", font=("Segoe UI", 11, "bold")).pack(
            anchor="w")
        self.tree = ttk.Treeview(
            right, columns=("category", "issue"), show="headings",
            selectmode="browse", height=14)
        self.tree.heading("category", text="Category")
        self.tree.heading("issue", text="Issue")
        self.tree.column("category", width=130, stretch=False)
        self.tree.column("issue", width=300)
        tree_scroll = ttk.Scrollbar(right, orient="vertical",
                                    command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self.on_issue_selected)
        body.add(right, weight=2)

        detail = ttk.Frame(self.root, padding=(10, 0, 10, 4))
        # Detail sits under the body via a second pack order trick:
        # it was created after body, so re-pack body above it.
        body.pack_forget()
        detail.pack(side="bottom", fill="x")
        body.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        self.detail_label = ttk.Label(
            detail, text="Select an issue to see the explanation and fix.",
            wraplength=760, justify="left")
        self.detail_label.pack(side="left", fill="x", expand=True)
        self.alt_list = tk.Listbox(detail, height=3, width=22,
                                   font=("Segoe UI", 10),
                                   exportselection=False)
        self.alt_list.pack(side="left", padx=8)
        buttons = ttk.Frame(detail)
        buttons.pack(side="left")
        self.accept_button = ttk.Button(
            buttons, text="Accept fix", style="Accent.TButton",
            command=self.accept_selected, state="disabled")
        self.accept_button.pack(fill="x")
        self.dismiss_button = ttk.Button(
            buttons, text="Dismiss", command=self.dismiss_selected,
            state="disabled")
        self.dismiss_button.pack(fill="x", pady=4)
        self.dict_button = ttk.Button(
            buttons, text="Add to dictionary",
            command=self.add_to_dictionary, state="disabled")
        self.dict_button.pack(fill="x")

    # -- text helpers --------------------------------------------------------
    def get_text(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set_text(self, value: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)

    @staticmethod
    def _index(offset: int) -> str:
        return f"1.0+{offset}chars"

    def _update_stats(self) -> None:
        stats = compute_stats(self.get_text())
        self.stats_label.configure(
            text=f"{stats.words} words  ·  {stats.sentences} sentences  ·  "
                 f"avg {stats.average_sentence_length:.1f} words/sentence  ·  "
                 f"{stats.long_sentences} long  ·  "
                 f"Flesch reading ease {stats.flesch_reading_ease:.0f}  ·  "
                 f"{len(self.issues)} issue(s)")

    # -- file opening --------------------------------------------------------
    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Open a document to proofread",
            filetypes=[("Documents", "*.txt *.docx *.pdf"),
                       ("Text", "*.txt"), ("Word", "*.docx"),
                       ("PDF", "*.pdf"), ("All files", "*.*")])
        if not path:
            return
        try:
            content = read_document(path)
        except DocumentError as exc:
            messagebox.showerror("Proofreader", str(exc))
            return
        self.set_text(content)
        self.source_name = Path(path).name
        self.issues = []
        self.checked_text = None
        self.dismissed_signatures = set()
        self.accepted_count = 0
        self.dismissed_count = 0
        self._refresh_issue_list()
        self.status_label.configure(
            text=f"Opened {self.source_name} — original file untouched.")
        self._update_stats()
        self.run_check()

    # -- checking ------------------------------------------------------------
    def run_check(self) -> None:
        if self._checking:
            return
        self._checking = True
        self.check_button.configure(state="disabled", text="Checking…")
        text = self.get_text()
        dismissed = set(self.dismissed_signatures)

        def work() -> None:
            issues = check_text(text, self.spelling, dismissed=dismissed)
            self.root.after(0, lambda: self._check_done(text, issues))

        threading.Thread(target=work, daemon=True).start()

    def _check_done(self, text: str, issues: list[Issue]) -> None:
        self._checking = False
        self.check_button.configure(state="normal", text="Check")
        self.checked_text = text
        self.issues = issues
        self._refresh_issue_list()
        self.status_label.configure(
            text=f"{len(issues)} issue(s) found."
            if issues else "No issues found. Nice and clean.")
        self._update_stats()

    def _refresh_issue_list(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.text.tag_remove("issue", "1.0", "end")
        self.text.tag_remove("selected", "1.0", "end")
        for idx, issue in enumerate(self.issues):
            label = issue.original.replace("\n", " ").strip() or issue.message
            if len(label) > 42:
                label = label[:41] + "…"
            self.tree.insert("", "end", iid=str(idx),
                             values=(issue.category, label))
            if issue.end > issue.start:
                self.text.tag_add("issue", self._index(issue.start),
                                  self._index(issue.end))
        self._clear_detail()

    def _clear_detail(self) -> None:
        self.detail_label.configure(
            text="Select an issue to see the explanation and fix.")
        self.alt_list.delete(0, "end")
        for button in (self.accept_button, self.dismiss_button,
                       self.dict_button):
            button.configure(state="disabled")

    def selected_issue(self) -> Issue | None:
        selection = self.tree.selection()
        if not selection:
            return None
        idx = int(selection[0])
        return self.issues[idx] if 0 <= idx < len(self.issues) else None

    def on_issue_selected(self, _event=None) -> None:
        issue = self.selected_issue()
        if issue is None:
            return
        self.text.tag_remove("selected", "1.0", "end")
        if issue.end > issue.start:
            self.text.tag_add("selected", self._index(issue.start),
                              self._index(issue.end))
            self.text.see(self._index(issue.start))
        detail = issue.message
        if issue.excerpt:
            detail += f"\n\n“{issue.excerpt}”"
        self.detail_label.configure(text=detail)
        self.alt_list.delete(0, "end")
        for alt in issue.alternatives:
            self.alt_list.insert("end", alt if alt else "(remove)")
        if issue.alternatives:
            self.alt_list.selection_set(0)
        self.accept_button.configure(
            state="normal" if issue.suggestion is not None else "disabled")
        self.dismiss_button.configure(state="normal")
        self.dict_button.configure(
            state="normal" if issue.category == SPELLING else "disabled")

    # -- applying fixes --------------------------------------------------------
    def _text_changed_since_check(self) -> bool:
        if self.checked_text is None or self.get_text() != self.checked_text:
            messagebox.showinfo(
                "Proofreader",
                "The text has changed since the last check. "
                "Click Check first so fixes land in the right place.")
            return True
        return False

    def accept_selected(self) -> None:
        issue = self.selected_issue()
        if issue is None or issue.suggestion is None:
            return
        if self._text_changed_since_check():
            return
        replacement = issue.suggestion
        selection = self.alt_list.curselection()
        if selection and issue.alternatives:
            replacement = issue.alternatives[selection[0]]
        self.set_text(apply_fix(self.get_text(), issue, replacement))
        self.accepted_count += 1
        self.run_check()

    def dismiss_selected(self) -> None:
        issue = self.selected_issue()
        if issue is None:
            return
        self.dismissed_signatures.add(issue.signature)
        self.dismissed_count += 1
        self.issues = [i for i in self.issues
                       if i.signature not in self.dismissed_signatures]
        self._refresh_issue_list()
        self._update_stats()

    def add_to_dictionary(self) -> None:
        issue = self.selected_issue()
        if issue is None or issue.category != SPELLING:
            return
        word = issue.original.strip()
        if self.personal.add(word):
            self.spelling.add_personal_word(word)
            self.status_label.configure(
                text=f"“{word}” added to your personal dictionary.")
        self.run_check()

    def apply_all_safe(self) -> None:
        if not self.issues:
            messagebox.showinfo("Proofreader",
                                "No issues yet — click Check first.")
            return
        if self._text_changed_since_check():
            return
        corrected, count = apply_safe_fixes(self.get_text(), self.issues)
        if count == 0:
            messagebox.showinfo(
                "Proofreader",
                "No safe automatic fixes in the current issue list. "
                "The remaining issues need your judgement.")
            return
        self.set_text(corrected)
        self.accepted_count += count
        self.status_label.configure(text=f"Applied {count} safe fix(es).")
        self.run_check()

    # -- exporting -------------------------------------------------------------
    def export_corrected(self, suffix: str) -> None:
        path = filedialog.asksaveasfilename(
            title="Export corrected document",
            defaultextension=suffix,
            initialfile=f"corrected{suffix}",
            filetypes=[("Word document", "*.docx")] if suffix == ".docx"
            else [("Text file", "*.txt")])
        if not path:
            return
        if suffix == ".docx":
            write_docx(path, self.get_text())
        else:
            write_txt(path, self.get_text())
        self.status_label.configure(text=f"Exported {Path(path).name}.")

    def export_report(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export proofreading report",
            defaultextension=".md",
            initialfile="proofreading-report.md",
            filetypes=[("Markdown", "*.md"), ("Text file", "*.txt")])
        if not path:
            return
        report = build_report(self.source_name,
                              compute_stats(self.get_text()), self.issues,
                              accepted=self.accepted_count,
                              dismissed=self.dismissed_count)
        write_txt(path, report)
        self.status_label.configure(text=f"Exported {Path(path).name}.")


def main() -> None:
    root = tk.Tk()
    ProofreaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
