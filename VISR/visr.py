"""VISR - a small PoE2-styled HUD that asks Claude whether an item is an upgrade.

Flow per key press (kept within GGG's third-party rules):
  you press F2 over an item  ->  the app sends ONE Ctrl+Alt+C to the game
  -> reads the clipboard ONCE  ->  runs `claude -p` (your Claude Code login)
  -> streams the verdict into this window.
Hotkeys only act while the Path of Exile 2 window is focused.
"""
from __future__ import annotations

import dataclasses
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import messagebox, simpledialog

import visr_bootstrap
import visr_builds as builds
import visr_checkup as checkup_mod
import visr_core as core
import visr_craft as craft
import visr_craft_plan as craft_plan
import visr_data as data_mod
import visr_gems as gems
import visr_items as items
import visr_tree as tree_mod
import visr_pob_engine as engine_mod
import visr_swaps as swaps_mod
import visr_update as updates

try:
    logging.basicConfig(filename=str(core.APP_DIR / "visr.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
except OSError:  # a folder VISR can't write to: main() says so
    logging.basicConfig(handlers=[logging.NullHandler()])
for _handler in logging.getLogger().handlers:  # nothing shaped like a key or token reaches visr.log
    _handler.setFormatter(core.RedactingFormatter("%(asctime)s %(levelname)s %(message)s"))
log = logging.getLogger("visr")

# ----------------------------------------------------------------------------- OS layer
# Clipboard, focus, keystrokes, hotkeys and window tricks live in visr_win / visr_linux.
from visr_platform import (  # noqa: E402
    clip_rounded, clipboard_clear, clipboard_seq, clipboard_text, foreground_title,
    make_overlay_window, release_modifiers, round_window, send_combo, win_hide,
    win_release_focus, win_show_at, win_take_focus)
import visr_platform as plat  # noqa: E402

# ----------------------------------------------------------------------------- look & feel
BORDER_OUT = "#2a2116"
BORDER_IN = "#9c7f52"
BG = "#0c0a08"
TITLE_BG = "#18130d"
SCREEN_GAP = 8   # pixels kept free below the window
ENGINE_WAIT_S = 15      # how long a check waits for Path of Building's engine, which starts in 4 to 9 seconds
ENGINE_IDLE_S = 30 * 60  # Path of Building's engine stops when you haven't been in the game for this long
RESTART_NOTICE_MS = 2000  # how long an update's "VISR comes back by itself" shows before VISR closes
VERDICT_BG = "#120e0a"
GOLD = "#d8bd86"
TEXT = "#cfc8bb"
DIM = "#9d9384"
RARITY = {"Normal": "#d8d8d8", "Magic": "#8888ff", "Rare": "#ffff77",
          "Unique": "#af6025", "Currency": "#aa9e82", "Gem": "#1ba29b"}
VERDICT_COLOURS = {"up": "#62c34f", "side": "#d8b24a", "down": "#cf5640", "sell": "#e8c15a",
                   "cant": "#a687dd", "craft": "#52aed3", "other": GOLD}
PLAN_COLOURS = {"head": GOLD, "text": TEXT, "dim": DIM, "goal": TEXT, "link": DIM, "pick": "#86c565", "good": "#86c565",
                "bad": "#de6f5f", "steps": DIM}
LINE_COLOURS = {"pro": "#86c565", "con": "#de6f5f", "act": GOLD, "odds": "#7fb2d9", "q": DIM}
SERIF_CANDIDATES = ("Fontin SmallCaps", "Fontin", "Palatino Linotype", "Book Antiqua", "Georgia")
CHECKUP_LINES = 40      # the check-up may be longer than an answer (max_body_lines), if the screen has room
PRICES_WAIT_S = 1.5     # how long an answer waits for prices that are still downloading
PRICES_RETRY_S = 300    # after a failed price download
SANS_CANDIDATES = ("Segoe UI", "Calibri", "Arial")


def _when(entry: dict) -> str:
    """The time of an earlier answer, with its day unless that was today."""
    t = time.localtime(entry.get("time", 0))
    clock = time.strftime("%H:%M", t)
    return clock if t[:3] == time.localtime()[:3] else f"{t.tm_mday} {time.strftime('%b', t)} {clock}"


class App:
    def __init__(self, update_note: str | None = None) -> None:
        self.update_note = update_note  # "updated" / "failed" after a self-update
        self.update_ready: Path | None = None
        self._update_check_at = 0.0
        self.update_offer: updates.Release | None = None  # a newer release on GitHub, not downloaded
        self.data_offer: data_mod.Offer | None = None    # newer game facts, not downloaded
        data_mod.use()
        self._update_busy = False      # a check or download is running
        self._update_page = -1         # the page waiting for its result, see self.page
        self.page = 0                  # counts up with every page shown, to notice that you moved on
        self.home, self.home_save, self.home_notices = False, None, 0  # is the start screen up, and what it showed
        self._online_check_at = 0.0    # no daily check before this time
        self._prices_done = threading.Event()  # cleared while the price feed downloads
        self._prices_done.set()
        self._prices_retry_at = 0.0    # after a failed download, not before this time
        self._pob_refresh_asked: dict = {}  # (build path, level) -> when VISR asked PoB to refresh
        self.cfg = core.load_config()
        core.ensure_character_file()
        self.q: queue.Queue = queue.Queue()
        self.gen = 0
        self.proc: subprocess.Popen | None = None
        self.busy_copy = False
        self._copy_until = 0.0
        self.started_at = 0.0
        self.holdup = ""     # what's delaying the running answer, e.g. no connection
        self.try_again = None
        self.working = False
        self.viewing = False  # another page is up while an answer is still on its way
        self.visible = True
        self._focus_hidden = False  # hidden because another program is in front (not by you)
        self._game_seen = False     # only hide for other programs once the game has been in front
        self._pinned = False
        self.hide_job = None
        self.history = core.load_history()
        self.current: dict | None = None  # the item being checked (for history / follow-ups)
        self.mode = "check"
        self.followup_q: str | None = None
        self.craft: dict | None = None  # the current crafting session (F3)
        self.checkup: dict | None = None  # the last check-up: {pob, area, group, check, searching}
        self.check_n = self.check_page = self.supports_page = 0  # its number, and the pages it's shown on
        self.plan_n = 0  # the newest crafting calculation; older ones are ignored
        self.tray = None
        self.setup_win = None
        self.inventory_open = False  # tracked from your key presses; VISR never reads the screen
        self.game_window, self._docked_on = 0, None  # the game once seen, and the monitor VISR went to for it
        self.chat_open = False
        self._left_box = 0.0  # when the keyboard last left a box of VISR's for the game

        self._restarting = False
        front = self.last_front = plat.foreground_window()  # last_front: the last window that wasn't VISR's
        self.root = tk.Tk()
        self.root.title("VISR")
        self.root.report_callback_exception = (
            lambda exc, val, tb: log.error("callback error", exc_info=(exc, val, tb)))
        self._pick_fonts()
        self._build_ui()
        plat.init(self.root)
        make_overlay_window(self.root)
        self.dwm_round = round_window(self.root, self.radius, BORDER_IN)
        if self.dwm_round:  # Windows draws the rounded gold border; drop our square one
            self.root.configure(bg=BG)
            self.outer.configure(padx=0, pady=0, bg=BG)
            self.outer.pack_configure(padx=0, pady=0)
        else:
            self.root.bind("<Configure>", self._reclip, add="+")
        self._apply_opacity()
        make_overlay_window(self.root)  # again: on Windows, setting the opacity makes Tk drop these styles
        self.root.update_idletasks()  # the border may just have changed the width
        self._place()
        # Apply it now: on Windows an event still waiting with the old position would undo it.
        self.root.update_idletasks()
        # Windows makes a program's first window the active one, before it can be told not to. When VISR
        # starts during the game (after an update, say) the game must keep the keyboard.
        self._give_back_focus(front)
        self.root.after(150, self._give_back_focus, front)
        self._register_hotkeys()
        self._start_tray()
        # Size the text box only once the window is mapped, or it wraps at a tiny width.
        self.root.after(200, self._show_welcome)
        if core.needs_setup(self.cfg):
            self.root.after(600, self.open_setup)
        self.root.after(40, self._pump)
        self.root.after(250, self._tick)
        self.engine = engine_mod.PobEngine(self.cfg)
        self._engine_preloaded = None
        self._engine_used, self._engine_check_at = 0.0, time.time() + 1.5  # the window comes first

    def _give_back_focus(self, front: int) -> None:
        if front and plat.foreground_is_own():
            win_release_focus(self.root, front)

    def _reclip(self, event) -> None:
        """Re-clip the rounded corners when the window itself resizes. A <Configure> bound on the
        root also fires for every child widget, so ignore those."""
        if event.widget is self.root:
            clip_rounded(self.root, self.radius)

    def _apply_opacity(self) -> None:
        """Slightly see-through, so the game shows faintly behind the brown panel (window.opacity
        in config.json: 1.0 = solid). Windows can only fade the whole window, text included, so
        keep it high enough that text stays crisp."""
        op = max(0.6, min(1.0, self.cfg["window"]["opacity"]))
        if op >= 1.0:
            return
        try:
            self.root.attributes("-alpha", op)
        except tk.TclError:
            return
        if self.dwm_round:
            # A faded (layered) window may lose Windows 11's rounded corners: clip it ourselves too.
            self.root.bind("<Configure>", self._reclip, add="+")
            self.root.after(300, lambda: clip_rounded(self.root, self.radius))

    @property
    def model_name(self) -> str:
        """Display name for the configured model, e.g. 'sonnet' -> 'Sonnet'."""
        m = str(self.cfg.get("model") or "sonnet")
        return m[:1].upper() + m[1:]

    # ------------------------------------------------------------------ UI
    def _pick_fonts(self) -> None:
        fams = set(tkfont.families(self.root))
        self.serif = next((f for f in SERIF_CANDIDATES if f in fams), "TkDefaultFont")
        self.sans = next((f for f in SANS_CANDIDATES if f in fams), "TkDefaultFont")

    def _build_ui(self) -> None:
        r = self.root
        wcfg = self.cfg["window"]
        scale = r.winfo_fpixels("1i") / 96.0
        self.width = int(wcfg.get("width", 430) * scale)
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.configure(bg=BORDER_OUT)

        self.radius = int(wcfg.get("corner_radius", 10) * scale)
        outer = self.outer = tk.Frame(r, bg=BORDER_IN, padx=1, pady=1)
        outer.pack(fill="both", expand=True, padx=2, pady=2)
        frame = tk.Frame(outer, bg=BG)
        frame.pack(fill="both", expand=True)

        # title bar (the window is docked, not draggable)
        tb = self.title_bar = tk.Frame(frame, bg=TITLE_BG)
        tb.pack(fill="x")
        title = tk.Label(tb, text="◆  V I S R  ◆", bg=TITLE_BG, fg=GOLD,
                         font=(self.serif, 10, "bold"))
        title.pack(side="left", padx=10, pady=5)
        title.configure(cursor="hand2")
        title.bind("<Button-1>", lambda _e: self.go_home())
        self.buttons = {}
        for key, text, cmd in (("quit", "✕", self.quit), ("hide", "–", self.hide),
                               ("clear", "Clear", self.clear), ("setup", "Setup", self.open_setup),
                               ("char", "Char", self.open_character), ("gear", "Gear", self.show_gear),
                               ("hist", "History", self.show_history),
                               ("checkup", "Check-up", self.open_checkup)):
            b = tk.Label(tb, text=text, bg=TITLE_BG, fg=DIM, font=(self.serif, 9), cursor="hand2")
            b.pack(side="right", padx=6)
            b.bind("<Button-1>", lambda _e, c=cmd: c())
            b.bind("<Enter>", lambda _e, w=b: w.config(fg=GOLD))
            b.bind("<Leave>", lambda _e, w=b: w.config(fg=DIM))
            self.buttons[key] = b
        tk.Frame(frame, bg=BORDER_IN, height=1).pack(fill="x")

        wrap = self.width - 28
        self.name_lbl = tk.Label(frame, bg=BG, fg=GOLD, font=(self.serif, 13, "bold"),
                                 wraplength=wrap, justify="center")
        self.name_lbl.pack(fill="x", padx=12, pady=(8, 0))
        info = core.build_info()  # in the corner of the start screen
        self.version_lbl = tk.Label(frame, bg=BG, fg=DIM, font=(self.sans, 8),
                                    text=f"Version {info['version']}" if info.get("version") else f"Build {info['commit']}")
        self.base_lbl = tk.Label(frame, bg=BG, fg=DIM, font=(self.serif, 9),
                                 wraplength=wrap, justify="center")
        self.base_lbl.pack(fill="x", padx=12)
        self.verdict_lbl = tk.Label(frame, bg=VERDICT_BG, fg=GOLD, font=(self.serif, 12, "bold"), pady=4)  # packed only when there's a verdict

        # footer first so the text box can't push it off
        ft = tk.Frame(frame, bg=TITLE_BG)
        ft.pack(fill="x", side="bottom")
        tk.Frame(frame, bg=BORDER_OUT, height=1).pack(fill="x", side="bottom")
        self.status_font = tkfont.Font(family=self.sans, size=8)
        self.status_lbl = tk.Label(ft, bg=TITLE_BG, fg=DIM, font=self.status_font, anchor="w")
        self.status_lbl.pack(side="left", padx=8, pady=3)
        self.dead_keys = self._dead_hotkeys()
        hint = " · ".join(f"{self.cfg[k].upper()} {does}" for k, does in (
            ("hotkey_check", "check"), ("hotkey_craft", "craft"), ("hotkey_toggle", "hide")) if self._works(k))
        self.hint_lbl = tk.Label(ft, text=hint, bg=TITLE_BG, fg=DIM, font=self.status_font)
        self.hint_lbl.pack(side="right", padx=8)
        self._hint, self._hint_width = hint, self.hint_lbl.winfo_reqwidth()
        self.hint_lbl.bind("<Button-1>", lambda _e: self._more_below and self.text.yview_scroll(1, "pages"))

        body_font = tkfont.Font(family=self.sans, size=10)
        chars = max(30, int((self.width - 30) / max(1, body_font.measure("0"))))
        self.text = tk.Text(frame, bg=BG, fg=TEXT, font=body_font, wrap="word", bd=0,
                            highlightthickness=0, padx=12, pady=6, width=chars, height=4,
                            cursor="arrow", spacing1=1, spacing3=3)
        self.text.pack(fill="both", expand=True)
        self._more_below = False
        self.text.configure(yscrollcommand=lambda _first, last: self._show_more(float(last) < 0.999))

        # crafting panel: goals, budget and routes (shown above the answer during a crafting session)
        self.plan_box = tk.Text(frame, bg=VERDICT_BG, fg=TEXT, font=tkfont.Font(family=self.sans, size=9), wrap="word",
                                bd=0, highlightthickness=0, padx=10, pady=5, width=10, height=4, cursor="arrow",
                                spacing1=1, spacing3=1, tabs=[int(self.width * f) for f in (0.17, 0.32, 0.47, 0.64)])
        for style, colour in PLAN_COLOURS.items():
            self.plan_box.tag_configure(style, foreground=colour)
        indent = int(self.width * 0.03)
        self.plan_box.tag_configure("steps", lmargin1=indent, lmargin2=indent)
        self.plan_box.configure(state="disabled")

        # follow-up box (shown under an answer)
        self.ask_frame = tk.Frame(frame, bg=BG)
        self.ask_var = tk.StringVar()
        self.ask = tk.Entry(self.ask_frame, textvariable=self.ask_var, bg="#17130e", fg=DIM,
                            insertbackground=GOLD, relief="flat", font=(self.sans, 9),
                            highlightthickness=1, highlightbackground=BORDER_OUT, highlightcolor=BORDER_IN)
        self.ask.pack(fill="x", padx=10, pady=(2, 8), ipady=4)
        self._ask_placeholder = ""
        self.ask_var.set(self._ask_placeholder)
        self.focus_prev = 0
        self.ask.bind("<Button-1>", self._ask_click)
        self.ask.bind("<Return>", self._ask_send)
        self.ask.bind("<Escape>", lambda _e: self._ask_release(clear=True))
        self.ask.bind("<FocusOut>", lambda _e: self._ask_release(refocus=False))
        for kind, colour in LINE_COLOURS.items():
            self.text.tag_configure(kind, foreground=colour)
        for style, colour in PLAN_COLOURS.items():
            self.text.tag_configure(style, foreground=colour)
        self.text.configure(state="disabled", tabs=[int(self.width * f) for f in (0.17, 0.28, 0.48, 0.7)])
        self.text.tag_configure("head", spacing1=7)

        # The title bar can need more than the configured width. Tk only knows the real width after a
        # layout pass, so do that while the window is hidden: it must not show up partly off screen.
        r.withdraw()
        r.update_idletasks()
        self._place()
        r.deiconify()
        self._height = r.winfo_reqheight()
        r.bind("<Configure>", self._keep_on_screen, add="+")

    def _place(self) -> None:
        x, y = self._dock_pos()
        self.root.geometry(f"+{x}+{y}")

    def _screen(self, widget=None) -> tuple[int, int, int, int]:
        """The game's monitor as x, y, width, height; the main one until the game has been seen."""
        w = widget or self.root
        return plat.screen_of(self.game_window) or (0, 0, w.winfo_screenwidth(), w.winfo_screenheight())

    def _dock_pos(self) -> tuple[int, int]:
        """Right edge of the game's screen, or just left of the inventory panel while it's open."""
        r = self.root
        left, top, width, height = self._screen()
        x = core.dock_x(width, height, r.winfo_reqwidth(), self.inventory_open, self.cfg["window"])
        y = int(self.cfg["window"].get("y", 140))
        return left + x, top + max(0, min(y, height - r.winfo_reqheight() - SCREEN_GAP))

    def _keep_on_screen(self, event) -> None:
        """The window grew or shrank (a longer answer, the follow-up box): place it again, or its
        lower part can end up below the screen."""
        if event.widget is self.root and event.height != self._height:
            self._height = event.height
            self.root.after_idle(self.reposition)

    def reposition(self) -> None:
        if self.visible and not self._focus_hidden:
            x, y = self._dock_pos()
            win_show_at(self.root, x, y)

    def set_inventory_open(self, is_open: bool) -> None:
        if is_open != self.inventory_open:
            self.inventory_open = is_open
            self.reposition()

    # show / hide without ever activating the window (keeps focus in the game)
    def show(self) -> None:
        self.visible = True
        if self._focus_hidden and not self._game_focused():
            self._pinned = True  # shown on purpose (tray, F4) outside the game: stay until the game is back
        self._focus_hidden = False
        self.reposition()
        self._schedule_auto_hide()

    def hide(self) -> None:
        self.visible = False
        win_hide(self.root)

    def toggle(self) -> None:
        log.info("toggle: visible=%s geometry=%s", self.visible, self.root.geometry())
        # behind another program it's out of sight already: the first click must bring it back
        self.hide() if self.visible and not self._focus_hidden else self.show()
        log.info("after toggle: visible=%s", self.visible)

    # ------------------------------------------------------------------ follow-up box
    def show_ask(self) -> None:
        self._expand()
        if not self.ask_frame.winfo_ismapped():
            self.ask_frame.pack(fill="x", side="bottom", before=self.text)
        self._ask_reset()

    def hide_ask(self) -> None:
        if self.ask_frame.winfo_ismapped():
            self.ask_frame.pack_forget()

    def _ask_reset(self) -> None:
        about = "" if (self.current or {}).get("mode") in ("plan", "checkup") else " about this item"
        self._ask_placeholder = f"Ask a follow-up{about}, then Enter"
        self.ask_var.set(self._ask_placeholder)
        self.ask.configure(fg=DIM)

    def _ask_click(self, _e=None):
        if self.ask_var.get() == self._ask_placeholder:
            self.ask_var.set("")
            self.ask.configure(fg=TEXT)
        if not self.focus_prev:
            self.focus_prev = win_take_focus(self.root)
            if self.hide_job:  # don't auto-hide while typing
                self.root.after_cancel(self.hide_job)
                self.hide_job = None
        self.ask.focus_force()

    def _ask_release(self, clear: bool = False, refocus: bool = True) -> None:
        if clear or not self.ask_var.get().strip():
            self._ask_reset()
        prev, self.focus_prev = self.focus_prev, 0
        if prev or not refocus:
            self._left_box = time.monotonic()
            win_release_focus(self.root, prev if refocus else 0)
            self._schedule_auto_hide()  # typing had stopped it

    def _ask_send(self, _e=None):
        q = self.ask_var.get().strip()
        self._ask_release(clear=True)
        if q and q != self._ask_placeholder:
            self.start_followup(q)
        return "break"

    def start_followup(self, question: str) -> None:
        cur = self.current
        if not cur or not cur.get("answer") or not cur.get("prompt"):
            return
        self._kill_proc()
        self.gen += 1
        gen = self.gen
        self.followup_q = question
        self.show()
        self.hide_ask()
        self._show_last_verdict()  # not the title of a try that failed
        self.set_body(f"Q: {question}")
        self._start_working(lambda: self.start_followup(question))
        prompt = core.build_followup_prompt(cur["prompt"], cur["answer"], cur.setdefault("followups", []),
                                            question, core.save_changes(cur.get("pob"), self._load_pob()),
                                            prices_off=not core.price_feed_url(self.cfg)
                                            and core.can_be_priced(cur.get("item", "")))
        threading.Thread(target=self._run_claude, args=(gen, prompt, cur["mode"], True),
                         daemon=True).start()

    def _start_working(self, again) -> None:
        """An answer is on its way; again() asks the same thing once more if it fails."""
        self.working = True
        self.viewing = False
        self.started_at = time.time()
        self.holdup = ""
        self.try_again = again
        self._schedule_auto_hide()  # the time counts from the answer, so stop a running one

    def open_page(self, name: str, base: str, colour: str = GOLD) -> None:
        """Show something that isn't the answer (gear, history, updates). A check that is still running
        goes on; its answer comes back with its own title."""
        self.show()
        self.hide_ask()
        self.viewing = self.working
        self.set_header(name, base, colour)
        self.set_verdict("")
        self.set_status("")  # what it said belongs to the page before

    def _show_last_verdict(self) -> None:
        """The verdict that counts for the current answer: most follow-ups have none, but one can change it."""
        cur = self.current or {}
        texts = [cur.get("answer") or "", *(a for _q, a in cur.get("followups") or [])]
        verdict = next((v for v in (core.split_verdict(t)[0] for t in reversed(texts)) if v), "")
        self.set_verdict(verdict, VERDICT_COLOURS[core.verdict_kind(verdict)] if verdict else GOLD)

    def _back_to_answer(self) -> None:
        """From another page to the check that is (or was) running."""
        if self.viewing and self.current:
            self.set_header(*self.current["header"])
            if self.followup_q:
                self._show_last_verdict()
            else:
                self.set_verdict(core.MODES[self.mode][2], GOLD)
            self.set_body(f"Q: {self.followup_q}" if self.followup_q else "")
            self.show_plan()
        self.viewing = False

    def _schedule_auto_hide(self) -> None:
        if self.hide_job:
            self.root.after_cancel(self.hide_job)
            self.hide_job = None
        secs = self.cfg.get("auto_hide_s") or 0
        if secs and not self.working:
            self.hide_job = self.root.after(int(secs * 1000), self.hide)

    def set_header(self, name: str, base: str, colour: str = GOLD) -> None:
        self.home = False
        self.version_lbl.place_forget()
        self.page += 1
        self._expand()
        self.plan_box.pack_forget()  # belongs to the crafting answer: show_plan brings it back
        self.name_lbl.config(text=name, fg=colour)
        self.base_lbl.config(text=base)

    # ------------------------------------------------------------------ compact (Clear button)
    def clear(self) -> None:
        """Empty the window down to its title bar and a one-line hint; the next check fills it again."""
        if self.working:
            self._kill_proc()
            self.gen += 1  # ignore anything the stopped run still sends
            self.working = self.viewing = False
        self.hide_ask()
        self.followup_q = None
        self.version_lbl.place_forget()
        for w in (self.base_lbl, self.verdict_lbl, self.plan_box, self.text):
            if w.winfo_manager():
                w.pack_forget()
        self.compact = True
        self.home = False
        self._show_more(False)
        self.name_lbl.config(text=self._how_to_check("an item"), fg=DIM)
        self.name_lbl.pack_configure(pady=(6, 6))
        self.set_status("")
        self.root.after_idle(self.reposition)

    def _expand(self) -> None:
        if not getattr(self, "compact", False):
            return
        self.compact = False
        self.name_lbl.pack_configure(pady=(8, 0))
        self.base_lbl.pack(fill="x", padx=12, after=self.name_lbl)
        self.text.pack(fill="both", expand=True, after=self.base_lbl)
        self._place_verdict()

    def _place_verdict(self) -> None:
        """The verdict's band is only there when it says something: empty, it was a gap on most pages."""
        lbl = self.verdict_lbl
        if not lbl.cget("text"):
            lbl.pack_forget()
        elif not lbl.winfo_manager():
            lbl.pack(fill="x", padx=10, pady=(6, 2), after=self.base_lbl)

    def set_verdict(self, text: str, colour: str = GOLD) -> None:
        if text:
            self._expand()
        self.verdict_lbl.config(text=text, fg=colour)
        if not getattr(self, "compact", False):
            self._place_verdict()

    def set_body(self, text: str, link=None) -> None:
        """link: (label, callback), or a list of them shown on one line."""
        self._expand()
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        for i, line in enumerate(text.split("\n")):
            if i:
                t.insert("end", "\n")
            kind = core.line_kind(line)
            t.insert("end", line, () if kind == "plain" else (kind,))
        links = [link] if isinstance(link, tuple) else list(link or [])
        if links:
            t.insert("end", "\n\n")
        for i, (label, callback) in enumerate(links):
            if i:
                t.insert("end", "  \u00b7  ", ("dimtext",))
            tag = f"link{i}"
            t.insert("end", label, ("link", tag))
            t.tag_configure("link", foreground=DIM, underline=True)
            t.tag_configure("dimtext", foreground=DIM)
            self._on_click(t, tag, callback)
        self._fit_body()

    def _fit_body(self, most: int = 0) -> None:
        """As high as its text, up to max_body_lines (or most) and what the screen has room for."""
        t = self.text
        t.update_idletasks()
        try:
            n = t.count("1.0", "end", "displaylines")
            n = n[0] if isinstance(n, tuple) else int(n or 1)
        except (tk.TclError, TypeError):
            n = int(t.index("end-1c").split(".")[0])
        n = max(2, min(n, max(most, int(self.cfg["window"].get("max_body_lines", 22)))))
        t.configure(height=n, state="disabled")
        # On a low screen, scroll a long answer rather than push the follow-up box off the bottom.
        self.root.update_idletasks()
        over = self.root.winfo_reqheight() + SCREEN_GAP - self._screen()[3]
        if not self.ask_frame.winfo_manager():
            over += self.ask_frame.winfo_reqheight()
        if over > 0:
            line = max(1, t.winfo_reqheight() // n)
            t.configure(height=max(4, n - over // line - 1))
        self.root.after_idle(self.reposition)

    def _show_more(self, more: bool) -> None:
        """Say so when the page goes on below what fits: nothing else shows that it can be scrolled."""
        more = more and not getattr(self, "compact", False)
        if more != self._more_below:
            self._more_below = more
            self.hint_lbl.config(text="\u25be more below: scroll" if more else self._hint, fg=GOLD if more else DIM)

    def set_status(self, text: str) -> None:
        self.status_lbl.config(text=core.shorten(text, self._status_room(), self.status_font.measure))

    def _status_room(self) -> int:
        """Pixels the status text may use before the footer would make the window wider."""
        widest = max(self.title_bar.winfo_reqwidth(), self.text.winfo_reqwidth())
        return widest - self._hint_width - 48  # 48: the padding around both texts

    def _update_lines(self) -> str:
        note = f"- {core.config_note}\n" if core.config_note else ""
        if self.update_note == "updated":
            return note + f"+ Now running VISR {core.build_label()}.\n"
        if self.update_note == "failed":
            return note + ("- Couldn't install VISR-new.exe (it was in use). Quit VISR, delete VISR.exe and "
                           "rename VISR-new.exe to VISR.exe.\n")
        return note

    def _price_status(self) -> str:
        line = core.price_status_line(self.cfg, core.load_price_feed())
        return "\n" + line if line else ""

    def _show_welcome(self) -> None:
        self.hide_ask()
        self.set_header("Ready", self._how_to_check("an item or gem in game"), GOLD)
        self.set_verdict("")
        self.home = True
        self.version_lbl.place(in_=self.name_lbl, relx=1, anchor="ne")
        links = [("Check again", self.recheck_home), self._update_link()]
        self.home_notices = 0
        pob = self._load_pob()
        self.home_save = self._save_key(pob)
        if pob:
            pen = core.RES_PENALTY_LABELS.get(pob["res_penalty"], f"{pob['res_penalty']}%")
            tip = self._update_lines() + (f"+ Using your Path of Building save \"{pob['name']}\" "
                   f"(Lv {pob['level']}, saved {core.pob_age_text(pob)}), resistance penalty {pen}.")
            if pob.get("swaps"):
                tip += "\n+ Marked in VISR since that save: " + "; ".join(swaps_mod.summary_lines(pob["swaps"])) + "."
            area = self._read_area()
            if area:
                where = area["area_name"] or area["area_id"]
                stage = "endgame" if area["endgame"] else f"Act {area['act']}"
                tip += f"\n+ Game log: you're in {where} ({stage}, area level {area['area_level']})."
            tip += self._price_status()
            warnings = self._sync_warnings(area, pob)[:4]
            self.home_notices = len(warnings)
            for warn in warnings:
                tip += "\n- " + warn
            self.set_body(tip, links)
            self.set_status(core.pob_short(pob))
        else:
            self.set_body(self._update_lines() +
                          "- No Path of Building 2 save found, so VISR doesn't know your equipped gear.\n"
                          "+ In PoB2: Import/Export Build > import your character, set the resistance "
                          "penalty for your act (Configuration), then Ctrl+S.\n"
                          "+ Until then, keep character.md up to date (Char button).\n"
                          "> Run the game in Windowed Fullscreen so this window can sit on top." + self._price_status(), links)
            self.set_status(f"No PoB save · {self.model_name}")

    @staticmethod
    def _save_key(pob: dict | None):
        return (pob["path"], pob.get("mtime")) if pob else None

    def go_home(self) -> None:
        """Back to the start screen (click on the title). A running check is left alone: from another
        page, the click goes back to it."""
        if self.working:
            self._back_to_answer()
        elif not self._update_busy:
            self._show_welcome()

    def _mention(self, news: str) -> None:
        """What a daily check found, in the footer, and where to click for it."""
        if self.working:
            return
        if self.home:
            self._show_welcome()  # now with the link
        self.set_status(f"{news}: " + ("click the link above" if self.home else
                                       "see the tray icon" if self.tray else "click VISR at the top"))

    def recheck_home(self) -> None:
        """Read the PoB save, your notes and the game log again, and say that it happened: the
        notices may be the same as before."""
        self._show_welcome()
        n = self.home_notices
        left = ("no PoB save found" if self.home_save is None else
                "nothing to fix" if not n else f"{n} notice{'s' if n > 1 else ''} left")
        self.set_status(f"Checked at {time.strftime('%H:%M')} · {left}")

    def _follow_save(self) -> None:
        """A new PoB save while the start screen is up: check it without being asked."""
        if self.home and not self.working and not self._update_busy \
                and self._save_key(self._load_pob_raw()) != self.home_save:
            self.recheck_home()

    # ------------------------------------------------------------------ hotkeys
    @staticmethod
    def _keys_of(hotkey: str) -> list[str]:
        """"Control+D" -> ["ctrl", "d"]: the names the hooks use (the Linux one calls it ctrl)."""
        return [k.strip() for k in hotkey.lower().replace("control", "ctrl").split("+")]

    def _dead_hotkeys(self) -> dict[str, str]:
        """The hotkeys with a key this system doesn't know (a typo in config.json), by setting."""
        if plat.hotkeys_available():
            return {}
        return {k: self.cfg[k] for k in ("hotkey_check", "hotkey_craft", "hotkey_toggle")
                if self.cfg[k].strip() and not all(map(plat.knows_key, self._keys_of(self.cfg[k])))}

    def _works(self, setting: str) -> bool:
        return bool(self.cfg[setting].strip()) and setting not in self.dead_keys  # "" switches a hotkey off

    def _how_to_check(self, what: str) -> str:
        if not self._works("hotkey_check"):
            return "No working hotkey for checks"
        return f"Hover {what} and press {self.cfg['hotkey_check'].upper()}"

    def _register_hotkeys(self) -> None:
        problem = plat.hotkeys_available()
        if problem:
            messagebox.showerror("VISR", f"{problem}\n{plat.SETUP_HINT}")
            self.root.destroy()
            sys.exit(1)
        # Single-key hotkeys (the defaults, F2/F3/F4) are matched by key name in our own hook, so a
        # modifier the library wrongly thinks is held can't block them. Combos get their own callback.
        single: dict[str, str] = {}
        combos = {}
        for setting in ("hotkey_check", "hotkey_craft", "hotkey_toggle"):
            if not self._works(setting):
                continue
            keys, action = self._keys_of(self.cfg[setting]), setting.removeprefix("hotkey_")
            if len(keys) > 1:
                combos["+".join(keys)] = (lambda a=action: self.q.put(("hotkey", a)))
            else:
                single[keys[0]] = action
        watch = {str(self.cfg.get("inventory_key", "i")).lower(), "esc", "space", "enter"}
        held: dict[str, float] = {}

        def on_key(name: str, is_down: bool) -> None:  # keyboard thread; only observes your presses
            now = time.monotonic()
            if not is_down:
                held.pop(name, None)
                return
            # Auto-repeat while a key is held arrives every ~30 ms; a gap longer than 0.6 s is a new
            # press even if its key-up got lost (a lost key-up used to swallow every later press).
            last = held.get(name)
            held[name] = now
            if last is not None and now - last < 0.6:
                return
            if name in single:
                log.info("hotkey %s", name)
                self.q.put(("hotkey", single[name]))
            elif name in watch:
                self.q.put(("key", name))
        plat.start_hotkeys(on_key, combos)
        if self.dead_keys:  # the start screen shows it
            named = ", ".join(f'{k} "{v}"' for k, v in self.dead_keys.items())
            core.config_note = (f"{core.config_note} VISR doesn't know a key in {named}, so it does nothing. "
                                "Correct it in config.json and restart VISR.").strip()
            log.warning("hotkeys with an unknown key: %s", named)
        log.info("hotkeys registered (%s)", plat.NAME)

    def _on_game_key(self, name: str) -> None:
        """Follow the inventory panel from your own key presses (VISR can't see the screen)."""
        if not self._game_focused():
            return
        if name in ("enter", "esc") and time.monotonic() - self._left_box < 0.3:
            return  # it closed VISR's own box: by now the game is in front again, but it never saw the key
        inv_key = str(self.cfg.get("inventory_key", "i")).lower()
        if name == "enter":
            self.chat_open = not self.chat_open
        elif name == "esc":
            self.chat_open = False
            self.set_inventory_open(False)
        elif self.chat_open:
            return  # typing in chat
        elif name == inv_key:
            self.set_inventory_open(not self.inventory_open)
        elif name == "space":
            self.set_inventory_open(False)

    def _game_focused(self, title: str | None = None) -> bool:
        if not self.cfg.get("require_game_focus", True):
            return True
        return core.is_game_title(foreground_title() if title is None else title, self.cfg["game_window_title"])

    def _note_front(self) -> None:
        """Remember which window you were in, to give it the keyboard back when Setup closes. The
        taskbar has no title, and nobody wants to end up there."""
        title, own = foreground_title(), plat.foreground_is_own()
        if title and not own:
            self.last_front = plat.foreground_window()
            if core.is_game_title(title, self.cfg["game_window_title"]):
                self.game_window = self.last_front
                screen = self._screen()
                if screen != self._docked_on:  # the game is on another monitor than VISR
                    self._docked_on = screen
                    self.reposition()
        if self.setup_win is not None and (title or own):
            self.setup_win.front_changed(own, self.last_front, self._game_focused(title))

    def setup_closed(self, had_keyboard: bool) -> None:
        """Without this Windows hands the keyboard to VISR's own window, and F2 does nothing until
        you click the game."""
        self.setup_win = None
        if had_keyboard:
            self._give_back_focus(self.last_front)
            self.root.after(150, self._give_back_focus, self.last_front)

    def _follow_focus(self) -> None:
        """Keep the HUD out of the way of other programs: it hides while another program is in
        front (once the game has been seen this session) and comes back with the game. VISR's own
        windows (typing a follow-up, Setup, dialogs) don't count as another program."""
        if not self.cfg.get("hide_when_game_unfocused", True) or not self.cfg.get("require_game_focus", True):
            return
        if self._game_focused():
            self._game_seen = True
            self._pinned = False
            if self._focus_hidden:
                self._focus_hidden = False
                self.reposition()
            return
        if (self._focus_hidden or not self._game_seen or self._pinned or self.setup_win is not None
                or plat.foreground_is_own()):
            return
        self._focus_hidden = True
        if self.visible:
            win_hide(self.root)

    def _on_hotkey(self, action: str) -> None:
        if action == "toggle":
            self.toggle()
            return
        if not self._game_focused():
            log.info("ignored %s: game window not focused", action)  # titles stay out of the log
            if plat.foreground_is_own():  # you're in Setup or the follow-up box, and see VISR
                log.info("you're in VISR's own window")
                self.set_status("Click the game first, then press the key again")
            return
        if self.busy_copy and time.time() < self._copy_until:
            return
        self._use_engine()  # you may be back from a long break
        self.chat_open = False
        self.set_inventory_open(True)  # items can only be copied from an open inventory/stash/vendor
        # One manual key press -> exactly one keystroke sent to the game -> one clipboard read.
        self.busy_copy = True
        deadline = time.time() + int(self.cfg.get("copy_timeout_ms", 800)) / 1000.0
        self._copy_until = deadline + 2  # if this copy goes wrong, the hotkeys work again after that
        clipboard_clear()
        seq = clipboard_seq()
        combo = self.cfg["copy_keys"]
        if self.cfg.get("copy_method", "burst") == "spaced":
            send_combo(combo, float(self.cfg.get("key_gap_ms", 20)) / 1000.0)
        else:
            # One instant keystroke (what PoE2 handles best), then make sure the modifiers
            # read as released: an instant burst can leave the game thinking Alt is held.
            plat.send_copy(combo)
            self.root.after(int(self.cfg.get("modifier_release_ms", 60)),
                            lambda: release_modifiers(combo))
        self.root.after(int(self.cfg.get("copy_delay_ms", 60)),
                        lambda: self._wait_for_copy(action, seq, deadline))

    def _wait_for_copy(self, action: str, seq: int, deadline: float) -> None:
        """Wait (without reading) until the game has written the clipboard, then read it once."""
        if clipboard_seq() == seq and time.time() < deadline:
            self.root.after(25, lambda: self._wait_for_copy(action, seq, deadline))
            return
        self.root.after(20, lambda: self._after_copy(action))  # let the writer finish

    def _after_copy(self, action: str) -> None:
        self.busy_copy = False
        text = core.tidy_item(clipboard_text())
        if not core.looks_like_item(text):
            self.open_page("No item copied", "Hover an item and try again")
            self.set_body("- Nothing came back from the game's item copy.\n"
                          "- The game doesn't copy items sitting in a crafting window such as the "
                          "Reforging Bench: move the item to your inventory, check it, then put it back.\n"
                          "> If this keeps happening in your inventory, raise copy_timeout_ms in "
                          "config.json (e.g. 1500), or set copy_keys to \"ctrl+c\" "
                          "(VISR then can't see mod tiers and open slots).")
            return
        gem = gems.gem_item(text, gems.load_pob_data())
        if gem:  # F2 or F3 on a gem: gem advice (what to cut, which skill)
            self.start_check(text, mode="gem", gem=gem)
            return
        if core.parse_item_header(text)["class"] in core.NOT_GEAR:
            self.show_not_gear(text)
            return
        if core.UNIDENTIFIED_RE.search(text):
            self.show_unidentified(text)
            return
        if action == "craft" and not self._is_waystone(text):  # F3 too: run it or not; there are no crafting facts for maps
            if self._same_craft(text):
                self.start_check(text, mode="craft_next" if self._steps_before(text) else "craft")
            else:
                self.begin_craft(text)
        else:
            self.start_check(text, mode="check")

    def show_not_gear(self, text: str) -> None:
        """Currency and the like: nothing for Claude to judge. Say so at once, with the price if prices are on."""
        h = core.parse_item_header(text)
        self.open_page(h["name"] or "Item", h["class"], RARITY.get(h["rarity"], GOLD))
        lines = []
        if core.price_feed_url(self.cfg):
            feed = self._price_feed()
            price = core.lookup_price(feed, text)
            if price:
                lines = ["+ " + core.price_text(price, feed), *core.price_notes(price), *core.price_age_warning(feed)]
            else:  # without a list, nothing was looked up
                lines = ["- No market price found for it." if feed else "- Market prices aren't downloaded yet."]
        self.set_body("\n".join(lines + ["> No verdict: VISR judges gear, flasks, charms, jewels and gems."]))

    def show_unidentified(self, text: str) -> None:
        h = core.parse_item_header(text)
        self.open_page(h["name"] or "Item", h["class"], RARITY.get(h["rarity"], GOLD))
        self.set_body("- Its mods are hidden.\n> Use a Scroll of Wisdom on it, then check it again.")

    def begin_craft(self, text: str) -> None:
        """Start a new crafting session on this item (F3, or the link under a CRAFT BASE verdict)."""
        h = core.parse_item_header(text)
        self.craft = {"class": h["class"], "base": h["base"] or h["name"], "name": h["name"],
                      "rarity": h["rarity"], "ilvl": core.item_level(text), "steps": [],
                      "last": time.time(), "seen": text, "spent": 0.0, "aims": None, "picked": False, "plan": None}
        self.start_check(text, mode="craft")

    # ------------------------------------------------------------------ checking with Claude
    def start_check(self, item_text: str, mode: str = "check", gem: dict | None = None) -> None:
        self._kill_proc()
        self.followup_q = None
        self.hide_ask()
        self.gen += 1
        gen = self.gen
        h = core.parse_item_header(item_text)
        header = (h["name"] or "Item", " · ".join(x for x in (h["base"], h["class"]) if x),
                  RARITY.get(h["rarity"], GOLD))
        self.show()
        self.set_header(*header)
        self.mode = mode
        self.current = {"item": item_text, "name": h["name"], "base": h["base"], "class": h["class"],
                        "rarity": h["rarity"], "mode": mode, "header": header}
        self.set_verdict(core.MODES[mode][2], GOLD)
        self.set_body("")
        self._start_working(lambda: self.start_check(item_text, mode, gem))
        if mode in ("craft", "craft_next") and self.craft:
            self._note_step(item_text)
            self.craft.update(pick=None, stale=False)
            if core.price_feed_url(self.cfg):
                self._work_out_plan(item_text, ask=gen)  # the question follows once the routes are known
                return
            self.craft["plan"] = None
            self.show_plan()
        self._ask_claude(gen, item_text, mode, gem)

    def _ask_claude(self, gen: int, item_text: str, mode: str, gem: dict | None = None) -> None:
        if gen != self.gen:
            return  # cleared, or another check, while this one waited
        if (mode != "gem" and not self._is_waystone(item_text) and self.engine.state == "starting"
                and time.time() - self.started_at < ENGINE_WAIT_S
                and core.find_pob_build(self.cfg)):  # just back in the game: a few seconds are worth PoB's own numbers
            self.holdup = "Starting Path of Building"
            self.root.after(200, self._ask_claude, gen, item_text, mode, gem)
            return
        self.holdup = ""
        if gem and gem["kind"] in ("uncut_support", "support") and "gains" not in gem and self.engine.state in ("starting", "ready"):
            threading.Thread(target=self._measure_gem, args=(gen, item_text, gem, self._load_pob()), daemon=True).start()
            return  # back here with what Path of Building says each support does
        try:
            prompt = self._check_prompt(item_text, mode, gem)
        except Exception as exc:  # noqa: BLE001 - say so, or the window would wait forever
            log.exception("preparing the check failed")
            self._show_failure(f"Couldn't prepare this check: {exc}")
            return
        self.current["prompt"] = prompt
        threading.Thread(target=self._run_claude, args=(gen, prompt, mode), daemon=True).start()

    def _measure_gem(self, gen: int, item_text: str, gem: dict, pob: dict | None) -> None:
        t0, gains, data = time.time(), {}, gems.load_pob_data()
        try:
            if data and self._pob_compare(pob, wait=True):
                gains = gems.measure(self.engine, pob, data, gem)
                log.info("supports measured in %.1fs", time.time() - t0)
        except Exception as exc:  # noqa: BLE001 - never block an answer on PoB
            log.warning("measuring supports failed: %s", exc)
        self.q.put(("gem", gen, item_text, dict(gem, gains=gains)))

    @staticmethod
    def _is_waystone(item_text: str) -> bool:
        """A map to run, not gear: Path of Building has nothing to calculate for it (rules.md, rule 8)."""
        return core.parse_item_header(item_text)["class"] == "Waystones"

    def _check_prompt(self, item_text: str, mode: str, gem: dict | None) -> str:
        """Everything Claude gets to know for this check."""
        character = core.read_notes()
        pob = self._load_pob()
        if self.current is not None:
            self.current["pob"] = pob  # a follow-up tells what changed since
        area = self._read_area()
        data = gems.load_pob_data()
        extra = core.area_section(area, pob) + core.sync_section(area, pob, (data or {}).get("quests"))
        # Gem advice lists the skills with its own facts (gems.gem_sections).
        for sec in ([] if mode == "gem" else core.skills_section(pob, data), tree_mod.tree_section(pob, data)):
            if sec:
                extra += [""] + sec
        extra += self._price_lines(item_text, gem)
        if mode in ("check", "craft", "craft_next"):
            lvl = core.game_level(area, pob) or core._int(pob.get("level") if pob else None, 0) or None
            facts = items.item_sections(item_text, data, mode, lvl, items.attributes(pob))
            aff = core.affix_section(item_text, with_tiers=not facts)
            if aff:
                extra += [""] + aff
            if facts:
                extra += [""] + facts
            if facts:  # crafting plans, and F2's CRAFT BASE judgement, need real costs
                costs = self._craft_cost_lines("\n".join(facts) + "\n" + item_text, omens=mode != "check")
                if costs:
                    extra += [""] + costs
            for sec in (items.bound_section(pob, data), builds.build_section(pob), core.playbook_section()):
                if sec:
                    extra += [""] + sec
            calc = [] if self._is_waystone(item_text) else self._pob_calc(pob, item_text)
            if calc:
                extra += [""] + calc
        if pob and pob.get("swaps"):
            eng = getattr(self, "engine", None)
            stats = engine_mod.swap_stats_line(getattr(eng, "swap_stats", None)) if eng else None
            extra += [""] + swaps_mod.prompt_section(pob["swaps"], stats)
        if mode in ("craft", "craft_next") and self.craft:
            routes = craft_plan.prompt_section(self.craft.get("plan"), self.craft.get("before"))
            if routes:
                extra += [""] + routes
            if mode == "craft_next":
                extra += [""] + core.craft_session_lines(dict(self.craft, steps=self._steps_before(item_text)))
        gear_pob = pob
        if mode == "gem" and gem:
            lvl = core.game_level(area, pob) or core._int(pob.get("level") if pob else None, 0) or None
            extra += [""] + gems.gem_sections(gem, pob, data, lvl, character)
            if pob:  # only the weapons matter for gems; leave the rest of the gear out
                gear_pob = dict(pob, slots=[(sl, t) for sl, t in pob["slots"] if sl.startswith("Weapon")])
        return core.build_prompt(item_text, character, gear_pob, extra)

    def start_plan(self) -> None:
        """"What next?": the character's gaps against the build guide, ranked by return on effort."""
        self._use_engine()
        self._ask_about_build("plan", "What next?", "Your gaps against your build guide, best return first",
                              self._plan_prompt, self.start_plan)

    def _ask_about_build(self, mode: str, name: str, base: str, make_prompt, again) -> None:
        """A question about the whole character instead of one item."""
        self._kill_proc()
        self.followup_q = None
        self.hide_ask()
        self.gen += 1
        gen = self.gen
        header = (name, base, GOLD)
        self.show()
        self.set_header(*header)
        self.mode = mode
        self.current = {"item": "", "name": name, "base": "", "class": "", "rarity": "", "mode": mode,
                        "header": header}
        self.set_verdict(core.MODES[mode][2], GOLD)
        self.set_body("")
        self._start_working(again)
        threading.Thread(target=self._build_worker, args=(gen, mode, make_prompt), daemon=True).start()

    def _build_worker(self, gen: int, mode: str, make_prompt) -> None:
        try:
            prompt = make_prompt()
        except Exception as exc:  # noqa: BLE001
            log.exception("building the plan failed")
            self.q.put(("error", gen, f"Couldn't read your build: {exc}"))
            return
        if gen != self.gen or self.current is None:
            return
        self.current["prompt"] = prompt
        self._run_claude(gen, prompt, mode)

    def _plan_prompt(self) -> str:
        character = core.read_notes()
        pob = self._load_pob()
        area = self._read_area()
        data = gems.load_pob_data()
        lvl = core.game_level(area, pob) or (core._int(pob.get("level"), 0) if pob else None) or None
        if self.current is not None:
            self.current["pob"] = pob
        contrib = report = None
        eng = self.engine
        if pob and eng.state in ("starting", "ready"):
            try:
                eng.wait(30)
                report = eng.gear_report(pob, pob.get("swaps"), timeout=20)
                contrib = engine_mod.contribution_lines(report)
            except Exception as exc:  # noqa: BLE001 - the plan still works without PoB's numbers
                log.warning("PoB gear report failed: %s", exc)
        extra = core.area_section(area, pob) + core.sync_section(area, pob, (data or {}).get("quests"))
        for sec in (core.skills_section(pob, data), tree_mod.tree_section(pob, data, contrib),
                    items.gear_report_section(pob, data, contrib, lvl, (area or {}).get("area_level")),
                    items.bound_section(pob, data), engine_mod.unset_section(report),
                    swaps_mod.prompt_section((pob or {}).get("swaps") or []),
                    self._craft_cost_lines("", omens=False), builds.build_section(pob), core.playbook_section()):
            if sec:
                extra += [""] + sec
        return core.build_plan_prompt(character, pob, extra)

    # ------------------------------------------------------------------ check-up: why you die, what helps
    def _checkup_key(self) -> str:
        """What a check-up depends on: your save, the gear you marked and where the game log says you are."""
        pob, area = self._load_pob(), self._read_area() or {}
        return repr((self._save_key(pob), (pob or {}).get("swaps"), {k: v for k, v in area.items() if k != "log_mtime"}))

    def open_checkup(self) -> None:
        """The Check-up button: the last one, unless something changed since."""
        c = self.checkup
        if c and not c["error"] and not c["killer"] and c["key"] == self._checkup_key():
            self.show_checkup()
        else:
            self.start_checkup()

    def start_checkup(self, group: int | None = None, killer: str = "") -> None:
        """Measure the build in the background. group: the skill to look at, else the one you picked for
        this save, else Path of Building's main skill.
        killer: the damage type from the Death Recap, to look for fixes against that only."""
        self.open_page("Check-up", "What kills you, what holds you back, what helps most")
        self.check_n += 1  # a check-up that's still running stops trying things
        self.check_page = self.page
        n, eng, pob = self.check_n, self._use_engine(), self._load_pob()
        again = [("Check again", lambda: self.start_checkup(group, killer)), ("Compare with your build guide", self.start_plan)]
        if not pob:
            self.checkup = None
            self.set_body("- The check-up needs your character in Path of Building 2.\n"
                          "> In PoB2: Import/Export Build > import your character, then Ctrl+S.", again)
            return
        if eng.state not in ("starting", "ready") or self.cfg.get("pob_engine") is False:
            self.checkup = None
            why = (f"Path of Building's engine isn't running: {eng.error}" if eng.error
                   else "Path of Building's engine is switched off (pob_engine in config.json).")
            self.set_body(f"- {why}", again)
            return
        if group is None and self.checkup and self._save_key(self.checkup["pob"]) == self._save_key(pob):
            group = self.checkup["group"]
        area, data = self._read_area(), gems.load_pob_data()
        self.checkup = {"pob": pob, "area": area, "group": group, "killer": killer, "check": None, "searching": True, "error": "", "at": time.strftime("%H:%M"),
                        "key": self._checkup_key()}
        self.show_checkup(new_page=False)

        def run() -> None:
            t0, check = time.time(), None
            try:
                if eng.state == "starting":
                    eng.wait()
                check = checkup_mod.examine(eng, pob, area, group, killer, data)
                self.q.put(("checkup", n, check, True, ""))
                fixes = checkup_mod.find_fixes(eng, pob, data, check, area, wanted=lambda: n == self.check_n)
                self.q.put(("checkup", n, dataclasses.replace(check, fixes=fixes), False, ""))
                log.info("check-up done in %.1fs, %d fixes", time.time() - t0, len(fixes))
            except Exception as exc:  # noqa: BLE001 - say so, or the page would wait forever
                log.exception("check-up failed")
                self.q.put(("checkup", n, check, False, str(exc)[:200]))
        threading.Thread(target=run, daemon=True).start()

    def _on_checkup(self, n: int, check, searching: bool, error: str) -> None:
        if n != self.check_n or not self.checkup:
            return
        self.checkup.update(check=check, searching=searching, error=error)
        if self.page == self.check_page and not getattr(self, "compact", False):
            self.show_checkup(new_page=False)  # never on top of something you opened since

    def show_checkup(self, new_page: bool = True) -> None:
        c = self.checkup
        if not c:
            self.start_checkup()
            return
        if new_page:
            self.open_page("Check-up", "")
            self.check_page = self.page
        pob, area, check = c["pob"], c["area"], c["check"]
        level = check.enemy["level"] if check else (area or {}).get("area_level")
        self.base_lbl.config(text=f"{core.pob_short(pob)}" + (f" \u00b7 area level {level}" if level else ""))
        links = [("Compare with your build guide", self.start_plan)]
        if c["error"]:
            links.insert(0, ("Check again", lambda: self.start_checkup(c["group"], c["killer"])))
        self.set_status(f"Measured at {c['at']}" if check else "")
        if not check:
            self.set_body(f"- Path of Building couldn't measure this build: {c['error']}" if c["error"]
                          else "Path of Building's engine is starting, then it measures your build. This takes about 15 seconds\u2026"
                          if self.engine.state == "starting" else "Path of Building is measuring your build\u2026", links)
            return
        # The check-up corrects the resistance penalty itself, so that warning would only confuse.
        notes = [w for w in self._sync_warnings(area, pob) if w != core.penalty_mismatch(area, pob)][:1]
        rows = checkup_mod.report_rows(check, c["searching"], notes)
        line, style = checkup_mod.verdict(check)
        self.set_verdict(line, PLAN_COLOURS[style])
        if not c["searching"]:
            rows.append([("Check again", "link", ("again",)), ("  \u00b7  ", "dim", None),
                         ("Compare with your build guide", "link", ("plan",))])
        if c["error"]:
            rows.append([(f"\u2212 Trying changes failed: {c['error']}", "bad", None)])
        self._expand()
        self._draw_rows(self.text, rows, self._checkup_click)
        self._fit_body(CHECKUP_LINES)

    def _checkup_click(self, action: tuple) -> None:
        if action[0] == "ask":
            self.ask_checkup()
        elif action[0] == "plan":
            self.start_plan()
        elif action[0] == "again":
            self.start_checkup(self.checkup["group"], self.checkup["killer"])
        elif action[0] == "killer":
            self.start_checkup(self.checkup["group"], action[1])
        elif action[0] == "skill":
            self._choose_checkup_skill()
        elif action[0] == "supports":
            self.find_supports()

    def find_supports(self) -> None:
        """Better supports for every damage skill. Only when you click: it takes some seconds."""
        c = self.checkup
        if "supports" in c:
            self.show_supports()
            return
        n, eng, data = self.check_n, self._use_engine(), gems.load_pob_data()
        c.update(supports=[], supports_busy=True, supports_error="")
        self.show_supports()

        def run() -> None:
            t0, found, error = time.time(), [], ""
            try:
                if eng.state == "starting":
                    eng.wait()
                for skill in checkup_mod.supports_for_all(eng, c["pob"], data, c["check"], wanted=lambda: n == self.check_n):
                    found.append(skill)
                    self.q.put(("supports", n, list(found), True, ""))
                log.info("better supports: %d skills in %.1fs", len(found), time.time() - t0)
            except Exception as exc:  # noqa: BLE001 - say so, or the page would wait forever
                log.exception("looking for better supports failed")
                error = str(exc)[:200]
            self.q.put(("supports", n, found, False, error))
        threading.Thread(target=run, daemon=True).start()

    def _on_supports(self, n: int, found: list, busy: bool, error: str) -> None:
        if n != self.check_n or not self.checkup:
            return
        self.checkup.update(supports=found, supports_busy=busy, supports_error=error)
        if self.page == self.supports_page and not getattr(self, "compact", False):
            self._draw_supports()

    def show_supports(self) -> None:
        self.open_page("Better supports", core.pob_short(self.checkup["pob"]))
        self.supports_page = self.page
        self._draw_supports()

    def _draw_supports(self) -> None:
        c = self.checkup
        rows = checkup_mod.supports_rows(c["supports"], c["supports_busy"])
        if c["supports_error"]:
            rows.append([(f"\u2212 Trying supports failed: {c['supports_error']}", "bad", None)])
        rows += [[("", "text", None)], [("Back to the check-up", "link", ("back",))]]
        self._expand()
        self._draw_rows(self.text, rows, lambda _action: self.show_checkup())
        self._fit_body(CHECKUP_LINES)

    def _choose_checkup_skill(self) -> None:
        raw = self.checkup["check"].raw
        self.open_page("Which skill?", "Every skill that does damage in Path of Building")
        self.set_status("")
        rows = [(("\u25c6 " if s["group"] == raw["group"] else "   ") + f"{s.get('name') or 'Skill'}, {s['dps']:,.0f} a second",
                 lambda s=s: self.start_checkup(s["group"], self.checkup["killer"])) for s in sorted(raw["skills"], key=lambda s: -s["dps"])]
        self._show_choices(rows + [("", None), ("Back", self.show_checkup)])

    def ask_checkup(self) -> None:
        """Claude says which of the measured fixes comes first. Only when you click."""
        c = self.checkup
        if not c or not c["check"]:
            self.start_checkup()
            return
        now = self._load_pob()
        if (self._save_key(now), (now or {}).get("swaps")) != (self._save_key(c["pob"]), c["pob"].get("swaps")):
            self.start_checkup(c["group"], c["killer"])  # its fixes may be done by now
            self.set_status("Your save changed: measuring again")
            return

        def prompt() -> str:
            pob, area, data = c["pob"], c["area"], gems.load_pob_data()
            self.current["pob"] = pob
            extra = core.area_section(area, pob) + core.sync_section(area, pob, (data or {}).get("quests"))
            for sec in (checkup_mod.prompt_section(c["check"]), core.skills_section(pob, data), swaps_mod.prompt_section(pob.get("swaps") or []),
                        builds.build_section(pob), core.playbook_section()):
                if sec:
                    extra += [""] + sec
            return core.build_plan_prompt(core.read_notes(), pob, extra, "Say which of the measured changes to make first.")
        self._ask_about_build("checkup", "Check-up", "What to do first", prompt, self.ask_checkup)

    def _read_area(self) -> dict | None:
        path = core.find_client_log(self.cfg)
        return core.read_area_state(path) if path else None

    def _auto_refresh_pob(self) -> None:
        """When the game log shows you levelled past your PoB save, leave a request the patched
        PoB2 picks up (it runs Refresh Everything if that build is open). Off with pob_auto_refresh."""
        if self.cfg.get("pob_auto_refresh", True) is False:
            return
        try:
            pob = self._load_pob_raw()
            if pob and core.request_pob_refresh(self._read_area(), pob, self._pob_refresh_asked):
                log.info("asked PoB to refresh %s", pob["path"])
        except Exception as exc:  # noqa: BLE001 - a nicety; never break the HUD
            log.warning("PoB refresh request: %s", exc)

    def _sync_warnings(self, area: dict | None, pob: dict | None) -> list[str]:
        data = gems.load_pob_data()
        missing = gems.notes_only_skills(core.read_notes(), pob, data) if pob and pob.get("skills") else []
        return core.sync_warnings(area, pob, (data or {}).get("quests"), missing,
                                  patched=engine_mod.has_patched_pob(self.cfg))

    def _refresh_prices(self) -> bool:
        """Start downloading the price feed when it's due. False when there's nothing to wait for."""
        if not self._prices_done.is_set():
            return True   # one is on its way
        if time.time() < self._prices_retry_at or not core.price_feed_stale(self.cfg):
            return False
        self._prices_done.clear()

        def refresh() -> None:
            try:
                core.refresh_price_feed(self.cfg)
                log.info("price feed refreshed")
                self.q.put(("prices",))
            except Exception as exc:  # network trouble must never break checks
                self._prices_retry_at = time.time() + PRICES_RETRY_S
                log.warning("price feed refresh failed: %s", exc)
            finally:
                self._prices_done.set()
        threading.Thread(target=refresh, daemon=True).start()
        return True

    def _on_prices(self) -> None:
        """New prices: the start screen says how old they are, so draw it again. The footer stays."""
        if self.home and not self.working and not self._update_busy:
            status = self.status_lbl.cget("text")
            self._show_welcome()
            self.set_status(status)

    def set_live_prices(self, on: bool) -> None:
        self.cfg["live_prices"] = bool(on)
        self._prices_retry_at = 0.0
        if on:
            self._refresh_prices()

    def _price_lines(self, item_text: str, gem: dict | None = None) -> list[str]:
        """Market value from the price feed. Prices are normally fetched while you play; if they're
        still due now, give the download a moment. Nothing at all when prices are off."""
        if not core.price_feed_url(self.cfg):
            return []
        feed = self._price_feed()
        price = core.lookup_price(feed, item_text)
        if gem and not price:
            return gems.price_section(gem, item_text, feed)
        return core.price_section(price, item_text, feed)

    def _price_feed(self) -> dict | None:
        if self._refresh_prices():
            self.root.update_idletasks()  # show the page first
            self._prices_done.wait(PRICES_WAIT_S)
        return core.load_price_feed()

    def _craft_cost_lines(self, context: str, omens: bool = True) -> list[str]:
        if not core.price_feed_url(self.cfg):
            return []
        try:
            return core.crafting_prices_section(core.load_price_feed(), context, omens)
        except Exception as exc:  # noqa: BLE001 - prices are a nicety
            log.warning("crafting prices: %s", exc)
            return []

    # ------------------------------------------------------------------ crafting: goals, budget and routes
    def _same_craft(self, item_text: str) -> bool:
        """Is this the session's item, one step on? Also when Claude hadn't answered (or failed) before the step:
        the item as it was at the last F3 counts too."""
        c = self.craft
        if not c:
            return False
        steps, seen = c["steps"], c.get("seen")
        if seen and (not steps or steps[-1]["item"] != seen):
            steps = steps + [{"item": seen, "answer": ""}]
        return core.same_craft_item(dict(c, steps=steps), item_text)

    def _steps_before(self, item_text: str) -> list[dict]:
        """The session's steps, without the last one when the item hasn't changed since."""
        steps = self.craft["steps"] if self.craft else []
        return steps[:-1] if steps and steps[-1]["item"] == item_text else steps

    def _note_step(self, item_text: str) -> None:
        """The item changed since the last F3: work out what that step cost."""
        c = self.craft
        if c.get("seen") == item_text:
            return
        try:
            advice = c["steps"][-1]["answer"] if c["steps"] else ""
            used = craft_plan.used_between(c.get("seen") or "", item_text, advice, gems.load_pob_data())
            c["spent"] = c.get("spent", 0.0) + craft_plan.cost_of(used, craft.prices_in_ex(core.load_price_feed()))
            log.info("crafting step: %s", ", ".join(used) or "nothing recognised")
        except Exception:  # noqa: BLE001 - only the "spent" figure
            log.exception("working out the step's cost failed")
        c["last"] = time.time()
        plan = c.get("plan")
        c["before"] = plan.best if plan and plan.wants and not plan.why_not else None
        c["seen"] = item_text

    def _work_out_plan(self, item_text: str, ask: int | None = None) -> None:
        """Goals and routes in the background, so the window never hangs. ask: the check that waits for them."""
        self.plan_n += 1
        n, c, t0 = self.plan_n, self.craft, time.time()
        pob, data = self._load_pob(), gems.load_pob_data()
        limit, spent, aims, picked = craft_plan.budget(self.cfg), c.get("spent", 0.0), c.get("aims"), c.get("picked", False)
        self._refresh_prices()
        if ask is not None and pob and self.engine.state == "starting":
            self.holdup = "Starting Path of Building"

        def run() -> None:
            plan = None
            try:
                self._prices_done.wait(PRICES_WAIT_S)
                compare = self._pob_compare(pob, wait=ask is not None)
                damage = craft_plan.damage_by_pob(compare, item_text, data) if compare and aims is None else None
                plan = craft_plan.make_plan(item_text, data, pob, core.load_price_feed(), limit, spent, aims, damage, picked)
                if plan and compare:
                    try:
                        plan.lands = craft_plan.try_finished(plan, item_text, compare, data)
                    except Exception as exc:  # noqa: BLE001 - PoB busy or gone: the routes don't need it
                        log.warning("trying the finished item in PoB failed: %s", exc)
                log.info("crafting routes worked out in %.1fs", time.time() - t0)
            except Exception:  # noqa: BLE001 - the answer still works without them
                log.exception("crafting routes failed")
            self.q.put(("plan", n, item_text, plan, ask))
        threading.Thread(target=run, daemon=True).start()

    def _pob_compare(self, pob: dict | None, wait: bool):
        """compare(item text) for this character by PoB's own engine; None when it isn't up. wait: give one that
        is starting a few seconds (never on the window's own thread)."""
        eng = getattr(self, "engine", None)
        if not eng or not pob or self.cfg.get("pob_engine") is False:
            return None
        end = time.time() + ENGINE_WAIT_S
        while wait and eng.state == "starting" and time.time() < end:
            time.sleep(0.1)
        if eng.state != "ready":
            return None
        return lambda text: eng.compare(pob, text, timeout=3.0, swaps=pob.get("swaps"))

    def _on_plan(self, n: int, item_text: str, plan, ask: int | None) -> None:
        if n != self.plan_n or not self.craft:
            return
        self.craft["plan"] = plan
        if plan and self.craft["aims"] is None and plan.aims:
            self.craft["aims"] = plan.aims  # the suggestion stays the goal for the whole session
        if ask is not None and ask != self.gen:
            return  # another check has started since
        if not self.viewing:
            self.show_plan()
        if ask is not None and self.current:
            self._ask_claude(ask, item_text, self.current["mode"])

    def show_plan(self) -> None:
        """Draw the crafting panel, if the answer on screen belongs to the crafting session."""
        box, c = self.plan_box, self.craft
        if not c or not self.current or self.current.get("mode") not in ("craft", "craft_next"):
            box.pack_forget()
            return
        plan = c.get("plan")
        if plan:
            rows = craft_plan.panel_rows(plan, c.get("before"), c.get("pick"))
        elif not core.price_feed_url(self.cfg):
            rows = [[("Goals, odds and costs need market prices: ", "dim", None), ("switch them on in Setup", "link", ("setup",))]]
        elif self._prices_done.is_set() and core.load_price_feed() is None:
            rows = [[("No goals, odds or costs: market prices couldn't be downloaded.", "dim", None)]]
        else:
            box.pack_forget()  # still downloading, or no routes for this item
            return
        self._draw_rows(box, rows, self._plan_click)
        self._expand()
        if not box.winfo_manager():
            above = self.verdict_lbl if self.verdict_lbl.winfo_manager() else self.base_lbl
            box.pack(fill="x", padx=10, pady=(2, 2), after=above)
        box.update_idletasks()
        lines = box.count("1.0", "end", "displaylines")
        box.configure(height=max(1, lines[0] if isinstance(lines, tuple) else int(lines or 1)), state="disabled")
        self._fit_body()

    def _draw_rows(self, box: tk.Text, rows: list, on_click) -> None:
        """Lines of (text, style, action) pieces; an action makes the piece clickable."""
        box.configure(state="normal")
        box.delete("1.0", "end")
        for i, row in enumerate(rows):
            if i:
                box.insert("end", "\n")
            for j, (text, style, action) in enumerate(row):
                tag = f"do{i}_{j}"
                box.insert("end", text, (style, tag) if action else (style,))
                if action:
                    self._clickable(box, tag, lambda a=action: on_click(a))

    @staticmethod
    def _on_click(box: tk.Text, tag: str, action) -> None:
        """When the button comes up: a new page under a button that's still down would get text selected in it.
        Letting go somewhere else cancels the click, as in other programs."""
        def released(event) -> None:
            if tag in box.tag_names(f"@{event.x},{event.y}"):
                action()
        box.tag_bind(tag, "<ButtonRelease-1>", released)

    @staticmethod
    def _clickable(box: tk.Text, tag: str, action) -> None:
        box.tag_configure(tag, underline=True)
        App._on_click(box, tag, action)
        box.tag_bind(tag, "<Enter>", lambda _e: box.tag_configure(tag, foreground=GOLD))
        box.tag_bind(tag, "<Leave>", lambda _e: box.tag_configure(tag, foreground=""))

    def _plan_click(self, action: tuple) -> None:
        if not self.craft:
            return
        kind = action[0]
        if kind == "aim":
            self._choose_roll(action[1])
        elif kind == "add":
            self._choose_mod(None)
        elif kind == "budget":
            self._choose_budget()
        elif kind == "spent":
            self._correct_spent()
        elif kind == "setup":
            self.open_setup()

    def _choose_roll(self, i: int) -> None:
        """One goal: its lowest roll, another mod, or no goal."""
        plan = self.craft["plan"]
        aim, others = plan.aims[i], [a for n, a in enumerate(plan.aims) if n != i]
        self.open_page("Lowest roll that counts", "Better rolls count too. Lower is likelier and cheaper.")
        rows = [(("\u25c6 " if a.tier == aim.tier else "   ") + label, lambda a=a: self.set_aims([*plan.aims[:i], a, *plan.aims[i + 1:]]))
                for label, a in craft_plan.tier_choices(plan.item, aim)]
        self._show_choices(rows + [("", None), ("Aim for another mod instead", lambda: self._choose_mod(i)),
                                   ("Remove this goal", lambda: self.set_aims(others)), ("Back", self.back_to_craft)])

    def _choose_mod(self, i: int | None) -> None:
        """Every mod this base can roll. i: the goal to replace, None: one more."""
        plan = self.craft["plan"]
        self.open_page("Which mod?", "Everything this base can roll at its item level")
        rows = [("Back", self.back_to_craft)]
        for side, choices in craft_plan.mod_choices(plan.item, plan.aims).items():
            rows += [("", None), (f"{side}es".upper(), None)]
            for label, a in choices:
                new = [*plan.aims, a] if i is None else [*plan.aims[:i], a, *plan.aims[i + 1:]]
                rows.append((label, lambda new=new: self.set_aims(new)))
        self._show_choices(rows)

    def _choose_budget(self) -> None:
        now = craft_plan.budget(self.cfg)
        self.open_page("Crafting budget", "The most one item may cost. VISR remembers it.")
        self._show_choices([(("\u25c6 " if v == now else "   ") + f"{craft_plan.money(v)} Exalted Orbs", lambda v=v: self.set_budget(v))
                            for v in craft_plan.BUDGETS]
                           + [("", None), ("Another amount", self._type_budget), ("Back", self.back_to_craft)])

    def _type_budget(self) -> None:
        text = self._ask_text("Crafting budget", "How many Exalted Orbs may one item cost?")
        if text is None:
            return
        v = craft_plan.as_budget(text)
        if v is None:
            self.set_status("Type a number above 0, for example 40")
            return
        self.set_budget(v)

    def _correct_spent(self) -> None:
        """VISR works out the cost of each step from the item; the player knows better."""
        c = self.craft
        text = self._ask_text("Spent so far", "How many Exalted Orbs have you spent on this item?",
                              craft_plan.money(c["spent"]).replace(",", ""))
        if text is None:
            return
        v = 0.0 if text.strip() in ("0", "0.0") else craft_plan.as_budget(text)
        if v is None:
            self.set_status("Type a number, for example 4.5")
            return
        c["spent"] = v
        self._plan_changed()

    def set_budget(self, v: float) -> None:
        self.cfg["craft_budget"] = int(v) if v == int(v) else v
        core.save_config(self.cfg)
        self._plan_changed()

    def set_aims(self, aims: list) -> None:
        self.craft.update(aims=list(aims), picked=True, before=None)  # the last chance was for another goal
        self._plan_changed()

    def _plan_changed(self) -> None:
        """New goal or budget: new routes at once. Claude is only asked again when you click, or if it was
        still answering about the old plan."""
        cur = self.current
        if not self.craft or not cur or cur.get("mode") not in ("craft", "craft_next"):
            return
        if self.working and not self.followup_q:
            self.start_check(cur["item"], cur["mode"])
            return
        self.craft.update(stale=True, pick=None)
        self.back_to_craft()
        self._work_out_plan(cur["item"])

    def ask_about_plan(self) -> None:
        cur = self.current
        if cur and self.craft:
            self.start_check(cur["item"], cur["mode"])

    def back_to_craft(self) -> None:
        """From a list of choices to the crafting answer."""
        if self.working:
            self.viewing = True
            self._back_to_answer()
            return
        cur = self.current
        if not cur:
            return
        self.set_header(*cur["header"])
        if cur.get("answer"):
            self._show_last_verdict()
            self._render_answer(self._last_text, partial=False)
            self.show_ask()
        elif cur.get("failed"):
            self._show_failure(*cur["failed"])
        self.show_plan()

    def _show_choices(self, rows: list[tuple]) -> None:
        """A page of lines to click: (text, action), or (text, None) for a heading."""
        self.set_body("\n".join(text for text, _do in rows))
        for i, (_text, do) in enumerate(rows):
            if do:
                tag = f"pick{i}"
                self.text.tag_add(tag, f"{i + 1}.0", f"{i + 1}.end")
                self.text.tag_configure(tag, foreground=GOLD, underline=False)
                self._on_click(self.text, tag, do)
                self.text.tag_bind(tag, "<Enter>", lambda _e, t=tag: self.text.tag_configure(t, underline=True))
                self.text.tag_bind(tag, "<Leave>", lambda _e, t=tag: self.text.tag_configure(t, underline=False))

    def _load_pob_raw(self) -> dict | None:
        path = core.find_pob_build(self.cfg)
        pob = core.load_pob_build(path) if path else None
        if path and not pob:
            log.warning("couldn't read PoB build %s", path)
        return pob

    def _load_pob(self) -> dict | None:
        """Your PoB save, with the gear you marked "I equipped this" since that save put in."""
        raw = self._load_pob_raw()
        return swaps_mod.apply(raw, swaps_mod.load(raw) if raw else [], gems.load_pob_data())

    def _pob_calc(self, pob: dict | None, item_text: str) -> list[str]:
        """PoB's own numbers for equipping this item, when the engine is up."""
        eng = getattr(self, "engine", None)
        if not eng or not pob or eng.state == "off" or self.cfg.get("pob_engine") is False:
            return []
        if eng.state == "starting":
            return engine_mod.compare_section(None, "Path of Building engine still starting")
        if eng.state == "failed":
            return engine_mod.compare_section(None, eng.error)
        try:
            res = eng.compare(pob, item_text, timeout=3.0, swaps=pob.get("swaps"))
            if self.current is not None and isinstance(res, dict):
                self.current["equip_slots"] = res.get("equip_slots") or []
            return engine_mod.compare_section(res)
        except Exception as exc:  # noqa: BLE001 - never block a check on PoB
            log.warning("PoB compare failed: %s", exc)
            return engine_mod.compare_section(None, str(exc)[:200])

    def restart_engine(self):
        """A fresh PoB engine (PoB updated, or a different PoB folder chosen in Setup)."""
        self._stop_engine()
        return self._use_engine()

    def _stop_engine(self) -> None:
        self.engine.stop()
        self.engine = engine_mod.PobEngine(self.cfg)
        self._engine_preloaded = None

    def _use_engine(self):
        """Path of Building's engine, started if it isn't running."""
        self._engine_used = time.time()
        if self.engine.state == "off":
            self.engine.start()
        return self.engine

    def _engine_follows_game(self, now: float) -> None:
        """The engine takes about 200 MB, so it only runs while you play, and in Setup, which shows whether it works.
        Check-up and What next? start it when they need it."""
        if self.setup_win is not None or self._game_focused():
            self._use_engine()
        elif self.engine.state == "ready" and now - self._engine_used > ENGINE_IDLE_S:
            self._stop_engine()

    def _engine_preload(self) -> None:
        """Load the newest PoB save into the engine in the background, so F2 doesn't wait."""
        eng = getattr(self, "engine", None)
        if eng and eng.outdated() and not self.working:
            log.info("Path of Building was updated; restarting the PoB engine")
            eng = self.restart_engine()
        if not eng or eng.state != "ready":
            return
        pob = self._load_pob()
        swaps = pob.get("swaps") if pob else None
        key = (pob["path"], pob.get("mtime"), repr(swaps)) if pob else None
        if not pob or key == self._engine_preloaded:
            return
        self._engine_preloaded = key

        def run() -> None:
            try:
                eng.ensure_loaded(pob, swaps, timeout=20)
            except Exception as exc:  # noqa: BLE001
                log.info("PoB preload: %s", exc)
        threading.Thread(target=run, daemon=True).start()

    def _kill_proc(self) -> None:
        p = self.proc
        if p:
            plat.kill_tree(p)
        self.proc = None

    def _run_claude(self, gen: int, prompt: str, mode: str = "check", followup: bool = False) -> None:
        exe = core.find_claude(self.cfg)
        if not exe:
            self.q.put(("error", gen, "Claude Code CLI not found. Install it and log in, "
                                      "or set claude_path in config.json."))
            return
        args = core.build_args(exe, self.cfg, mode, core.FOLLOWUP_INSTRUCTION if followup else None)
        try:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, cwd=str(core.APP_DIR), **plat.child_options())
        except OSError as exc:
            self.q.put(("error", gen, f"Couldn't start Claude Code: {exc}"))
            return
        self.proc = proc
        err: list[bytes] = []
        reader = threading.Thread(target=lambda: err.append(proc.stderr.read()), daemon=True)
        reader.start()
        timed_out = []

        def _timeout() -> None:
            timed_out.append(True)
            plat.kill_tree(proc)

        timer = threading.Timer(float(self.cfg.get("timeout_s", 90)), _timeout)
        timer.start()
        try:
            proc.stdin.write(prompt.encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass
        streamed, final, meta, error, holdup = "", None, {}, None, ""
        try:
            for raw in proc.stdout:
                if gen != self.gen:
                    break
                ev = core.parse_stream_line(raw.decode("utf-8", "replace"))
                if not ev:
                    continue
                if ev[0] == "delta":
                    streamed += ev[1]
                    if holdup:
                        holdup = ""
                        self.q.put(("holdup", gen, ""))
                    self.q.put(("text", gen, streamed))
                elif ev[0] == "assistant" and not streamed:
                    streamed = ev[1]
                    self.q.put(("text", gen, streamed))
                elif ev[0] == "final":
                    final, meta = ev[1], ev[2]
                elif ev[0] == "retry":
                    holdup = core.retry_text(ev[1])
                    self.q.put(("holdup", gen, holdup))
                elif ev[0] == "error":
                    error = ev[1]
            proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass
        except Exception:  # noqa: BLE001 - say that it failed, or the window would wait forever
            log.exception("reading Claude's answer failed")
        finally:
            timer.cancel()
        if gen != self.gen:
            return
        text = final if final else streamed
        if error or final is None or not text:   # without a final message, the text is only the first part
            reader.join(2)  # it may still be reading what Claude said
            stderr = core.redact_secrets(b"".join(err).decode("utf-8", "replace").strip())  # before a cut hides what it is
            msg = error or stderr[-400:] or (f"Claude stopped (code {proc.returncode}) "
                                             f"{'before the end of' if streamed else 'without'} an answer.")
            if timed_out:
                msg = f"No answer within {self.cfg.get('timeout_s', 90)}s (timeout_s in config.json)."
                if holdup:
                    msg = f"{holdup} for {self.cfg.get('timeout_s', 90)}s without an answer."
            msg = core.redact_secrets(msg)  # Claude Code's own error text goes to the HUD and the log
            log.warning("claude failed: %s", msg)
            self.q.put(("error", gen, msg, streamed))
        else:
            self.q.put(("done", gen, text, meta))

    # ------------------------------------------------------------------ main-thread event pump
    def _pump(self) -> None:
        latest = None
        try:
            while True:
                msg = self.q.get_nowait()
                try:
                    if msg[0] == "text":
                        latest = msg[2] if msg[1] == self.gen else latest
                    else:
                        latest = None if msg[0] in ("done", "error") and msg[1] == self.gen else latest
                        self._handle(msg)
                except Exception:  # noqa: BLE001 - one bad message must not stop hotkeys and answers for good
                    log.exception("handling %s failed", msg[0])
        except queue.Empty:
            pass
        try:
            if latest is not None and self.working and not self.viewing:
                self._render_answer(latest, partial=True)
        finally:
            self.root.after(40, self._pump)

    def _handle(self, msg: tuple) -> None:
        kind = msg[0]
        if kind == "hotkey":
            self._on_hotkey(msg[1])
        elif kind == "key":
            self._on_game_key(msg[1])
        elif kind == "tray":
            self._on_tray(*msg[1:])
        elif kind == "update":
            self._on_update(*msg[1:])
        elif kind == "plan":
            self._on_plan(*msg[1:])
        elif kind == "checkup":
            self._on_checkup(*msg[1:])
        elif kind == "supports":
            self._on_supports(*msg[1:])
        elif kind == "prices":
            self._on_prices()
        elif msg[1] != self.gen:
            return  # stale answer from an older check
        elif kind == "gem":
            self._ask_claude(msg[1], msg[2], "gem", msg[3])
        elif kind == "holdup":
            self.holdup = msg[2]
        elif kind == "done":
            self._finish(msg[2], msg[3])
        elif kind == "error":
            self._show_failure(*msg[2:])

    def _show_failure(self, message: str, partial: str = "") -> None:
        """Say what went wrong and what to do. The first part of an answer stays readable, but is
        marked as cut off and isn't kept in History."""
        self.working = False
        self._back_to_answer()
        if self.current is not None:
            self.current["failed"] = (message, partial)  # to show again after a list of crafting choices
        asked = (self.current or {}).get("followups")
        self.followup_q = asked[-1][0] if asked else None  # the last one answered, not the one that failed
        title, advice, setup = core.explain_failure(message)
        body = f"- {message}\n> {advice}"
        if partial.strip():
            title = "ANSWER CUT OFF"
            body += "\n\nThe first part, which may be missing the important bit:\n" + partial.replace("**", "").strip()
        self.set_verdict(title, VERDICT_COLOURS["down"])
        links = [("Try again", self.try_again)] if self.try_again else []
        if setup:
            links.append(("Open Setup", self.open_setup))
        self.set_body(body, links)
        self.set_status("Not answered \u00b7 details in visr.log")
        self._schedule_auto_hide()

    def _render_answer(self, text: str, partial: bool, stored: bool = False) -> None:
        """stored: an answer from History, without the links and question of the current one."""
        if partial and "\n" not in text:
            return  # wait until the verdict line is complete
        if partial:  # the finished answer has it already
            text = core.warn_permanent(text, items.bound_names(gems.load_pob_data()))
        verdict, body = core.split_verdict(text)
        if verdict:
            self.set_verdict(verdict, VERDICT_COLOURS[core.verdict_kind(verdict)])
        q = None if stored else self.followup_q
        if not verdict and not partial and not q:
            self.set_verdict("")  # not "Consulting Claude" over a finished answer
        if not partial and not stored:
            self._last_text = text
        links = []
        mode = getattr(self, "mode", "")
        if not partial and not stored:
            if self.craft and mode in ("craft", "craft_next"):
                if self.craft.get("stale"):
                    links.append(("Ask Claude about this plan", self.ask_about_plan))
                    if body:
                        body = "- You changed the plan, so this answer is about the old one.\n" + body
                links.append(("End this crafting session", self.end_craft))
            elif mode == "check" and verdict and core.verdict_kind(verdict) == "craft" and self.current:
                item = self.current["item"]
                links.append((f"Plan the craft ({self.cfg['hotkey_craft'].upper()})", lambda: self.begin_craft(item)))
            elif mode in ("checkup", "plan") and self.checkup:
                links.append(("Back to the check-up", self.show_checkup))
            links += self._equip_links()
            if self.current and self.current.get("prompt"):
                links.append(("Flag this answer", self.flag_answer))
        self.set_body(f"Q: {q}\n{body}" if q else body, links)

    def _equip_links(self) -> list:
        """"I equipped this" for gear checks: one link per slot the item fits."""
        cur = self.current
        if not cur or cur.get("mode") not in ("check", "craft", "craft_next"):
            return []
        done = cur.get("equipped_in")
        if done:
            return [(f"\u2713 Marked as equipped in {done}", lambda: None)]
        slots = cur.get("equip_slots") or swaps_mod.fallback_slots(cur["item"])
        if not slots:
            return []
        if len(slots) == 1:
            s = slots[0]
            return [(f"I equipped this ({s['slot']})", lambda: self.equip_this(s["slot_id"], s["slot"]))]
        def name(s):  # which "Socket #2" is, only PoB shows
            return s["slot"] + (f" ({s.get('replacing') or 'empty'})" if s["slot_id"].startswith("Jewel ") else "")
        return [(f"Equipped in {name(s)}", lambda s=s: self.equip_this(s["slot_id"], s["slot"])) for s in slots]

    def equip_this(self, slot_id: str, label: str) -> None:
        """You put this item on: VISR treats it as worn until your PoB save shows a new import."""
        cur = self.current
        raw = self._load_pob_raw()
        if not cur or not raw:
            self.set_status("No PoB save to update")
            return
        swaps_mod.add(raw, slot_id, label, cur["item"])
        cur["equipped_in"] = label
        log.info("marked as equipped in %s", label)
        self._render_answer(getattr(self, "_last_text", "") or cur.get("answer", ""), partial=False)
        self.set_status(f"{label} updated in VISR until you re-import in PoB")
        self._engine_preloaded = None  # reload PoB's engine with the new gear in the background
        self.root.after(50, self._engine_preload)

    def _ask_text(self, title: str, question: str, value: str = "") -> str | None:
        """A small box to type in; None when cancelled. Then the keyboard goes back to the window you came from:
        Windows would leave it with VISR, where F2 and F3 do nothing."""
        front = self.last_front
        try:
            return simpledialog.askstring(title, question, initialvalue=value, parent=self.root)
        finally:
            self._left_box = time.monotonic()
            self._give_back_focus(front)
            self.root.after(150, self._give_back_focus, front)  # Tk can take it once more while the box closes

    def flag_answer(self) -> None:
        """Save this check (item, what VISR sent, the answer) so bad answers can become test cases."""
        cur = self.current
        if not cur or not cur.get("prompt"):
            return
        note = self._ask_text("Flag this answer", "What was wrong with it? (optional)")
        if note is None:
            return  # cancelled
        path = core.save_flag(cur, note, self.model_name)
        self.set_status(f"Flagged: {path.name}")
        log.info("flagged answer saved to %s", path.name)

    def _finish(self, text: str, meta: dict) -> None:
        self.working = False
        text = core.warn_permanent(text, items.bound_names(gems.load_pob_data()))
        self._back_to_answer()
        crafting = self.craft is not None and (self.current or {}).get("mode") in ("craft", "craft_next")
        if crafting and not self.followup_q:
            self.craft["pick"] = craft_plan.picked_route(text, self.craft.get("plan"))
            self.show_plan()
        self._render_answer(text, partial=False)
        secs = time.time() - self.started_at
        pob = self._load_pob()
        src = f"PoB Lv {pob['level']}, {core.pob_age_text(pob)}" if pob else "character.md"
        lvl = core.game_level(self._read_area(), pob) if pob else None
        if pob and lvl and lvl > core._int(pob.get("level"), 0):
            src = f"PoB Lv {pob['level']} < Lv {lvl}: re-import"
        self.set_status(f"{self.model_name} · {secs:.1f}s · {src}")
        if self.current is not None:
            self.current.pop("failed", None)
            q = self.followup_q
            if q:
                self.current.setdefault("followups", []).append((q, text))
                entry = {k: v for k, v in self.current.items()
                         if k not in ("prompt", "item", "answer", "followups", "equip_slots", "equipped_in", "header", "pob", "answered")}
                entry.update(name="↳ " + (self.current.get("name") or "Item"), answer=f"Q: {q}\n{text}")
            else:
                self.current["answer"] = text
                entry = {k: v for k, v in self.current.items()
                         if k not in ("prompt", "item", "followups", "equip_slots", "equipped_in", "header", "pob", "answered")}
                if self.current.get("mode") in ("craft", "craft_next") and self.craft is not None:
                    self.craft["steps"] = self._steps_before(self.current["item"]) + [{"item": self.current["item"], "answer": text}]
                    self.craft["last"] = time.time()
                    n = len(self.craft["steps"])
                    entry["name"] = f"Craft {n}: {self.current.get('name') or 'Item'}"
                    self.set_status(f"Craft step {n} · {self.model_name} · {secs:.1f}s")
            entry["time"] = self.current["answered"] = time.time()
            self.history = core.add_history(entry)
            self.show_ask()
        self._schedule_auto_hide()

    def _tick(self) -> None:
        try:
            self._every_moment(time.time())
        except Exception:  # noqa: BLE001 - see _pump
            log.exception("the regular checks failed")
        finally:
            self.root.after(250, self._tick)

    def _every_moment(self, now: float) -> None:
        if now >= self._engine_check_at:
            self._engine_check_at = now + 2
            self._engine_follows_game(now)
        if now >= self._update_check_at:
            self._update_check_at = now + 30
            self._check_for_update()
            self._daily_update_check(now)
            self._engine_preload()
            self._auto_refresh_pob()
            self._follow_save()
            if self._game_focused():
                self._refresh_prices()  # ready before you press F2
        self._note_front()
        self._follow_focus()
        if self.working:
            secs = time.time() - self.started_at
            dots = "·" * (int(secs * 2) % 4)
            label = core.MODES[getattr(self, "mode", "check")][2]
            if self.verdict_lbl.cget("text").startswith(label):
                self.set_verdict(f"{label} {dots}", GOLD)
            self.set_status(f"{self.holdup or self.model_name} · {secs:.0f}s")

    # ------------------------------------------------------------------ buttons
    def show_gear(self) -> None:
        pob = self._load_pob()
        if pob and pob["slots"]:
            self.open_page("Equipped gear (Path of Building)", core.pob_summary(pob))
            swapped = {s["slot_id"] for s in pob.get("swaps", [])}
            lines = [f"{slot}: {swaps_mod.item_name(text)}" + ("  (marked in VISR)" if slot in swapped else "")
                     for slot, text in pob["slots"]]
            jewels, empty = tree_mod.jewel_sockets(pob, gems.load_pob_data())
            lines += [f"Jewel: {swaps_mod.item_name(text)}" + ("  (marked in VISR)" if slot in swapped else "") for slot, text in jewels]
            lines += ["Jewel: empty socket"] * len(empty)
            warns = self._sync_warnings(self._read_area(), pob)
            body = "\n".join(lines)
            if warns:
                body += "\n\n" + "\n".join("- " + w for w in warns)
            link = [("What should I do next?", self.start_plan)]
            if swapped:
                body += ("\n\n+ Marked in VISR with \"I equipped this\" since your PoB save; they're used until "
                         "PoB shows new gear in those slots.")
                link.append(("Undo the items marked in VISR", self.clear_swaps))
            self.set_body(body + "\n\n> After gear changes: in PoB, Import Items & Skills, then save.", link)
            return
        if pob:
            self.open_page("Equipped gear (Path of Building)", core.pob_summary(pob))
            self.set_body("- Nothing is equipped in your PoB save.\n> In PoB, Import Items & Skills, then save.")
            return
        self.open_page("Equipped gear", "No Path of Building 2 save found")
        self.set_body("- VISR reads your equipped gear from your latest PoB2 save.\n"
                      "> In PoB2: Import/Export Build > import your character, then Ctrl+S.")

    def clear_swaps(self) -> None:
        swaps_mod.clear()
        if self.current:
            self.current.pop("equipped_in", None)
        self._engine_preloaded = None
        self.root.after(50, self._engine_preload)
        self.show_gear()
        self.set_status("Back to the gear in your PoB save")

    def show_history(self) -> None:
        self.open_page("History", f"Your last {core.HISTORY_MAX} answers · click one to open it")
        if not self.history:
            self.set_body("Nothing yet. Press F2 or F3 over an item.")
            return
        lines = []
        for e in self.history:
            verdict, body = core.split_verdict(e.get("answer", ""))
            if not verdict and body.startswith("Q: "):  # a follow-up has no verdict: show what you asked
                asked = body[3:].split("\n")[0]
                verdict = asked if len(asked) <= 45 else asked[:44].rstrip() + "…"
            lines.append(f"{_when(e)} · {e.get('name') or 'Item'}: {verdict or '?'}")
        self._show_choices([(line, lambda n=n: self.open_history(n)) for n, line in enumerate(lines)])

    def open_history(self, n: int) -> None:
        if n >= len(self.history):
            return
        e = self.history[n]
        cur = self.current
        if cur and not self.working and e.get("time") == cur.get("answered"):
            self._reopen_answer(e)
            return
        self.open_page(e.get("name") or "Item", " · ".join(x for x in (e.get("base"), e.get("class")) if x),
                       RARITY.get(e.get("rarity", ""), GOLD))
        self._render_answer(e.get("answer", ""), partial=False, stored=True)
        self.set_status("From history · " + _when(e))

    def _reopen_answer(self, entry: dict) -> None:
        """The answer you left: with its links and the follow-up box, not as History keeps it."""
        self.open_page(*self.current["header"])
        if self.craft and self.mode in ("craft", "craft_next"):
            self.show_plan()
        self._show_last_verdict()
        self._render_answer(self._last_text, partial=False)
        self.show_ask()
        self.set_status("From history \u00b7 " + _when(entry))

    # ------------------------------------------------------------------ tray icon
    def _start_tray(self) -> None:
        """Tray icon (Win32 on Windows, pystray on Linux); VISR works without one."""
        from visr_tray import SEPARATOR, Item

        def hide_secs(n: int) -> Item:
            return Item("Off" if n == 0 else f"After {n} seconds", "autohide", n, radio=True,
                        checked=lambda: int(self.cfg.get("auto_hide_s") or 0) == n)
        items = [
            Item("Show / hide", "toggle", default=True),
            Item("Restart to install update", "update", visible=lambda: self.update_ready is not None),
            Item("Update available: see what's new", "update_show",
                 visible=lambda: self.update_offer is not None and self.update_ready is None),
            Item("New game data: see what's new", "data_show", visible=lambda: self.data_offer is not None),
            Item("Check-up (why you die, what to do next)", "checkup"),
            Item("History", "history"),
            Item("Setup (Claude, PoB, build profile)", "setup"),
            Item("Auto-hide", submenu=[hide_secs(n) for n in (0, 15, 30, 60)]),
            Item(plat.AUTOSTART_LABEL, "autostart", enabled=plat.autostart_supported(core.is_frozen()),
                 checked=plat.autostart_enabled),
            Item("Updates", submenu=[
                Item("Check for updates now", "update_check"),
                Item("Check once a day", "update_daily", checked=lambda: bool(self.cfg.get("update_check"))),
                Item("Go back to the previous version", "update_back",
                     visible=lambda: updates.previous_version() is not None),
            ]),
            Item("Open VISR folder", "folder"),
            SEPARATOR,
            Item("Quit VISR", "quit"),
        ]
        try:
            self.tray = plat.start_tray(f"VISR {core.build_label()}", core.RESOURCE_DIR / "assets" / "visr.ico",
                                        items, lambda action, arg: self.q.put(("tray", action, arg)))
        except Exception as exc:  # the tray is a nicety; never fail startup over it
            log.warning("tray icon unavailable: %s", exc)
            self.tray = None

    def _on_tray(self, action: str, arg=None) -> None:
        if action == "toggle":
            self.toggle()
        elif action == "history":
            self.show_history()
        elif action == "checkup":
            self.open_checkup()
        elif action == "autohide":
            self.cfg["auto_hide_s"] = int(arg)
            core.save_config(self.cfg)
            self._schedule_auto_hide()
        elif action == "autostart":
            try:
                plat.set_autostart(not plat.autostart_enabled(), core.launch_command())
            except OSError as exc:
                log.warning("autostart change failed: %s", exc)
            if self.tray:
                self.tray.update_menu()
        elif action == "folder":
            try:
                plat.open_path(core.APP_DIR)
            except (AttributeError, OSError):
                pass
        elif action == "update":
            self.install_update()
        elif action == "update_show":
            self.show_update()
        elif action == "data_show":
            self.show_data()
        elif action == "update_check":
            self.check_updates_now()
        elif action == "update_daily":
            self.set_daily_updates(not self.cfg.get("update_check"))
            core.save_config(self.cfg)
        elif action == "update_back":
            self.show_go_back()
        elif action == "setup":
            self.open_setup()
        elif action == "quit":
            self.quit()
        elif action == "menu_closed" and arg not in ("quit", "folder"):  # Explorer comes to the front by itself
            self._tray_menu_closed()
            self.root.after(150, self._tray_menu_closed)

    def _tray_menu_closed(self) -> None:
        """Windows leaves the keyboard with the tray icon's hidden window, where F2 does nothing. Not
        when what you picked opened a window of its own, like Setup."""
        hwnd = getattr(self.tray, "hwnd", None)
        if hwnd and plat.foreground_window() == hwnd:
            self._give_back_focus(self.last_front)

    # ------------------------------------------------------------------ self-update
    def _check_for_update(self) -> None:
        if core.is_frozen():
            new = core.pending_update(Path(sys.executable))
        else:  # running from source: a VISR-new.zip next to visr.py
            new = core.pending_source_update(core.APP_DIR)
        if bool(new) != bool(self.update_ready):
            self.update_ready = new
            if self.tray:
                self.tray.update_menu()
            if new:
                log.info("update ready: %s", new)
                self._mention("Update ready to install")

    # Finding one online (visr_update): only when you ask, or once a day if you turned that on.
    # Downloading and installing always takes a click.
    def set_daily_updates(self, on: bool) -> None:
        self.cfg["update_check"] = bool(on)
        self._online_check_at = 0.0
        if self.tray:
            self.tray.update_menu()

    def _daily_update_check(self, now: float) -> None:
        if (not self.cfg.get("update_check") or self._update_busy or now < self._online_check_at
                or not core.build_info().get("built") or not updates.check_due(updates.load_state(), now)):
            return
        self._start_update_check(manual=False)

    def check_updates_now(self) -> None:
        self.open_page("Updates", f"You're on VISR {core.build_label()}")
        self._update_page = self.page
        if not core.build_info().get("built"):
            self.set_body("- This is a development copy, which VISR doesn't update.\n> Update it with git pull.")
            return
        if self._update_busy:
            self.set_body("Already checking. One moment.")
            return
        self.set_body("Asking GitHub for the latest release...")
        self._start_update_check(manual=True)

    def _start_update_check(self, manual: bool) -> None:
        self._update_busy = True

        def worker() -> None:
            try:
                found = updates.fetch_latest()
                if found and not updates.is_newer(found, core.build_info()):
                    found = None
                # a new version brings its own game data, but one you skipped shouldn't hide newer data
                if not found or found.version == updates.load_state().get("skip"):
                    found = data_mod.fetch_offer() or found
                self.q.put(("update", "checked", found, manual))
            except Exception as exc:  # noqa: BLE001 - never let a check take VISR down
                self.q.put(("update", "check_failed", exc, manual))
        threading.Thread(target=worker, daemon=True).start()

    def _on_update(self, what: str, arg=None, manual: bool = False) -> None:
        """Results from the update threads."""
        if what == "progress":
            self.set_status(f"Downloading the update: {arg}%")
            return
        self._update_busy = False
        waiting = self._update_page == self.page and not self.working  # still looking at "Asking GitHub"
        manual = manual or waiting
        now = time.time()
        if what == "checked":
            state = updates.load_state()
            self.data_offer = None
            if isinstance(arg, data_mod.Offer):
                if manual or arg.digest != state.get("skip_data"):
                    self.data_offer = arg
                    self._online_check_at = now + updates.CHECK_EVERY_S
                arg = None
            if arg is None and not self.data_offer:
                state["checked"] = now
                updates.save_state(state)
            elif arg:  # not saved as checked, so the offer comes back after a restart
                self._online_check_at = now + updates.CHECK_EVERY_S
            self.update_offer = arg if manual or not arg or arg.version != state.get("skip") else None
            if self.tray:
                self.tray.update_menu()
            if waiting:
                if arg:
                    self.show_update()
                elif self.data_offer:
                    self.show_data()
                else:
                    self.set_body("+ No newer version or game data. You're up to date.", self._back_link())
            elif self.update_offer:  # during a check the tray menu and the welcome screen have it
                log.info("update available: %s", arg.version)
                self._mention(f"VISR {arg.version} is out")
            elif self.data_offer:
                log.info("new game data: %s", self.data_offer.day)
                self._mention("New game data is out")
        elif what == "check_failed":
            log.info("update check failed: %s", arg)
            self._online_check_at = now + updates.RETRY_AFTER_S
            if waiting:  # don't write over an answer or another page
                why = str(arg) if isinstance(arg, updates.UpdateError) else "something went wrong"
                self.set_body(f"- Couldn't check for updates: {why}.\n> Try again later, or look at "
                              f"{updates.RELEASES_PAGE}", self._back_link())
        elif what == "data_ready":
            day, self.data_offer = arg.day, None
            if self.tray:
                self.tray.update_menu()
            if waiting:
                self.set_body(f"+ Done. VISR now uses the game data of {day}, from your next check on.")
            elif not self.working:
                self.set_status(f"Game data of {day} in use")
        elif what == "data_failed":
            log.warning("game data download failed: %s", arg)
            why = str(arg) if isinstance(arg, updates.UpdateError) else "something went wrong"
            if waiting:
                self.set_body(f"- Game data not updated: {why}.\n+ VISR keeps working with what it has. Newly published data "
                              "can take five minutes to arrive.",
                              [("Try again", self.show_data)])
            elif not self.working:
                self.set_status("Game data not updated")
        elif what == "downloaded":
            log.info("update downloaded and verified: %s", arg)
            self.update_offer = None
            self.update_ready = arg
            if self.tray:
                self.tray.update_menu()
            if self.working:  # don't cut off an answer you're waiting for
                self.set_status("Update ready: it installs when VISR restarts")
            else:
                self.install_update()
        elif what == "download_failed":
            log.warning("update download failed: %s", arg)
            why = str(arg) if isinstance(arg, updates.UpdateError) else "something went wrong"
            if not waiting:  # don't write over an answer or another page
                self.set_status("Update failed; nothing was changed")
                return
            self.set_header("Update not installed", f"You're still on VISR {core.build_label()}")
            self.set_verdict("")
            self.set_body(f"- Stopped: {why}.\n+ Nothing was changed, and the download was deleted.",
                          [("Try again", self.download_update)] if self.update_offer else None)

    def _update_link(self) -> tuple:
        """The start screen's link for updates: not every desktop has a tray icon."""
        if self.update_ready:
            return ("Restart to install the update", self.install_update)
        if self.update_offer:
            return ("See what's new in the update", self.show_update)
        return ("See the new game data", self.show_data) if self.data_offer else ("Check for updates", self.check_updates_now)

    def _back_link(self) -> list | None:
        """For the update pages: not every desktop has a tray icon."""
        return [("Go back to the previous version", self.show_go_back)] if updates.previous_version() else None

    def show_data(self) -> None:
        """Newer game facts for this version of VISR (visr_data): what changed, and a link to get them."""
        offer = self.data_offer
        if offer is None:
            return
        self.open_page("New game data", f"Published {offer.day} \u00b7 for the VISR you have")
        notes = "\n".join(f"\u2022 {ln}" for ln in offer.changes) or "\u2022 Newer item, gem and passive data."
        self.set_body(f"{notes}\n\n> Facts and numbers only, no new program. VISR gets them from its GitHub page, checks them "
                      "and uses them right away, without a restart.",
                      [(f"Get it ({offer.size / 1e6:.1f} MB)", self.download_data), ("Skip this one", self.skip_data)])

    def skip_data(self) -> None:
        if self.data_offer:
            state = updates.load_state()
            state.update(skip_data=self.data_offer.digest, checked=time.time())
            updates.save_state(state)
            self.data_offer = None
            if self.tray:
                self.tray.update_menu()
        self._show_welcome()

    def download_data(self) -> None:
        offer = self.data_offer
        if offer is None or self._update_busy:
            return
        self._update_busy = True
        self._update_page = self.page
        self.set_body("Getting the new game data...")

        def worker() -> None:
            try:
                self.q.put(("update", "data_ready", data_mod.download(offer)))
            except Exception as exc:  # noqa: BLE001 - shown to the player
                self.q.put(("update", "data_failed", exc))
        threading.Thread(target=worker, daemon=True).start()

    def show_update(self) -> None:
        rel = self.update_offer
        if rel is None:
            return
        self.open_page(f"VISR {rel.version} is available", f"Released {rel.published} \u00b7 you're on "
                       f"{core.build_label()}")
        # a leading "-" would be coloured like a downside
        notes = re.sub(r"^(\s*)[-+~>]\s+", "\\1\u2022 ", rel.notes, flags=re.M) or "No release notes."
        self.set_body(f"{notes}\n\n> VISR downloads it from its GitHub page, checks it against GitHub's checksum and "
                      "restarts. Your files are kept, and you can go back afterwards: Check for updates, or the tray menu.",
                      [(f"Download and install ({rel.size / 1e6:.1f} MB)", self.download_update),
                       ("Skip this version", self.skip_update),
                       ("Full notes", lambda: plat.open_url(updates.RELEASES_PAGE))])

    def skip_update(self) -> None:
        if self.update_offer:
            state = updates.load_state()
            state.update(skip=self.update_offer.version, checked=time.time())
            updates.save_state(state)
            self.update_offer = None
            if self.tray:
                self.tray.update_menu()
        self._show_welcome()

    def download_update(self) -> None:
        rel = self.update_offer
        if rel is None or self._update_busy:
            return
        self._update_busy = True
        self._update_page = self.page
        self.set_body("Downloading and checking the update...")
        last = [-1]

        def progress(got: int, size: int) -> None:
            pct = got * 100 // size
            if pct >= last[0] + 5:
                last[0] = pct
                self.q.put(("update", "progress", pct))

        def worker() -> None:
            try:
                self.q.put(("update", "downloaded", updates.download(rel, progress=progress)))
            except Exception as exc:  # noqa: BLE001 - shown to the player
                self.q.put(("update", "download_failed", exc))
        threading.Thread(target=worker, daemon=True).start()

    def show_go_back(self) -> None:
        name = updates.previous_version()
        if name is None:
            return
        self.open_page("Go back a version", f"You're on VISR {core.build_label()}")
        self.set_body(f"> VISR restarts as {name}. Your files stay as they are.\n"
                      "+ The current version is kept, so you can switch back the same way.",
                      [("Go back and restart", self.go_back), ("Cancel", self.go_home)])

    def go_back(self) -> None:
        staged = updates.stage_previous()
        if staged is None:
            self.set_body("- Couldn't read the previous version. Nothing was changed.")
            return
        mine = core.build_info().get("version")
        if mine:  # don't offer the version you just left; the next one will be
            state = updates.load_state()
            state["skip"] = mine
            updates.save_state(state)
        self.update_ready = staged
        self.install_update()

    def _quit_to_restart(self) -> None:
        """The new version needs a few seconds to start. Say so first, or it looks like a crash."""
        self._restarting = True
        self.open_page("Restarting VISR", "")  # from source the new files are in place: no version to name
        self.set_body("> VISR closes now and comes back by itself in about 15 seconds.\n"
                      "+ You don't need to start it again.")
        self.set_status("Restarting...")  # it said an update is ready
        self.show()  # you may have picked it in the tray menu while VISR was hidden
        self.root.after(RESTART_NOTICE_MS, self.quit)

    def install_update(self) -> None:
        if not self.update_ready or self._restarting:
            return
        if core.is_frozen():
            if plat.launch_swap(Path(sys.executable), self.update_ready):
                self._quit_to_restart()
            else:
                self._install_failed()
            return
        # From source (both OSes): unpack the new files, start the new VISR (it waits for this
        # one to exit) and quit.
        if not core.apply_source_update(core.APP_DIR, self.update_ready):
            log.warning("source update failed: %s", self.update_ready)
            self._install_failed()
            return
        log.info("source update unpacked; restarting")
        if plat.spawn_detached(core.launch_command() + ["--updated", "--after-pid", str(os.getpid())]):
            self._quit_to_restart()

    def _install_failed(self) -> None:
        if not self.working:
            self.open_page("Update not installed", f"You're still on VISR {core.build_label()}")
            self.set_body("- VISR couldn't replace its files, so it keeps running this version.\n"
                          "> Is the disk full, or VISR's folder write-protected?", [("Try again", self.install_update)])
        self.set_status("Update failed; VISR keeps running the current version")

    def open_setup(self) -> None:
        """The setup window: Claude CLI, PoB2 folder, game log and the build profile."""
        self._note_front()  # you may have switched windows since the last look
        if self.setup_win is not None:
            try:
                self.setup_win.bring_back()
                return
            except tk.TclError:
                self.setup_win = None
        self.inventory_open = False  # back to the screen's edge: Setup needs the room beside it
        import visr_setup
        self.setup_win = visr_setup.SetupWindow(self)
        # Not before the click is over: the button would come up over the game, and Setup get no keyboard.
        self.root.after(200, self.reposition)

    def end_craft(self) -> None:
        self.craft = None
        self.show_plan()
        self.set_body("Crafting session ended. F3 on any item starts a new one.")
        self.hide_ask()

    def open_character(self) -> None:
        try:
            plat.open_path(core.CHARACTER_PATH)
        except (AttributeError, OSError) as exc:
            self.set_body(f"- Couldn't open character.md: {exc}")

    def quit(self) -> None:
        self._kill_proc()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        plat.stop_hotkeys()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


# ----------------------------------------------------------------------------- startup
def main(argv: list[str]) -> None:
    note = "updated" if "--updated" in argv else "failed" if "--update-failed" in argv else None
    if "--pob-selftest" in argv:  # no window: writes pob_selftest.txt next to the exe and exits
        engine_mod.selftest(core.load_config(), core.APP_DIR / "pob_selftest.txt")
        return
    if "--after-pid" in argv:  # restarted by an update: let the old VISR finish quitting first
        try:
            plat.wait_for_exit(int(argv[argv.index("--after-pid") + 1]), 20)
        except (IndexError, ValueError):
            pass
    problem = plat.display_problem()
    if problem:  # before any window: there's nowhere to show a message box
        log.error("%s", problem)
        print(problem, file=sys.stderr)
        sys.exit(1)
    problem = visr_bootstrap.folder_problem(core.APP_DIR)
    if problem:
        visr_bootstrap.tell(problem)
        sys.exit(1)
    if not plat.single_instance():
        log.info("another VISR is already running; exiting")
        return
    frozen = bool(getattr(sys, "frozen", False))
    log.info("VISR %s starting%s", core.build_label(), f" ({note})" if note else "")
    if frozen and note != "failed":
        new = core.pending_update(Path(sys.executable))
        if new and plat.launch_swap(Path(sys.executable), new):
            return  # the helper restarts VISR from the new exe
    elif not frozen and note != "failed":
        # From source (both OSes): a VISR-new.zip found at start is installed right away, so
        # updating works even without a tray icon (e.g. GNOME without a tray extension).
        new = core.pending_source_update(core.APP_DIR, min_age_s=0)
        if new:
            if core.apply_source_update(core.APP_DIR, new):
                if plat.spawn_detached(core.launch_command() + ["--updated", "--after-pid", str(os.getpid())]):
                    return
            log.warning("source update at start failed: %s", new)
            note = "failed"
    App(update_note=note).run()


if __name__ == "__main__":
    main(sys.argv[1:])
