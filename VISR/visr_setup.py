"""VISR's setup window: connect Claude, Path of Building 2 and the game log, and create the
build profile (character.md) from the player's build guides and notes.

Opens by itself on first run, and from the HUD's "Setup" button or the tray menu later.
"""
from __future__ import annotations

import logging
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

import visr_core as core

log = logging.getLogger("visr")

BG, PANEL, GOLD, TEXT, DIM, OK, BAD = "#0c0a08", "#17130e", "#d8bd86", "#cfc8bb", "#9d9384", "#86c565", "#de6f5f"

PLACEHOLDER = ("Paste your build guide links here (Mobalytics, Maxroll, poe.ninja, forum, pobb.in, YouTube),\n"
               "plus anything Claude should know: which guide you follow, your playstyle, budget, goals.\n\n"
               "Example:\nhttps://mobalytics.gg/poe-2/builds/...\nFollowing this for league start, "
               "self-found, aiming for maps by the weekend.")


def engine_status(cfg: dict, engine) -> tuple[bool | None, str]:
    """(good, text) for the 'PoB's own numbers' row: install found, LuaJIT there, engine state."""
    import visr_lua
    import visr_pob_engine as pe
    install = pe.find_pob_install(cfg)
    if not install:
        where = ("inside your Wine/Proton prefix: drive_c/users/<you>/AppData/Roaming/"
                 "Path of Building Community (PoE2)" if sys.platform != "win32" else
                 "usually %APPDATA%\\Path of Building Community (PoE2)")
        return False, ("Not found. Browse to the folder that has Launch.lua (" + where + "). Without it, checks "
                       "work but don't get PoB's exact DPS/life/resistance changes.")
    try:
        _, lib = visr_lua.load_library(visr_lua.library_candidates(install, cfg.get("luajit_path")))
    except visr_lua.LuaError as exc:
        return False, f"Found PoB at {install}, but {exc}"
    found = f"Found: {install} (LuaJIT {Path(lib).name})."
    if cfg.get("pob_engine") is False:
        return None, f"{found} Turned off in config.json (pob_engine)."
    state = getattr(engine, "state", "off")
    if engine is None or needs_restart(cfg, engine) and state != "failed":
        return None, f"{found} Press Save and close to start it."
    if state == "failed":
        if str(getattr(engine, "install", None)) == str(install):
            return False, f"PoB found but couldn't start: {engine.error}"
        return None, f"{found} Press Save and close to start it."
    if state == "ready":
        return True, f"Ready: every check gets PoB's own numbers ({install})."
    return None, f"{found} Starting..."


def needs_restart(cfg: dict, engine) -> bool:
    """Would saving this config need a new engine: another PoB folder than the one it runs from (it
    may also have been installed since), or another try after it couldn't start?"""
    import visr_pob_engine as pe
    install = pe.find_pob_install(cfg)
    if cfg.get("pob_engine") is False or engine is None or engine.state == "off":
        return False  # "off": it hasn't started yet and will use this config when it does
    running = getattr(engine, "install", None)
    if not install:
        return running is not None  # stop using the old folder
    return engine.state == "failed" or str(running) != str(install)


def _path(text: str) -> str:
    """A path as typed or pasted: Windows' "Copy as path" puts quotes around it."""
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text


