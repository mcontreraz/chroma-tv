"""Reusable Tkinter widgets for the ChromaTV editor."""

import tkinter as tk
from tkinter import ttk


class CollapsibleSection(ttk.Frame):
    """A dropdown/accordion section: a header button toggles a content frame.

    The content frame is created lazily and packed/unpacked on toggle.
    Use ``section.content`` as the parent for your widgets.
    """

    def __init__(self, parent, title: str, expanded: bool = True, **kwargs):
        super().__init__(parent, **kwargs)
        self._expanded = expanded
        self.header = ttk.Button(
            self, text=("%s  %s" % ("\u25BE" if expanded else "\u25B8", title)),
            command=self.toggle,
            style="Collapsible.TButton",
        )
        self.header.pack(fill="x")
        self.content = ttk.Frame(self, padding=8)
        if expanded:
            self.content.pack(fill="x")

    def toggle(self) -> None:
        self._expanded = not self._expanded
        arrow = "\u25BE" if self._expanded else "\u25B8"
        title = self.header.cget("text").split("  ", 1)[-1]
        self.header.configure(text="%s  %s" % (arrow, title))
        if self._expanded:
            self.content.pack(fill="x", after=self.header)
        else:
            self.content.pack_forget()
