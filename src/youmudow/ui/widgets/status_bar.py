"""Status bar widget for YouMuDow."""

import tkinter as tk

from youmudow.i18n import t
from youmudow.ui.protocols import MainWindowProtocol
from youmudow.ui.styles.constants import FONT, SPACING, _c
from youmudow.ui.typed import setattr_any


class StatusBar(tk.Frame):
    def __init__(self, parent: tk.Widget, main_window: MainWindowProtocol) -> None:
        super().__init__(parent, bg=_c("surface"))
        self._mw = main_window
        setattr_any(self, "_bg_key", "surface")
        self.grid(row=1, column=0, sticky="ew", padx=SPACING["xl"], pady=(0, SPACING["sm"]))
        self.columnconfigure(0, weight=1)

        self._status_var = tk.StringVar(value=t("Ready"))
        self._status_label = tk.Label(
            self,
            textvariable=self._status_var,
            bg=_c("surface"),
            fg=_c("text_secondary"),
            font=FONT["small"],
            anchor="w",
        )
        self._status_label.grid(row=0, column=0, sticky="w")

        progress_frame = tk.Frame(self, bg=_c("surface"), height=4)
        setattr_any(progress_frame, "_bg_key", "surface")
        progress_frame.grid(row=1, column=0, sticky="ew", pady=(SPACING["xs"], 0))
        progress_frame.columnconfigure(0, weight=1)

        self._progress_var = tk.DoubleVar(value=0)
        self._progress_bar = tk.Canvas(
            progress_frame,
            bg=_c("border"),
            height=4,
            highlightthickness=0,
            relief="flat",
        )
        setattr_any(self._progress_bar, "_bg_key", "border")
        self._progress_bar.pack(fill="x")
        self._progress_rect = self._progress_bar.create_rectangle(
            0, 0, 0, 4, fill=_c("primary"), outline=""
        )

    def set_status(self, message: str) -> None:
        self._status_var.set(message)

    @property
    def status(self) -> str:
        return self._status_var.get()

    def update_progress_bar(self) -> None:
        try:
            width = self._progress_bar.winfo_width()
            width = max(width, 1)
            progress = self._progress_var.get() / 100.0
            x_pos = width * progress
            self._progress_bar.coords(self._progress_rect, 0, 0, x_pos, 4)
        except tk.TclError:
            pass

    @property
    def progress_var(self) -> tk.DoubleVar:
        return self._progress_var

    def set_progress_color(self, color: str) -> None:
        try:
            self._progress_bar.itemconfig(self._progress_rect, fill=color)
        except tk.TclError:
            pass
