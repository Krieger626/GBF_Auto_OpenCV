# GBF Auto Clicker

A Windows desktop helper that watches your screen and automates repetitive in-game button clicks using **image template matching**.

Built for browser-based games where you want to automate simple battle loops (enable Auto, wait for battle to finish, reload, collect rewards, play again).

> **Disclaimer:** This project is for educational and personal automation purposes. Automated gameplay may violate a game's terms of service. Use at your own risk. The author is not responsible for any account actions or losses.

---

## Features

- **Windows desktop app** — not a browser extension
- **Image-based detection** — recognizes buttons from PNG templates in the `UI/` folder
- **State machine** — handles battle loop logic automatically
- **Live log panel** — see what the app is doing in real time
- **Start / Stop controls** — press **Esc** to stop at any time
- **Configurable OK limit** — choose 1 or 2 consecutive OK clicks from the UI
- **Human-like clicking** — random click position inside each button area
- **Position cache** — remembers fixed button locations after first detection for faster loops
- **DPI-aware** — works correctly on scaled Windows displays

---

## Requirements

- Windows 10 / 11
- Python 3.10 or newer
- A browser with the game open (100% zoom recommended)

---

## Installation

1. Clone this repository:

```bash
git clone https://github.com/Krieger626/GBF_Auto_OpenCV.git
cd GBF_Auto_OpenCV
```

2. Install dependencies:

```bash
python -m pip install -r requirements.txt
```

3. Add button images to the `UI/` folder (see [Button setup](#button-setup)).

4. Run the app:

```bash
python main.py
```

> If the **Esc** hotkey does not work, try running the terminal as **Administrator** (required by the `keyboard` library on some systems).

---

## Button setup

The app does **not** include game screenshots. You must create your own template images.

1. Open the game in your browser.
2. Take a screenshot of each button (Windows: `Win + Shift + S`).
3. Crop tightly so only the button graphic is visible.
4. Save as `.png` in the `UI/` folder.

| File | When to capture |
|------|-----------------|
| `no_auto.png` | Auto button is OFF |
| `auto.png` | Auto button is ON |
| `battle.png` | Battle button is visible |
| `ok.png` | OK / confirm popup button |
| `play_again.png` | Play again button on the result screen |

See [`UI/README.md`](UI/README.md) for more tips.

---

## Usage

| Action | How |
|--------|-----|
| Start | Click **Start** in the app window |
| Stop | Click **Stop** or press **Esc** |
| Max OK clicks | Use the dropdown next to Stop (1 or 2) |

The app window stays on top so you can monitor it while the game runs in the background.

---

## How it works

The app runs a state machine that loops through these phases:

```
WAIT_NO_AUTO
  └─ no_auto found → click → IN_BATTLE

IN_BATTLE
  └─ auto + battle visible → wait
  └─ battle disappears → WAIT_RELOAD

WAIT_RELOAD
  └─ press F5 → blind click transition area → WAIT_PLAY_AGAIN

WAIT_PLAY_AGAIN
  └─ ok popups (up to Max OK limit)
  └─ auto visible → IN_BATTLE (battle still running)
  └─ no_auto visible → click → IN_BATTLE
  └─ play_again visible → click → AFTER_PLAY_AGAIN

AFTER_PLAY_AGAIN
  └─ ok found → click → blind click transition → WAIT_PLAY_AGAIN
```

If the app gets stuck (e.g. a level-up screen covers the UI), it performs a blind click after 2 consecutive failed scans to dismiss popups.

---

## Configuration

Edit the values at the top of `main.py`:

| Variable | Default | Description |
|----------|---------|-------------|
| `SCAN_INTERVAL` | `1.0` | Seconds between screen scans (normal) |
| `FAST_SCAN_INTERVAL` | `0.2` | Faster scan after reload / play again |
| `CONFIDENCE` | `0.75` | Template match threshold (0–1). Lower = more lenient |
| `CLICK_DELAY` | `0.5` | Pause after each click |
| `MOVE_DURATION` | `0.3` | Mouse movement speed (seconds) |
| `TRANS_CLICK_POS` | `(471, 787)` | Blind click position after reload |
| `TRANS_CLICK_JITTER` | `60` | Random offset around blind click |

`play_again` uses a stricter confidence of **0.90** to reduce false matches.

Adjust `TRANS_CLICK_POS` to match your screen layout if blind clicks miss the transition area.

---

## Troubleshooting

| Problem | Try this |
|---------|----------|
| Button not detected | Re-capture the PNG at 100% zoom; lower `CONFIDENCE` slightly |
| Clicks wrong location | Check Windows display scale; keep browser at 100% zoom |
| Esc hotkey not working | Run terminal as Administrator |
| `pip` not found | Use `python -m pip install -r requirements.txt` |
| False play_again clicks | Re-capture `play_again.png` more tightly |

---

## Project structure

```
GBF_auto/
├── main.py           # Main application
├── requirements.txt  # Python dependencies
├── UI/               # Your button template images (not included in repo)
│   └── README.md
├── LICENSE
└── README.md
```

---

## Dependencies

- [opencv-python](https://pypi.org/project/opencv-python/) — template matching
- [pyautogui](https://pypi.org/project/PyAutoGUI/) — mouse control
- [keyboard](https://pypi.org/project/keyboard/) — global hotkeys
- [mss](https://pypi.org/project/mss/) — fast screen capture
- [numpy](https://pypi.org/project/numpy/) — image arrays

---

## License

MIT — see [LICENSE](LICENSE).

---

## Contributing

Issues and pull requests are welcome. Please do not commit copyrighted game screenshots to the repository.