class SetupWindow:
    def __init__(self, app) -> None:
        self.app = app
        self.cfg = app.cfg
        self.q: queue.Queue = queue.Queue()
        self.procs: dict[str, subprocess.Popen] = {}  # the Claude runs going on: "check" and "profile"
        self.running: set[str] = set()
        self.closed = False
        self.on_top = True
        self.had_keyboard = False
        self.wants_notes = False  # the message that asks for them is showing
        self.profile_text = ""
        w = self.win = tk.Toplevel(app.root)
        w.title("VISR setup")
        w.configure(bg=BG)
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", lambda: self._leave(self.close))
        serif = getattr(app, "serif", "Georgia")
        sans = getattr(app, "sans", "Segoe UI")
        self.f_head = (serif, 12, "bold")
        self.f_body = (sans, 10)
        self.f_small = (sans, 9)

        tk.Label(w, text="◆  V I S R   setup  ◆", bg=BG, fg=GOLD, font=(serif, 14, "bold")).pack(pady=(12, 2))
        tk.Label(w, text="Connect your own Claude, Path of Building 2 and game, then tell VISR about your build.",
                 bg=BG, fg=DIM, font=self.f_small).pack(pady=(0, 8))

        self.claude_var = tk.StringVar(value=self.cfg.get("claude_path") or "")
        self.pob_var = tk.StringVar(value=self.cfg.get("pob_build_dir") or "")
        self.log_var = tk.StringVar(value=self.cfg.get("client_log_path") or "")
        self.engine_var = tk.StringVar(value=self.cfg.get("pob_install_dir") or "")

        # The five boxes sit in a canvas: on a screen too low for all of them they scroll, while
        # the title and Save and close stay put.
        self.middle = tk.Frame(w, bg=BG)
        self.canvas = tk.Canvas(self.middle, bg=BG, highlightthickness=0, bd=0)
        self.bar = tk.Scrollbar(self.middle, orient="vertical", command=self.canvas.yview, bg=DIM,
                                activebackground=GOLD, troughcolor=PANEL, bd=0, highlightthickness=0)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        self.body_item = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda _e: self._fill())
        for wheel in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            w.bind(wheel, self._wheel)
        w.bind("<FocusIn>", self._show_focused)  # Tab can reach a box that's scrolled away

        self.claude_status = self._row("1. Claude Code CLI", self.claude_var, "Check",
                                       self.check_claude, browse_file=True,
                                       hint="Uses your own Claude login (run `claude` once in a terminal to sign in).")
        self.pob_status = self._row("2. Path of Building 2 builds folder", self.pob_var, "Browse",
                                    self.browse_pob, hint="Leave empty to find it automatically.")
        self.engine_status = self._row("3. Path of Building 2 program folder (PoB's own numbers)", self.engine_var,
                                       "Browse", self.browse_engine, hint="Leave empty to find it automatically.")
        self.log_status = self._row("4. PoE2 game log (Client.txt)", self.log_var, "Browse",
                                    self.browse_log, hint="Leave empty to find it automatically.")

        box = tk.Frame(self.body, bg=PANEL, padx=10, pady=8)
        box.pack(fill="both", expand=True, padx=12, pady=(6, 4))
        tk.Label(box, text="5. Your build", bg=PANEL, fg=GOLD, font=self.f_head, anchor="w").pack(fill="x")
        tk.Label(box, text="Claude reads the guides and writes your build profile (character.md). "
                           "VISR uses it, with your PoB save, on every check.",
                 bg=PANEL, fg=DIM, font=self.f_small, anchor="w", justify="left", wraplength=560).pack(fill="x")
        tk.Label(box, text="Paste your guide links and notes here:", bg=PANEL, fg=TEXT, font=self.f_body,
                 anchor="w").pack(fill="x", pady=(6, 0))
        self.notes = tk.Text(box, height=7, width=72, bg=BG, fg=TEXT, insertbackground=GOLD, relief="flat",
                             font=self.f_body, wrap="word", padx=6, pady=6, highlightthickness=1,
                             highlightbackground=DIM, highlightcolor=GOLD)
        self.notes.pack(fill="both", expand=True, pady=(2, 4))
        saved = self.cfg.get("profile_sources") or ""
        if saved:
            self.notes.insert("1.0", saved)
        else:
            self.notes.insert("1.0", PLACEHOLDER)
            self.notes.configure(fg=DIM)
            self.notes.bind("<FocusIn>", self._clear_placeholder)
        btns = tk.Frame(box, bg=PANEL)
        btns.pack(fill="x")
        self.make_btn = self._button(btns, "Create build profile", self.create_profile)
        self.make_btn.pack(side="left")
        self._button(btns, "Open profile", lambda: self._open(core.CHARACTER_PATH)).pack(side="left", padx=6)
        # On its own line: next to the buttons there's no room for a whole message.
        self.profile_status = tk.Label(box, text="", bg=PANEL, fg=DIM, font=self.f_small, anchor="w",
                                       justify="left", wraplength=560)
        self.profile_status.pack(fill="x", pady=(4, 0))
        # Claude's answer. Hidden until there is one: an empty box here looks like the place to paste.
        self.result = tk.Frame(box, bg=PANEL)
        tk.Label(self.result, text="Your build profile, written by Claude (to change it, press Open profile):",
                 bg=PANEL, fg=TEXT, font=self.f_body, anchor="w").pack(fill="x", pady=(6, 0))
        self.preview = tk.Text(self.result, height=10, width=72, bg=BG, fg=DIM, relief="flat", font=self.f_small,
                               wrap="word", padx=6, pady=6, highlightthickness=0, state="disabled")
        self.preview.pack(fill="both", expand=True, pady=(2, 0))

        # Side by side, to leave the boxes more room on a low screen.
        ticks = tk.Frame(w, bg=BG)
        ticks.pack(side="bottom", fill="x", padx=12, pady=(4, 0))
        self.update_var = tk.BooleanVar(master=w, value=bool(self.cfg.get("update_check")))
        self.prices_var = tk.BooleanVar(master=w, value=bool(core.price_feed_url(self.cfg)))

        def tick(text, var):
            c = tk.Checkbutton(ticks, text=text, variable=var, bg=BG, fg=TEXT, activebackground=BG,
                               activeforeground=GOLD, selectcolor=PANEL, highlightthickness=0, bd=0,
                               font=self.f_small, anchor="w")
            c.pack(side="left", padx=(0, 14))
            return c
        self.prices_box = tick("Use live market prices (small hourly download)", self.prices_var)
        self.update_box = tick("Check once a day for a new version (you install it)", self.update_var)

        # The boxes get the room that's left: Save and close is always visible.
        foot = tk.Frame(w, bg=BG)
        foot.pack(side="bottom", before=w.pack_slaves()[0], fill="x", padx=12, pady=10)
        self._button(foot, "Save and close", lambda: self._leave(self.save_and_close)).pack(side="right")
        self.foot_note = tk.Label(foot, text="You can reopen this from the Setup button on the HUD or the tray icon.",
                                  bg=BG, fg=DIM, font=self.f_small)
        self.foot_note.pack(side="left")

        # Shown when you close Setup while Claude is still writing: closing would stop it.
        self.leaving = None
        self.ask_leave = tk.Frame(w, bg=PANEL, padx=10, pady=6)
        tk.Label(self.ask_leave, text="Claude is still writing your build profile. Closing Setup stops it.",
                 bg=PANEL, fg=TEXT, font=self.f_body).pack(side="left")
        self._button(self.ask_leave, "Close anyway", lambda: self.leaving()).pack(side="right")
        self._button(self.ask_leave, "Keep waiting", self._stay).pack(side="right", padx=6)
        self.ask_leave_after = foot

        self.middle.pack(fill="both", expand=True)
        self.refresh_status()
        self._fit()
        self._place()
        w.after(100, self._pump)
        try:
            w.focus_force()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ layout helpers
    def _button(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg="#241c12", fg=GOLD, activebackground="#33281a",
                         activeforeground=GOLD, relief="flat", font=self.f_body, padx=10, pady=3,
                         highlightthickness=1, highlightbackground="#9c7f52", cursor="hand2")

    def _row(self, title, var, btn_text, cmd, hint="", browse_file=False):
        f = tk.Frame(self.body, bg=PANEL, padx=10, pady=8)
        f.pack(fill="x", padx=12, pady=3)
        tk.Label(f, text=title, bg=PANEL, fg=GOLD, font=self.f_head, anchor="w").grid(row=0, column=0, sticky="w")
        e = tk.Entry(f, textvariable=var, bg=BG, fg=TEXT, insertbackground=GOLD, relief="flat",
                     font=self.f_body, width=56)
        e.grid(row=1, column=0, sticky="we", pady=3, ipady=3)
        self._button(f, btn_text, cmd).grid(row=1, column=1, padx=(6, 0))
        if browse_file:
            self._button(f, "Browse", lambda: self._browse_file(var, "Claude Code CLI")).grid(row=1, column=2, padx=(6, 0))
        status = tk.Label(f, text=hint, bg=PANEL, fg=DIM, font=self.f_small, anchor="w", justify="left",
                          wraplength=560)
        status.grid(row=2, column=0, columnspan=3, sticky="w")
        f.columnconfigure(0, weight=1)
        return status

    def _clear_placeholder(self, _e=None):
        if self.notes.get("1.0", "end").strip() == PLACEHOLDER.strip():
            self.notes.delete("1.0", "end")
            self.notes.configure(fg=TEXT)

    def _browse_file(self, var, title):
        p = filedialog.askopenfilename(parent=self.win, title=title)
        if p:
            var.set(p)
            self.refresh_status()

    def browse_pob(self):
        p = filedialog.askdirectory(parent=self.win, title="Path of Building 2 'Builds' folder")
        if p:
            self.pob_var.set(p)
            self.refresh_status()

    def browse_engine(self):
        p = filedialog.askdirectory(parent=self.win, title="Path of Building 2's program folder (has Launch.lua)")
        if p:
            self.engine_var.set(p)
            self.refresh_status()

    def browse_log(self):
        p = filedialog.askopenfilename(parent=self.win, title="PoE2 Client.txt (in the game's logs folder)",
                                       filetypes=[("Client.txt", "Client.txt"), ("All files", "*")])
        if p:
            self.log_var.set(p)
            self.refresh_status()

    def _open(self, path: Path):
        try:
            import visr_platform as plat
            plat.open_path(path)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self._set(self.profile_status, f"Couldn't open {path}: {exc}", False)

    def _set(self, label, text, good=None):
        label.configure(text=text, fg=DIM if good is None else (OK if good else BAD))

    def _current_cfg(self) -> dict:
        cfg = dict(self.cfg)
        cfg.update(self._paths())
        return cfg

    def _paths(self) -> dict:
        return {key: _path(var.get()) for key, var in (
            ("claude_path", self.claude_var), ("pob_build_dir", self.pob_var),
            ("client_log_path", self.log_var), ("pob_install_dir", self.engine_var))}

    # ------------------------------------------------------------------ status
    def _refresh_engine(self):
        engine = getattr(self.app, "engine", None)
        self._engine_seen = (engine, getattr(engine, "state", None))
        good, text = engine_status(self._current_cfg(), engine)
        self._set(self.engine_status, text, good)

    def refresh_status(self):
        cfg = self._current_cfg()
        exe = core.find_claude(cfg)
        if exe:
            self._set(self.claude_status, f"Found: {exe}. Press Check to test your login.")
        else:
            self._set(self.claude_status, "Not found. Install Claude Code (https://docs.claude.com/en/docs/"
                                          "claude-code), sign in once with `claude`, or browse to it.", False)
        build = core.find_pob_build(cfg)
        pob = core.load_pob_build(build) if build else None
        if pob:
            self._set(self.pob_status, f"Newest build: {pob['name']} ({core.pob_short(pob)}).", True)
        else:
            self._set(self.pob_status, "No PoB2 build found. In PoB2: Import/Export Build > import your character, "
                                       "then Ctrl+S. VISR also works without it (gear from your notes only).", False)
        self._refresh_engine()
        log = core.find_client_log(cfg)
        if log:
            self._set(self.log_status, f"Found: {log}", True)
        else:
            self._set(self.log_status, "Not found yet (it appears after you start the game once). Optional: "
                                       "it tells VISR your act and level.", None)

    # ------------------------------------------------------------------ running claude
    def _start(self, args, prompt, kind):
        """Run Claude in the background. The login check and the profile can run side by side."""
        if kind in self.running:
            return
        self.running.add(kind)

        def worker():
            error = ""
            try:
                import visr_platform as plat
                proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, cwd=str(core.APP_DIR),
                                        text=True, encoding="utf-8", **plat.child_options())
                self.procs[kind] = proc
                if self.closed:  # Setup was closed while Claude was starting
                    plat.kill_tree(proc)
                try:
                    proc.stdin.write(prompt)
                    proc.stdin.close()
                except OSError:
                    pass  # it stopped early: what it says about that comes below
                final = None
                for line in proc.stdout:
                    ev = core.parse_stream_line(line)
                    if ev and ev[0] in ("delta", "assistant", "final", "error"):
                        if ev[0] == "final":
                            final = ev[1]
                        elif ev[0] == "error":
                            error = ev[1]
                        self.q.put((kind, ev[0], ev[1]))
                proc.wait(timeout=10)
                err = error or proc.stderr.read().strip()  # its answer says more than its error output
                self.q.put((kind, "done", final, proc.returncode or int(bool(error)), err))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.q.put((kind, "done", None, -1, error or str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def check_claude(self):
        exe = core.find_claude(self._current_cfg())
        if not exe:
            self.refresh_status()
            return
        self._set(self.claude_status, "Checking your Claude login...")
        self._start(core.check_claude_args(exe), "", "check")

    def create_profile(self):
        exe = core.find_claude(self._current_cfg())
        text = self.notes.get("1.0", "end").strip()
        if text == PLACEHOLDER.strip():
            text = ""
        if not exe:
            self._set(self.profile_status, "Set up the Claude CLI first (step 1).", False)
            return
        if not text:
            self._set(self.profile_status, "Paste a guide link into the box above first, or type a few lines.", False)
            self.wants_notes = True
            return
        cfg = self._current_cfg()
        build = core.find_pob_build(cfg)
        pob = core.load_pob_build(build) if build else None
        log = core.find_client_log(cfg)
        area = core.read_area_state(log) if log else None
        self.cfg["profile_sources"] = text
        self.profile_text = ""
        self._show_preview("")
        self.make_btn.configure(state="disabled")
        self.started = time.time()
        self._set(self.profile_status, "Claude is reading your guides (this can take a minute or two)...")
        prompt = core.profile_prompt(text, pob, area)
        try:
            import visr_gems
            import visr_tree
            tree = visr_tree.tree_section(pob, visr_gems.load_pob_data())
            if tree:
                prompt += "\n\n" + "\n".join(tree)
        except Exception:  # noqa: BLE001 - the tree is a nice-to-have here
            pass
        self._start(core.build_profile_args(exe, self.cfg), prompt, "profile")

    def _show_preview(self, text, follow=True):
        """follow: keep the newest line in view, for while Claude is writing."""
        p = self.preview
        p.configure(state="normal")
        p.delete("1.0", "end")
        p.insert("1.0", text)
        p.see("end" if follow else "1.0")
        p.configure(state="disabled")
        if text and not self.result.winfo_manager():
            self._show_result()

    def _show_result(self):
        """Show Claude's profile under the buttons, and scroll to it if the boxes don't all fit."""
        self.result.pack(fill="both", expand=True)
        self._fit()
        self.win.update_idletasks()
        self.canvas.yview_moveto(1.0)

    # ------------------------------------------------------------------ fitting the screen
    def _fit(self):
        """Make the window as tall as its boxes need, or as the screen allows."""
        w = self.win
        w.update_idletasks()
        _left, top, _width, height = self.app._screen(w)
        room = height - 80  # 80: title bar and taskbar
        self._body_height = self.body.winfo_reqheight()
        around = w.winfo_reqheight() - self.canvas.winfo_reqheight()
        self.canvas.configure(width=self.body.winfo_reqwidth(), height=max(120, min(self._body_height, room - around)))
        w.update_idletasks()
        lowest = top + max(0, room - w.winfo_reqheight())
        if w.winfo_viewable() and w.winfo_y() > lowest:
            w.geometry(f"+{w.winfo_x()}+{lowest}")
        self._fill()

    def _place(self):
        """Open in the middle of the room left of VISR's own window, every time."""
        w = self.win
        left, top, width, height = self.app._screen(w)
        room = self.app._dock_pos()[0] - left if self.app.visible else width
        w.geometry(f"+{left + max(0, (room - w.winfo_reqwidth()) // 2)}"
                   f"+{top + max(0, min(40, height - 80 - w.winfo_reqheight()))}")

    def _fill(self):
        """Fit the boxes to the canvas, with a scroll bar only when they don't all show."""
        need, have = self.body.winfo_reqheight(), self.canvas.winfo_height()
        if have <= 1:
            return  # not on screen yet
        scrolls = have < need
        if scrolls and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", before=self.canvas)
        elif not scrolls and self.bar.winfo_manager():
            self.bar.pack_forget()
        height = max(need, have)
        self.canvas.itemconfigure(self.body_item, width=self.canvas.winfo_width(), height=height)
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), height))

    def _wheel(self, event):
        up = event.num == 4 or event.delta > 0
        if not self.bar.winfo_manager():
            return
        if event.widget in (self.notes, self.preview):  # those scroll their own text, until its end
            first, last = event.widget.yview()
            if first > 0 if up else last < 1:
                return
        self.canvas.yview_scroll(-1 if up else 1, "units")

    def _show_focused(self, event):
        f = event.widget
        if not self.bar.winfo_manager() or not str(f).startswith(str(self.body) + "."):
            return
        top = f.winfo_rooty() - self.body.winfo_rooty()
        first, have = self.canvas.canvasy(0), self.canvas.winfo_height()
        if top < first or top + f.winfo_height() > first + have:
            self.canvas.yview_moveto(max(0, top - 40) / max(1, self.body.winfo_height()))

    def _pump(self):
        try:
            while True:
                msg = self.q.get_nowait()
                try:
                    self._handle(msg)
                except Exception as exc:  # noqa: BLE001 - say so, and keep listening to Claude
                    log.exception("Setup: handling %s failed", msg[0])
                    self._set(self.profile_status if msg[0] == "profile" else self.claude_status,
                              f"That didn't work: {exc}", False)
        except queue.Empty:
            pass
        if self.win.winfo_exists():
            if self.wants_notes and self.notes.get("1.0", "end").strip() not in ("", PLACEHOLDER.strip()):
                self.wants_notes = False
                self._set(self.profile_status, "")
            if self.body.winfo_reqheight() != self._body_height:  # a status text got longer or shorter
                self._fit()
            engine = getattr(self.app, "engine", None)  # it starts in the background: keep its row true
            if (engine, getattr(engine, "state", None)) != self._engine_seen:
                self._refresh_engine()
            self.win.after(100, self._pump)

    @staticmethod
    def _why(err: str, advice: str) -> str:
        """What went wrong in one line, and what to do; advice is for when the message doesn't tell."""
        lines = core.redact_secrets(err).strip().splitlines()
        detail = (lines[-1] if lines else "no answer")[:200].rstrip(".")
        title, known, _setup = core.explain_failure(detail)
        return f"{detail}. {advice if title == core.UNKNOWN_FAILURE[0] else known}"

    def _handle(self, msg):
        kind, what = msg[0], msg[1]
        if what == "done":
            self.running.discard(kind)
            self.procs.pop(kind, None)
        if kind == "check":
            if what == "done":
                final, code, err = msg[2], msg[3], msg[4]
                if final and "VISR OK" in final:
                    self._set(self.claude_status, "Claude works and you're signed in.", True)
                else:
                    why = self._why(err or final or "", "Open a terminal, run `claude` and sign in, then Check again.")
                    log.warning("Setup's Claude check failed (exit %s): %s", code, why)
                    self._set(self.claude_status, f"Claude didn't answer: {why}", False)
            return
        # profile
        if what == "delta":
            self.profile_text += msg[2]
            self._show_preview(self.profile_text)
        elif what == "assistant" and not self.profile_text:
            self.profile_text = msg[2]
            self._show_preview(self.profile_text)
        elif what == "done":
            self.make_btn.configure(state="normal")
            self._stay()
            final, code, err = msg[2], msg[3], msg[4]
            text = final or self.profile_text
            if code == 0 and text and "# Build profile" in text:
                path = core.save_profile(core.clean_profile(text))
                self.cfg["setup_done"] = True
                core.save_config(self.cfg)
                secs = time.time() - getattr(self, "started", time.time())
                self._set(self.profile_status, f"Saved to {path.name} ({secs:.0f}s). Press Open profile to read or edit it.", True)
                self._show_preview(core.read_notes(path), follow=False)
            else:
                why = self._why(err or "", "Press Create build profile to try again.")
                log.warning("creating the build profile failed (exit %s): %s", code, why)
                self._set(self.profile_status, f"No profile came back: {why}", False)

    # ------------------------------------------------------------------ above the game, not above your browser
    def front_changed(self, own: bool, front: int, game: bool):
        """Called while Setup is open with who has the keyboard. Setup stays above the game, but once
        you go to another program (to copy a guide link, say) it doesn't cover that one."""
        if own:
            self.had_keyboard = True
            if not self.on_top:
                self.on_top = True
                self.win.attributes("-topmost", True)
        elif self.on_top and self.had_keyboard and front and not game:
            import visr_platform as plat
            self.on_top = False
            plat.win_put_behind(self.win, front)

    def bring_back(self):
        """The Setup button, while it's already open."""
        self.on_top = True
        self.win.deiconify()  # it may be minimised
        self.win.attributes("-topmost", True)
        self.win.lift()
        self.win.focus_force()

    # ------------------------------------------------------------------ closing
    def _leave(self, close):
        """Close Setup with close(), after asking when that would stop the profile Claude is writing."""
        if "profile" not in self.running:
            close()
            return
        self.leaving = close
        if not self.ask_leave.winfo_manager():
            self.ask_leave.pack(side="bottom", fill="x", padx=12, after=self.ask_leave_after)
            self._fit()

    def _stay(self):
        if self.ask_leave.winfo_manager():
            self.ask_leave.pack_forget()
            self._fit()

    def save_and_close(self):
        self.cfg.update(self._paths())
        if needs_restart(self.cfg, getattr(self.app, "engine", None)) and hasattr(self.app, "restart_engine"):
            self.app.restart_engine()
        text = self.notes.get("1.0", "end").strip()
        if text and text != PLACEHOLDER.strip():
            self.cfg["profile_sources"] = text
        self.cfg["setup_done"] = True
        if bool(self.update_var.get()) != bool(self.cfg.get("update_check")):
            self.app.set_daily_updates(bool(self.update_var.get()))
        if bool(self.prices_var.get()) != bool(core.price_feed_url(self.cfg)):
            self.app.set_live_prices(bool(self.prices_var.get()))
        try:
            core.save_config(self.cfg)
        except OSError as exc:
            log.warning("saving the settings failed: %s", exc)
            self.foot_note.config(text=f"Couldn't save your settings: {exc.strerror or exc}. They count until "
                                       "you quit VISR.", fg=BAD)
            return
        self.close()

    def close(self):
        self.closed = True
        import visr_platform as plat
        for proc in list(self.procs.values()):
            plat.kill_tree(proc)
        had_keyboard = plat.foreground_is_own()
        self.win.destroy()
        self.app.setup_closed(had_keyboard)
        if self.app.home:  # with what you just set; an answer or another page stays
            self.app._show_welcome()
