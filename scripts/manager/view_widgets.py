"""Native Manager controls with their own drawing, scrolling and timer cleanup."""

import tkinter as tk
from tkinter import ttk


class Progressbar(ttk.Progressbar):
    def destroy(self):
        # ttk schedules its own recurring Tcl timer outside WindowCallbacks.
        self.stop()
        super().destroy()


class Card(ttk.Frame):
    """Rounded presentation surface; children remain native accessible widgets."""

    def __init__(self, parent, *, padding=16):
        super().__init__(parent, padding=padding, style="Manager.TFrame")
        style = ttk.Style(self)
        self._fill = style.lookup("Manager.Panel.TFrame", "background")
        self._border = style.lookup("Manager.Card.TFrame", "bordercolor")
        self._backdrop = tk.Canvas(self, borderwidth=0, highlightthickness=0, takefocus=False,
                                  background=style.lookup("Manager.TFrame", "background"))
        self._backdrop.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.lower(self._backdrop)
        self.bind("<Configure>", self._draw, add=True)

    def _draw(self, event):
        width, height, radius = event.width - 1, event.height - 1, 10
        self._backdrop.delete("surface")
        self._backdrop.create_polygon(
            radius, 1, width-radius, 1, width, 1, width, radius,
            width, height-radius, width, height, width-radius, height,
            radius, height, 1, height, 1, height-radius, 1, radius, 1, 1,
            smooth=True, splinesteps=24, fill=self._fill, outline=self._border, tags="surface")


class ScrollPanel(ttk.Frame):
    """Keep form fields reachable with system text scaling and smaller displays."""

    def __init__(self, parent, *, padding=(28, 27)):
        super().__init__(parent, style="Manager.TFrame")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        background = ttk.Style(self).lookup("Manager.TFrame", "background")
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=background)
        self.canvas.configure(yscrollincrement=12)
        self._wheel_remainder = 0.0
        self._windowing_system = self.tk.call("tk", "windowingsystem")
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Manager.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        # The quiet scrollbar lives in the content gutter, so it does not shift
        # every card off the reference's symmetric 30px alignment.
        scrollbar.place(relx=1, x=-5, y=0, anchor="ne", relheight=1,
                        width=int(ttk.Style(self).lookup("Manager.Vertical.TScrollbar", "arrowsize")))
        self.body = ttk.Frame(self.canvas, padding=padding, style="Manager.TFrame")
        self._window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._content_changed)
        self.canvas.bind("<Configure>", self._resized)
        top = self.winfo_toplevel()
        top.bind("<MouseWheel>", self._wheel, add=True)
        top.bind("<Button-4>", self._wheel, add=True)
        top.bind("<Button-5>", self._wheel, add=True)
        top.bind("<FocusIn>", self._focus_changed, add=True)

    def _content_changed(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resized(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def _contains(self, widget):
        return str(widget).startswith(str(self) + ".")

    def _wheel(self, event):
        if not self._contains(event.widget):
            return None
        number = getattr(event, "num", None)
        if number in (4, 5):
            movement = -3 if number == 4 else 3
        else:
            delta = getattr(event, "delta", 0)
            movement = -delta if self._windowing_system == "aqua" else -delta / 120 * 3
        self._wheel_remainder += movement
        units = int(self._wheel_remainder)
        self._wheel_remainder -= units
        if units:
            self.canvas.yview_scroll(units, "units")
        return "break"

    def _focus_changed(self, event):
        if not self._contains(event.widget):
            return
        top = event.widget.winfo_rooty() - self.body.winfo_rooty()
        bottom = top + event.widget.winfo_height()
        visible_top = self.canvas.canvasy(0)
        visible_bottom = visible_top + self.canvas.winfo_height()
        height = max(self.body.winfo_height(), 1)
        if top < visible_top:
            self.canvas.yview_moveto(max(top - 8, 0) / height)
        elif bottom > visible_bottom:
            self.canvas.yview_moveto((bottom + 8 - self.canvas.winfo_height()) / height)
