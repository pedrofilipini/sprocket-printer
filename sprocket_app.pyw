#!/usr/bin/env python
"""A small window for printing photos on an HP Sprocket."""
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import sprocket

PREVIEW = (320, 480)
TYPES = [("Pictures", "*.jpg *.jpeg *.png *.bmp *.webp *.gif *.tif *.tiff"), ("All files", "*.*")]


class App:
    def __init__(self, root):
        self.root = root
        self.photo = self.ready = None
        self.rotation = 0
        self.busy = self.already_sent = False
        self.events = queue.Queue()
        root.title("Sprocket Printer")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        box = ttk.Frame(root, padding=16)
        box.grid()
        self.canvas = tk.Canvas(box, width=PREVIEW[0], height=PREVIEW[1], bg="#e6e6e6", highlightthickness=0)
        self.canvas.grid(columnspan=2)
        self.choose = ttk.Button(box, text="Choose photo...", command=self.pick)
        self.turn = ttk.Button(box, text="Rotate", command=self.rotate)
        self.choose.grid(row=1, column=0, sticky="ew", pady=(12, 4), padx=(0, 4))
        self.turn.grid(row=1, column=1, sticky="ew", pady=(12, 4), padx=(4, 0))
        self.fill = tk.BooleanVar(value=True)
        self.crop = ttk.Checkbutton(box, text="Fill the paper (crops the edges)", variable=self.fill, command=self.refresh)
        self.crop.grid(row=2, columnspan=2, sticky="w", pady=4)
        self.print_button = ttk.Button(box, text="Print one copy", command=self.start)
        self.print_button.grid(row=3, columnspan=2, sticky="ew", pady=4, ipady=6)
        self.bar = ttk.Progressbar(box, maximum=1.0)
        self.bar.grid(row=4, columnspan=2, sticky="ew", pady=4)
        self.printers = []
        self.printer = ttk.Combobox(box, state="readonly")  # shown only when there is a choice
        self.printer.grid(row=6, columnspan=2, sticky="ew", pady=4)
        self.printer.grid_remove()
        self.status = tk.StringVar(value="Choose a photo to begin.")
        ttk.Label(box, textvariable=self.status, wraplength=PREVIEW[0], justify="left").grid(row=5, columnspan=2, sticky="w")
        self.update_buttons()
        self.poll()

    def update_buttons(self):
        loaded = self.photo is not None
        for widget, enabled in ((self.choose, True), (self.turn, loaded), (self.crop, loaded), (self.print_button, loaded)):
            widget.state(["!disabled" if enabled and not self.busy else "disabled"])

    def pick(self):
        path = filedialog.askopenfilename(filetypes=TYPES)
        if path:
            self.load(path)

    def load(self, path):
        try:
            with Image.open(path) as image:
                image.load()
                photo = image.copy()
        except Exception as error:
            messagebox.showerror("Sprocket Printer", f"That picture couldn't be opened.\n\n{error}")
            return
        self.photo, self.rotation, self.already_sent = photo, 0, False
        self.bar["value"] = 0
        self.status.set(f"{Path(path).name} is ready to print.")
        self.refresh()
        self.update_buttons()

    def rotate(self):
        self.rotation = (self.rotation + 90) % 360
        self.refresh()

    def refresh(self):
        self.ready = sprocket.prepare(self.photo, self.fill.get(), self.rotation)
        self.preview = ImageTk.PhotoImage(self.ready.resize(PREVIEW))
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.preview)

    def find_printer(self):
        """Return the address to print to, or None after telling the user what to do."""
        printers = sprocket.find_printers()
        if printers != self.printers:
            self.printers = printers
            self.printer["values"] = [f"{name} [{address}]" for name, address in printers]
            self.printer.set("")
            if len(printers) > 1:
                self.printer.grid()
            else:
                self.printer.grid_remove()
        if not printers:
            self.status.set("No paired Sprocket found. Pair it in Windows Settings > Bluetooth & devices, then press Print.")
            return None
        if len(printers) == 1:
            return printers[0][1]
        if self.printer.current() < 0:
            self.status.set("More than one Sprocket is paired. Choose one below, then press Print.")
            return None
        return printers[self.printer.current()][1]

    def start(self):
        if self.busy or self.ready is None:
            return
        address = self.find_printer()
        if address is None:
            return
        if self.already_sent and not messagebox.askyesno(
                "Print again?", "This photo was already sent, or may have been. Print another copy?", default="no"):
            return
        self.busy = True
        self.bar["value"] = 0
        self.status.set("Connecting to the Sprocket...")
        self.update_buttons()
        threading.Thread(target=self.work, args=(address, self.ready), daemon=True).start()

    def work(self, address, image):
        try:
            sprocket.print_image(address, image, lambda part: self.events.put(("progress", part)))
            self.events.put(("done", None))
        except sprocket.PrintError as error:
            self.events.put(("failed", error))
        except Exception as error:
            self.events.put(("failed", sprocket.PrintError(str(error), maybe_printed=True)))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "progress":
                self.bar["value"] = value
                self.status.set(f"Sending... {value:.0%}")
                continue
            self.busy = False
            if kind == "done":
                self.already_sent = True
                self.status.set("Sent once. The Sprocket accepted the photo.")
            elif value.maybe_printed:
                self.already_sent = True
                self.status.set(f"The photo may have been sent. Check the printer before trying again. {value}")
            else:
                self.status.set(f"Not printed. Check that the Sprocket is on, then press Print. {value}")
            self.update_buttons()
        self.root.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Sprocket Printer", "Please wait until the photo has finished sending.")
        else:
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
