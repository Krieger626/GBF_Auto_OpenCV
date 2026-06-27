# -*- coding: utf-8 -*-
import tkinter as tk
from tkinter import scrolledtext
import threading
import time
import os
import queue
from enum import Enum, auto

import random
import ctypes
import cv2
import numpy as np
import pyautogui
import keyboard

# ── Configuration ──────────────────────────────────────────────────────────────
UI_FOLDER     = os.path.join(os.path.dirname(__file__), "UI")
SCAN_INTERVAL      = 1.0   # seconds between each screen scan (normal)
FAST_SCAN_INTERVAL = 0.2   # seconds between scans while waiting after F5
TRANS_CLICK_POS    = (471, 787)   # blind click after F5 to skip transition
TRANS_CLICK_JITTER = 60          # random offset in pixels around that point
CONFIDENCE    = 0.75   # template-match threshold (0–1)
CLICK_DELAY   = 0.5    # seconds to wait after a click
MOVE_DURATION = 0.3    # seconds for the mouse to glide to the target
# ───────────────────────────────────────────────────────────────────────────────

pyautogui.FAILSAFE = False

# Tell Windows this process is DPI-aware so pyautogui and mss agree on coords.
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass


# ── State machine ─────────────────────────────────────────────────────────────
class State(Enum):
    WAIT_NO_AUTO    = auto()  # looking for no_auto.png → click it
    IN_BATTLE       = auto()  # auto + battle both visible → do nothing
    WAIT_RELOAD     = auto()  # auto visible, battle gone → press F5
    WAIT_PLAY_AGAIN = auto()  # after F5: check auto/no_auto/play_again
    AFTER_PLAY_AGAIN = auto() # after play_again: click ok → blind click → check


STATE_LABELS = {
    State.WAIT_NO_AUTO:     ("[ ] Waiting for Auto button", "#f0c040"),
    State.IN_BATTLE:        ("[*] Battle in progress",      "#4caf50"),
    State.WAIT_RELOAD:      ("[>] Reloading (F5)...",       "#42a5f5"),
    State.WAIT_PLAY_AGAIN:  ("[+] Waiting to play again",   "#ce93d8"),
    State.AFTER_PLAY_AGAIN: ("[~] OK then transition...",   "#ffb74d"),
}
# ─────────────────────────────────────────────────────────────────────────────


