"""A stand-in for the PoE2 window in the Linux end-to-end test: titled like the game, and it
answers Ctrl+Alt+C by putting an item's text on the clipboard (like the real game does)."""
import sys
import tkinter as tk

item = open(sys.argv[1], encoding="utf-8").read()
root = tk.Tk()
root.title("Path of Exile 2")
root.geometry("1200x800+0+0")
copies = 0


def copy(_e=None):
    global copies
    copies += 1
    root.clipboard_clear()
    root.clipboard_append(item)
    lbl.config(text=f"copies: {copies}")
    print(f"COPY {copies}", flush=True)


root.bind_all("<Control-Alt-c>", copy)
root.bind_all("<Control-Alt-C>", copy)
lbl = tk.Label(root, text="fake PoE2")
lbl.pack()
root.after(200, root.focus_force)
root.mainloop()
