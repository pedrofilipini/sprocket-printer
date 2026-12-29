"""Drive the real window with a simulated printer. Never contacts a Sprocket.

Pass a file name to also save a screenshot of the window.
"""
import importlib.machinery
import importlib.util
import sys
import time
import tkinter as tk
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import sprocket

loader = importlib.machinery.SourceFileLoader("app", str(ROOT / "sprocket_app.pyw"))
app = importlib.util.module_from_spec(importlib.util.spec_from_loader("app", loader))
loader.exec_module(app)

SAMPLE = ROOT / "docs" / "test-picture.png"
calls, asked = [], []
outcome, answer = [None], [False]
printers = []


def fake_print(address, image, progress):
    calls.append(address)
    progress(0.5)
    time.sleep(0.3)
    if outcome[0]:
        raise outcome[0]
    progress(1.0)


sprocket.print_image = fake_print
sprocket.find_printers = lambda: list(printers)
app.messagebox.askyesno = lambda *a, **k: asked.append(1) or answer[0]
root = tk.Tk()
window = app.App(root)


def spin(seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def click():
    window.print_button.invoke()
    spin(0.7)


# Nothing can be printed before a photo is chosen, or without a paired printer.
assert window.print_button.instate(["disabled"])
window.load(SAMPLE)
click()
assert not calls and "No paired Sprocket" in window.status.get()

# With two printers, one has to be chosen.
printers[:] = [("HP sprocket A", "000000000001"), ("HP sprocket B", "000000000002")]
click()
assert not calls and "Choose one" in window.status.get()
window.printer.current(1)
click()
assert calls == ["000000000002"]

# A failure before anything was accepted allows a plain second try.
del printers[1], calls[:]
window.load(SAMPLE)
outcome[0] = sprocket.PrintError("off")
click()
assert len(calls) == 1 and not window.already_sent and "Not printed" in window.status.get()

# Repeated clicks send one copy.
outcome[0] = None
for _ in range(5):
    window.print_button.invoke()
    window.start()
spin(0.7)
assert len(calls) == 2 and "Sent once" in window.status.get()

# Printing the same photo again needs a yes.
click()
assert len(calls) == 2 and asked
answer[0] = True
click()
assert len(calls) == 3

# An unclear failure warns that a print may be coming.
window.load(SAMPLE)
outcome[0] = sprocket.PrintError("lost", maybe_printed=True)
click()
assert window.already_sent and "may have been sent" in window.status.get()

if len(sys.argv) > 1:
    window.load(SAMPLE)
    root.attributes("-topmost", True)
    root.lift()
    spin(0.6)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height())).save(sys.argv[1])
root.destroy()
print("App checks passed")