class AutoClicker:
    """Handles screen scanning and mouse clicking in a background thread."""

    REQUIRED = ("no_auto", "auto", "battle", "ok", "play_again")

    def __init__(self, log_queue: queue.Queue, state_queue: queue.Queue):
        self._log     = log_queue
        self._state_q = state_queue
        self._running = False
        self._thread: threading.Thread | None = None
        self.max_ok_streak: int = 2   # set by GUI dropdown

    # ── public API ─────────────────────────────────────────────────────────────

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._put("▶  Auto-clicker started.")

    def stop(self):
        if not self._running:
            return
        self._running = False
        self._put("■  Auto-clicker stopped.")

    @property
    def running(self) -> bool:
        return self._running

    # ── internals ──────────────────────────────────────────────────────────────

    def _put(self, msg: str):
        timestamp = time.strftime("%H:%M:%S")
        self._log.put(f"[{timestamp}]  {msg}")

    def _set_state(self, state: State):
        label, color = STATE_LABELS[state]
        self._put(f"→ {label}")
        self._state_q.put((label, color))

    def _load_templates(self) -> dict[str, np.ndarray]:
        templates = {}
        if not os.path.isdir(UI_FOLDER):
            self._put(f"UI folder not found: {UI_FOLDER}")
            return templates
        for fname in os.listdir(UI_FOLDER):
            if fname.lower().endswith(".png"):
                path = os.path.join(UI_FOLDER, fname)
                img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
                if img is not None:
                    templates[os.path.splitext(fname)[0]] = img
                    self._put(f"Loaded: {fname}")
                else:
                    self._put(f"Could not read: {fname}")
        for name in self.REQUIRED:
            if name not in templates:
                self._put(f"⚠  Missing template: {name}.png")
        return templates

    def _screenshot_as_cv(self) -> tuple[np.ndarray, dict]:
        import mss
        with mss.mss() as sct:
            monitor = sct.monitors[1]
            raw = sct.grab(monitor)
            img = np.array(raw)
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR), monitor

    def _find(
        self,
        screen: np.ndarray,
        template: np.ndarray,
        monitor: dict,
        confidence: float = CONFIDENCE,
    ) -> tuple[int, int] | None:
        """Return logical (cx, cy) of best match, or None."""
        if template.shape[2] == 4:
            tmpl = cv2.cvtColor(template, cv2.COLOR_BGRA2BGR)
        else:
            tmpl = template

        result = cv2.matchTemplate(screen, tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)

        if max_val >= confidence:
            h, w = tmpl.shape[:2]
            # Random offset within the inner 60% of the button area
            jx = random.randint(-w // 3, w // 3)
            jy = random.randint(-h // 3, h // 3)
            px = max_loc[0] + w // 2 + jx
            py = max_loc[1] + h // 2 + jy
            logical_w, logical_h = pyautogui.size()
            scale_x = monitor["width"]  / logical_w
            scale_y = monitor["height"] / logical_h
            cx = int(px / scale_x) + monitor["left"]
            cy = int(py / scale_y) + monitor["top"]
            return cx, cy
        return None

    def _click(self, pos: tuple[int, int], name: str, drift_after: bool = False):
        cx, cy = pos
        self._put(f'Clicking "{name}" at ({cx}, {cy})...')
        pyautogui.moveTo(cx, cy, duration=MOVE_DURATION)
        pyautogui.click()
        time.sleep(CLICK_DELAY)
        if drift_after:
            dx = random.randint(-60, 60)
            dy = random.randint(-60, 60)
            pyautogui.moveTo(cx + dx, cy + dy, duration=MOVE_DURATION)
            self._put(f'Mouse drifted to ({cx + dx}, {cy + dy})')

    def _loop(self):
        templates = self._load_templates()
        if not templates:
            self._running = False
            return

        state = State.WAIT_NO_AUTO
        self._set_state(state)
        self._put(f"Scan interval: {SCAN_INTERVAL}s  |  confidence >= {CONFIDENCE}")
        ok_streak   = 0   # consecutive ok clicks; resets when any other action runs
        wait_streak = 0   # consecutive "nothing found" scans in WAIT_PLAY_AGAIN

        # Position cache: after first detection, reuse saved coords instead of
        # running template matching every tick.
        # Excluded from cache:
        #   ok     - appears in different positions each time
        #   auto   - must be freshly checked; disappears when battle ends
        #   battle - must be freshly checked; disappears when battle ends
        pos_cache: dict[str, tuple[int, int]] = {}
        NO_CACHE = {"ok", "auto", "battle"}

        while self._running:
            try:
                screen, monitor = self._screenshot_as_cv()

                def find(name: str, conf: float = CONFIDENCE) -> tuple[int, int] | None:
                    if name not in NO_CACHE and name in pos_cache:
                        return pos_cache[name]
                    tmpl = templates.get(name)
                    if tmpl is None:
                        return None
                    result = self._find(screen, tmpl, monitor, conf)
                    if result is not None and name not in NO_CACHE:
                        if name not in pos_cache:
                            self._put(f'Cached "{name}" at {result}')
                        pos_cache[name] = result
                    return result

                no_auto    = find("no_auto")
                auto       = find("auto")
                battle     = find("battle")
                ok         = find("ok")
                play_again = find("play_again", conf=0.90)

                # ── Global priority: click ok only during battle ──────────────
                # AFTER_PLAY_AGAIN handles its own ok click.
                # All other states should not click ok freely.
                if ok and ok_streak < self.max_ok_streak and state == State.IN_BATTLE:
                    self._click(ok, "ok")
                    ok_streak += 1
                    self._put(f'OK clicked ({ok_streak}/2 consecutive)')

                # ── State: WAIT_NO_AUTO ───────────────────────────────────────
                elif state == State.WAIT_NO_AUTO:
                    if no_auto:
                        ok_streak = 0
                        self._click(no_auto, "no_auto", drift_after=True)
                        state = State.IN_BATTLE
                        self._set_state(state)
                    else:
                        self._put('Waiting for "no_auto"...')

                # ── State: IN_BATTLE ──────────────────────────────────────────
                elif state == State.IN_BATTLE:
                    if auto and battle:
                        self._put('Auto + Battle visible - waiting...')
                    elif auto and not battle:
                        ok_streak = 0
                        state = State.WAIT_RELOAD
                        self._set_state(state)
                    elif no_auto:
                        ok_streak = 0
                        self._put('Auto is OFF - going to WAIT_NO_AUTO...')
                        state = State.WAIT_NO_AUTO
                        self._set_state(state)
                    else:
                        self._put('Auto not detected - possibly loading, staying in battle...')

                # ── State: WAIT_RELOAD ────────────────────────────────────────
                elif state == State.WAIT_RELOAD:
                    ok_streak = 0
                    self._put('Pressing F5 to refresh...')
                    keyboard.press_and_release('f5')
                    time.sleep(CLICK_DELAY)
                    pos_cache.clear()
                    self._put('Position cache cleared.')
                    # Blind click at fixed transition area to skip loading screen
                    tx = TRANS_CLICK_POS[0] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                    ty = TRANS_CLICK_POS[1] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                    self._put(f'Blind click at transition area ({tx}, {ty})...')
                    pyautogui.moveTo(tx, ty, duration=MOVE_DURATION)
                    pyautogui.click()
                    state = State.WAIT_PLAY_AGAIN
                    self._set_state(state)

                # ── State: WAIT_PLAY_AGAIN ────────────────────────────────────
                # After F5 + blind click, possible outcomes:
                #   A) ok visible      -> reward popups, click up to max streak
                #   B) auto visible    -> blind click worked, battle continuing
                #   C) no_auto visible -> blind click missed, click it manually
                #   D) play_again      -> battle finished, start new one
                elif state == State.WAIT_PLAY_AGAIN:
                    if ok and ok_streak < self.max_ok_streak:
                        wait_streak = 0
                        self._click(ok, "ok")
                        ok_streak += 1
                        self._put(f'OK clicked ({ok_streak}/{self.max_ok_streak} consecutive)')
                    elif auto:
                        ok_streak = 0
                        wait_streak = 0
                        self._put('Blind click succeeded - Auto is ON, battle continuing...')
                        state = State.IN_BATTLE
                        self._set_state(state)
                    elif no_auto:
                        ok_streak = 0
                        wait_streak = 0
                        self._put('Blind click missed - clicking no_auto manually...')
                        self._click(no_auto, "no_auto", drift_after=True)
                        state = State.IN_BATTLE
                        self._set_state(state)
                    elif play_again:
                        ok_streak = 0
                        wait_streak = 0
                        self._click(play_again, "play_again")
                        state = State.AFTER_PLAY_AGAIN
                        self._set_state(state)
                    else:
                        wait_streak += 1
                        self._put(f'Waiting for "ok"/"auto"/"no_auto"/"play_again"... ({wait_streak})')
                        if wait_streak >= 2:
                            wait_streak = 0
                            tx = TRANS_CLICK_POS[0] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                            ty = TRANS_CLICK_POS[1] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                            self._put(f'Stuck - blind click to dismiss popup ({tx}, {ty})...')
                            pyautogui.moveTo(tx, ty, duration=MOVE_DURATION)
                            pyautogui.click()

                # ── State: AFTER_PLAY_AGAIN ───────────────────────────────────
                # Sequence (back-to-back, no scan interval between steps):
                #   1. Wait for ok → click it
                #   2. Immediately blind click transition area
                elif state == State.AFTER_PLAY_AGAIN:
                    if ok:
                        # Step 1: click ok
                        ok_streak = 0
                        self._click(ok, "ok")
                        # Step 2: blind click transition immediately after
                        tx = TRANS_CLICK_POS[0] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                        ty = TRANS_CLICK_POS[1] + random.randint(-TRANS_CLICK_JITTER, TRANS_CLICK_JITTER)
                        self._put(f'Blind click at transition area ({tx}, {ty})...')
                        pyautogui.moveTo(tx, ty, duration=MOVE_DURATION)
                        pyautogui.click()
                        pos_cache.clear()
                        state = State.WAIT_PLAY_AGAIN
                        self._set_state(state)
                    else:
                        self._put('Waiting for ok after play_again...')

            except Exception as exc:
                self._put(f"Error: {exc}")

            # Use fast scan after F5 to catch the brief trans_no_auto button
            interval = FAST_SCAN_INTERVAL if state == State.WAIT_PLAY_AGAIN else SCAN_INTERVAL
            time.sleep(interval)

        self._put("Loop exited.")


class App(tk.Tk):
    """Main GUI: control panel + live log."""

    def __init__(self):
        super().__init__()
        self.title("GBF Auto Clicker")
        self.resizable(False, False)
        self.attributes("-topmost", True)

        self._log_queue: queue.Queue   = queue.Queue()
        self._state_queue: queue.Queue = queue.Queue()
        self._clicker = AutoClicker(self._log_queue, self._state_queue)

        self._build_ui()
        self._register_hotkeys()
        self._poll_log()
        self._poll_state()

    # ── UI construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        DARK_BG   = "#1e1e2e"
        PANEL_BG  = "#2a2a3e"
        BTN_START = "#4caf50"
        BTN_STOP  = "#f44336"
        TEXT_FG   = "#cdd6f4"
        LOG_BG    = "#11111b"
        LOG_FG    = "#a6e3a1"

        self.configure(bg=DARK_BG)

        # title
        tk.Label(
            self,
            text="GBF Auto Clicker",
            bg=DARK_BG, fg=TEXT_FG,
            font=("Segoe UI", 13, "bold"),
            pady=8,
        ).pack(fill="x")

        # button panel
        panel = tk.Frame(self, bg=PANEL_BG, pady=6)
        panel.pack(fill="x", padx=10)

        self._btn_start = tk.Button(
            panel,
            text="▶  Start",
            bg=BTN_START, fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat", padx=14, pady=6,
            activebackground="#388e3c",
            command=self._on_start,
        )
        self._btn_start.pack(side="left", padx=(8, 4), pady=4)

        self._btn_stop = tk.Button(
            panel,
            text="■  Stop  [Esc]",
            bg=BTN_STOP, fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat", padx=14, pady=6,
            activebackground="#c62828",
            state="disabled",
            command=self._on_stop,
        )
        self._btn_stop.pack(side="left", padx=(4, 8), pady=4)

        # OK limit dropdown
        tk.Label(
            panel, text="Max OK:",
            bg=PANEL_BG, fg="#aaa",
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(4, 0))

        self._ok_limit_var = tk.StringVar(value="2")
        ok_menu = tk.OptionMenu(
            panel, self._ok_limit_var, "1", "2",
            command=self._on_ok_limit_changed,
        )
        ok_menu.configure(
            bg="#3a3a5e", fg="white",
            font=("Segoe UI", 9),
            relief="flat", bd=0,
            highlightthickness=0,
            activebackground="#4a4a6e",
            activeforeground="white",
        )
        ok_menu["menu"].configure(bg="#3a3a5e", fg="white", font=("Segoe UI", 9))
        ok_menu.pack(side="left", padx=(2, 8))

        self._run_label = tk.Label(
            panel,
            text="● Idle",
            bg=PANEL_BG, fg="#888",
            font=("Segoe UI", 9),
        )
        self._run_label.pack(side="right", padx=10)

        # state indicator bar
        state_bar = tk.Frame(self, bg="#161625", pady=4)
        state_bar.pack(fill="x", padx=10)

        tk.Label(state_bar, text="State:", bg="#161625", fg="#555",
                 font=("Segoe UI", 8)).pack(side="left", padx=(6, 4))

        self._state_label = tk.Label(
            state_bar,
            text="—",
            bg="#161625", fg="#555",
            font=("Segoe UI", 9, "bold"),
        )
        self._state_label.pack(side="left")

        # log terminal
        log_frame = tk.Frame(self, bg=DARK_BG)
        log_frame.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        tk.Label(log_frame, text="Log", bg=DARK_BG, fg="#555",
                 font=("Segoe UI", 8)).pack(anchor="w")

        self._log_box = scrolledtext.ScrolledText(
            log_frame,
            width=60, height=16,
            bg=LOG_BG, fg=LOG_FG,
            font=("Consolas", 9),
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self._log_box.pack(fill="both", expand=True)

        self._log("GBF Auto Clicker ready.")
        self._log(f"UI folder: {UI_FOLDER}")

    # ── helpers ───────────────────────────────────────────────────────────────

    def _log(self, msg: str):
        self._log_box.configure(state="normal")
        self._log_box.insert("end", msg + "\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _poll_log(self):
        try:
            while True:
                self._log(self._log_queue.get_nowait())
        except queue.Empty:
            pass
        self.after(200, self._poll_log)

    def _poll_state(self):
        try:
            while True:
                label, color = self._state_queue.get_nowait()
                self._state_label.configure(text=label, fg=color)
        except queue.Empty:
            pass
        self.after(200, self._poll_state)

    def _set_running_state(self, running: bool):
        if running:
            self._btn_start.configure(state="disabled")
            self._btn_stop.configure(state="normal")
            self._run_label.configure(text="● Running", fg="#4caf50")
        else:
            self._btn_start.configure(state="normal")
            self._btn_stop.configure(state="disabled")
            self._run_label.configure(text="● Idle", fg="#888")
            self._state_label.configure(text="—", fg="#555")

    # ── event handlers ────────────────────────────────────────────────────────

    def _on_ok_limit_changed(self, value: str):
        self._clicker.max_ok_streak = int(value)
        self._log(f'Max OK clicks set to {value}')

    def _on_start(self):
        self._set_running_state(True)
        self._clicker.start()

    def _on_stop(self):
        self._clicker.stop()
        self._set_running_state(False)

    def _register_hotkeys(self):
        keyboard.add_hotkey("esc", self._esc_pressed)

    def _esc_pressed(self):
        if self._clicker.running:
            self.after(0, self._on_stop)

    def on_close(self):
        self._clicker.stop()
        keyboard.unhook_all()
        self.destroy()


def main():
    app = App()
    app.protocol("WM_DELETE_WINDOW", app.on_close)
    app.mainloop()


if __name__ == "__main__":
    main()
