# Tetris for Kodi / CoreELEC

> **💡 Educational Example:** This project serves as a **working example of how to build a graphical application with audio for a Kodi-based board** (like CoreELEC). It demonstrates how to render frames with PIL, stream them to Kodi via FFmpeg, capture SSH inputs, and play generated audio.

A full-screen Tetris game for **Kodi-based systems** (CoreELEC, LibreELEC, OSMC…)
with Python 3.

- 🖥️ **Renders on your TV via HDMI** — Kodi plays it as a live video stream
- ⌨️ **Controlled from SSH** on your PC
- 📦 **No installation required** — just copy one file and run it
- ✅ Tested on **Amlogic S905X3 with CoreELEC**
- 🌍 Should work on **any Kodi build with Python 3, FFmpeg, and aplay**

![CoreELEC Tetris running on TV](screenshot.png)

*Game output appears on the HDMI display; SSH is only used for keyboard input.*

---

## How it works

1. `tetris.py` renders each frame with **PIL** at 1920×1080 / 25 FPS
2. Frames are piped into **FFmpeg**, which writes a NUT stream into a FIFO: `/storage/videos/tetris.nut`
3. `kodi-send` tells Kodi to play that FIFO as a video → visible on HDMI
4. Keypresses from SSH control the game
5. Sound effects are generated as WAV files and played with `aplay`

---

## Requirements

| Component | Notes |
|---|---|
| Kodi with Python 3 | CoreELEC, LibreELEC, OSMC, etc. |
| `ffmpeg` | Bundled with Kodi builds |
| `kodi-send` | Bundled with Kodi |
| `aplay` (ALSA) | Bundled with CoreELEC/LibreELEC |
| **Pillow (`PIL`)** | ⚠️ **Must be present** — not bundled by default |

### Installing Pillow

CoreELEC does **not** ship Pillow. Install it once on the box:

`pip3 install Pillow`

If `pip3` is missing on your build, use Entware:

`opkg install python3-pillow`

*(Commands vary by Kodi build — check your distro's package manager.)*

---

## Installation — no installer needed ✅

There are **two ways** to get the game onto your device. Pick one.

### Option A — Copy from your PC with WinSCP (recommended)

1. Download **`tetris.py`** from this repo (green **Code → Download ZIP**, or click the file and **Download raw file**).
2. Open **WinSCP** and connect to your Kodi box (you can use **SCP** or **SFTP**, both work fine on port 22).
3. Copy `tetris.py` into **`/storage/`**.
4. That's it — no install, no setup script required.

### Option B — Download directly on the box over SSH

`wget -O /storage/tetris.py https://raw.githubusercontent.com/FAVAPAK/coreelec-tetris/main/tetris.py`

---

## Running the game

SSH into your Kodi box and run:

`python3 /storage/tetris.py`

- The game appears on your **TV via HDMI**
- Your **SSH terminal** shows status messages and receives keypresses
- Use the controls below

### Controls

| Key | Action |
|---|---|
| A / D | Move left / right |
| S | Soft drop |
| W | Rotate |
| Space | Hard drop |
| + / - | Volume up / down |
| R | Restart |
| Q | Quit |

---

## Configuration

The defaults work on most setups. To customize, edit the top of `tetris.py`:

| Constant | Default | Meaning |
|---|---|---|
| `FIFO` | `/storage/videos/tetris.nut` | Video stream location |
| `AUDIO_DEVICE` | `plughw:0,0` | ALSA device used by `aplay` |
| `WIDTH` / `HEIGHT` | 1920 / 1080 | Frame resolution |
| `FPS` | 25 | Frame rate |
| `VOLUME` | 60 | Starting volume (0–100) |

To list audio devices on your box, run: `aplay -L`

---

## Stopping safely

Press **`Q`** in SSH, or **`Ctrl+C`** at any time.

The script automatically:
- Restores the SSH terminal mode
- Stops FFmpeg
- Removes the FIFO
- Deletes temporary WAV files

No leftover processes or files.

---

## Compatibility

- ✅ **CoreELEC on Amlogic S905X3** — tested
- ✅ Should work on any **Kodi build with Python 3 + FFmpeg + aplay**
- ⚠️ Requires **Pillow** — see above
- ⚠️ `AUDIO_DEVICE = "plughw:0,0"` is a common default but may differ per board

---

## License

MIT