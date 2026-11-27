#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import time
import math
import random
import select
import tty
import termios
import subprocess
import threading
import queue
import wave
import tempfile
import shutil
import struct

from PIL import Image, ImageDraw, ImageFont

# --------------------------------
# Configuration
# --------------------------------

WIDTH = 1920
HEIGHT = 1080
FPS = 25

FIFO = "/storage/videos/tetris.nut"
AUDIO_DEVICE = "plughw:0,0"

COLS = 10
ROWS = 20
CELL = 38

BOARD_X = 600
BOARD_Y = 100

SAMPLE_RATE = 48000

VOLUME = 60          # 0..100, starting volume
VOLUME_STEP = 10     # step per +/- press

# --------------------------------
# Audio generation (with volume)
# --------------------------------

sound_dir = tempfile.mkdtemp(prefix="tetris_")

_sound_cache = {}    # (name, volume) -> path


def make_sound(filename, notes, volume=VOLUME):
    """
    notes: list of (start_frequency, end_frequency, duration)
    volume: 0..100
    """

    samples = []
    amp = 12000 * (volume / 100.0)

    for f1, f2, duration in notes:

        count = int(SAMPLE_RATE * duration)

        for i in range(count):

            t = i / SAMPLE_RATE
            progress = i / max(1, count - 1)

            freq = f1 + (f2 - f1) * progress

            envelope = min(1.0, i / 150, (count - i) / 300)
            envelope = max(0.0, envelope)

            value = int(
                amp * envelope *
                math.sin(2 * math.pi * freq * t)
            )

            samples.append(struct.pack("<hh", value, value))

    path = os.path.join(sound_dir, filename)

    with wave.open(path, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(b"".join(samples))

    return path


# Sound recipes: frequencies and durations only.
# Amplitude is applied at build time based on the current volume.
SOUND_RECIPES = {
    "move":     [(650, 650, 0.045)],
    "rotate":   [(800, 1200, 0.10)],
    "drop":     [(220, 65, 0.20)],
    "lock":     [(300, 180, 0.07)],
    "line":     [(660, 660, 0.10), (880, 880, 0.10), (1100, 1100, 0.18)],
    "gameover": [(700, 600, 0.18), (550, 400, 0.18), (350, 180, 0.40)],
}


def sound_path(name, volume):
    """Return the path for a sound at the given volume, building it on demand."""

    key = (name, volume)
    if key in _sound_cache:
        return _sound_cache[key]

    fname = name + "_" + str(volume) + ".wav"
    path = make_sound(fname, SOUND_RECIPES[name], volume)
    _sound_cache[key] = path
    return path


# Pre-build at default volume so first sound plays instantly
for _name in SOUND_RECIPES:
    sound_path(_name, VOLUME)


audio_queue = queue.Queue(maxsize=8)


def audio_worker():

    while True:

        item = audio_queue.get()

        try:

            if item is None:
                return

            name = item

            subprocess.run(
                [
                    "aplay",
                    "-q",
                    "-D", AUDIO_DEVICE,
                    sound_path(name, VOLUME)
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3
            )

        except Exception:
            pass

        finally:
            audio_queue.task_done()


audio_thread = threading.Thread(
    target=audio_worker,
    daemon=True
)

audio_thread.start()


def play_sound(name):

    try:
        audio_queue.put_nowait(name)
    except queue.Full:
        pass


# --------------------------------
# Colors and shapes
# --------------------------------

BG = (10, 15, 30)
WHITE = (245, 245, 245)
GRID = (55, 65, 85)

COLORS = [
    (0, 220, 255),
    (40, 100, 255),
    (255, 150, 20),
    (255, 220, 0),
    (50, 220, 100),
    (180, 60, 255),
    (255, 60, 80)
]

SHAPES = [
    [[1, 1, 1, 1]],

    [[1, 0, 0],
     [1, 1, 1]],

    [[0, 0, 1],
     [1, 1, 1]],

    [[1, 1],
     [1, 1]],

    [[0, 1, 1],
     [1, 1, 0]],

    [[0, 1, 0],
     [1, 1, 1]],

    [[1, 1, 0],
     [0, 1, 1]]
]

# --------------------------------
# Graphics
# --------------------------------

img = Image.new("RGB", (WIDTH, HEIGHT))
draw = ImageDraw.Draw(img)

try:
    font_big = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 55
    )
    font_medium = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34
    )
    font_small = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 27
    )
except:
    font_big = font_medium = font_small = ImageFont.load_default()


# --------------------------------
# Game state
# --------------------------------

board = [[None for _ in range(COLS)] for _ in range(ROWS)]

score = 0
lines = 0
level = 1
game_over = False


def new_piece():

    index = random.randrange(len(SHAPES))

    return {
        "shape": [row[:] for row in SHAPES[index]],
        "color": COLORS[index],
        "x": COLS // 2 - len(SHAPES[index][0]) // 2,
        "y": 0
    }


piece = new_piece()
next_piece = new_piece()


# --------------------------------
# Collision detection
# --------------------------------

def collision(p, dx=0, dy=0, shape=None):

    s = shape if shape is not None else p["shape"]

    for y, row in enumerate(s):

        for x, value in enumerate(row):

            if not value:
                continue

            nx = p["x"] + x + dx
            ny = p["y"] + y + dy

            if nx < 0 or nx >= COLS:
                return True

            if ny >= ROWS:
                return True

            if ny >= 0 and board[ny][nx] is not None:
                return True

    return False


# --------------------------------
# Rotate
# --------------------------------

def rotate():

    rotated = [
        list(row)
        for row in zip(*piece["shape"][::-1])
    ]

    if not collision(piece, shape=rotated):

        piece["shape"] = rotated
        play_sound("rotate")


# --------------------------------
# Lock piece
# --------------------------------

def lock_piece():

    global piece, next_piece
    global score, lines, level, game_over

    for y, row in enumerate(piece["shape"]):

        for x, value in enumerate(row):

            if value:

                by = piece["y"] + y
                bx = piece["x"] + x

                if by < 0:

                    game_over = True
                    play_sound("gameover")
                    return

                board[by][bx] = piece["color"]

    new_board = [
        row for row in board if any(v is None for v in row)
    ]

    cleared = ROWS - len(new_board)

    for _ in range(cleared):
        new_board.insert(0, [None] * COLS)

    board[:] = new_board

    if cleared:

        lines += cleared
        score += [0, 100, 300, 500, 800][cleared] * level
        level = lines // 10 + 1

        play_sound("line")

    else:
        play_sound("lock")

    piece = next_piece
    next_piece = new_piece()

    if collision(piece):

        game_over = True
        play_sound("gameover")


# --------------------------------
# Movement
# --------------------------------

def move(dx, dy):

    if not collision(piece, dx, dy):

        piece["x"] += dx
        piece["y"] += dy

    elif dy:

        lock_piece()


def hard_drop():

    while not collision(piece, dy=1):
        piece["y"] += 1

    play_sound("drop")
    lock_piece()


# --------------------------------
# Restart
# --------------------------------

def restart():

    global board, piece, next_piece
    global score, lines, level, game_over

    board = [[None for _ in range(COLS)] for _ in range(ROWS)]

    score = 0
    lines = 0
    level = 1
    game_over = False

    piece = new_piece()
    next_piece = new_piece()

    play_sound("rotate")


# --------------------------------
# Volume control
# --------------------------------

def change_volume(delta):

    global VOLUME

    new_volume = max(0, min(100, VOLUME + delta))

    if new_volume == VOLUME:
        return

    VOLUME = new_volume

    # Pre-build sounds for this volume so playback is instant
    for name in SOUND_RECIPES:
        sound_path(name, VOLUME)

    print("Volume: " + str(VOLUME) + "%")

    # Confirmation blip at the new volume
    play_sound("move")


# --------------------------------
# SSH keyboard
# --------------------------------

def keyboard():

    if not select.select([sys.stdin], [], [], 0)[0]:
        return None

    key = sys.stdin.read(1).lower()

    if key == "q":
        return "quit"

    # Volume control works even when game is over
    if key == "+" or key == "=":
        change_volume(+VOLUME_STEP)
        return None

    if key == "-" or key == "_":
        change_volume(-VOLUME_STEP)
        return None

    if game_over:

        if key == "r":
            restart()

        return None

    if key == "a":

        if not collision(piece, dx=-1):
            move(-1, 0)
            play_sound("move")

    elif key == "d":

        if not collision(piece, dx=1):
            move(1, 0)
            play_sound("move")

    elif key == "s":

        if not collision(piece, dy=1):
            move(0, 1)
            play_sound("move")

    elif key == "w":
        rotate()

    elif key == " ":
        hard_drop()

    elif key == "r":
        restart()

    return None


# --------------------------------
# Drawing
# --------------------------------

def draw_block(x, y, color, size=CELL):

    x1 = BOARD_X + x * size
    y1 = BOARD_Y + y * size

    draw.rectangle(
        (x1 + 1, y1 + 1, x1 + size - 2, y1 + size - 2),
        fill=color,
        outline=WHITE
    )


def render():

    draw.rectangle((0, 0, WIDTH, HEIGHT), fill=BG)

    draw.text(
        (100, 45),
        "PYTHON TETRIS",
        font=font_big,
        fill=(0, 220, 255)
    )

    # Board
    draw.rectangle(
        (
            BOARD_X,
            BOARD_Y,
            BOARD_X + COLS * CELL,
            BOARD_Y + ROWS * CELL
        ),
        fill=(20, 25, 45),
        outline=WHITE,
        width=3
    )

    # Grid
    for x in range(COLS + 1):

        px = BOARD_X + x * CELL

        draw.line(
            (px, BOARD_Y, px, BOARD_Y + ROWS * CELL),
            fill=GRID
        )

    for y in range(ROWS + 1):

        py = BOARD_Y + y * CELL

        draw.line(
            (BOARD_X, py, BOARD_X + COLS * CELL, py),
            fill=GRID
        )

    # Locked blocks
    for y, row in enumerate(board):

        for x, color in enumerate(row):

            if color:
                draw_block(x, y, color)

    # Current piece
    if not game_over:

        for y, row in enumerate(piece["shape"]):

            for x, value in enumerate(row):

                if value:

                    draw_block(
                        piece["x"] + x,
                        piece["y"] + y,
                        piece["color"]
                    )

    # Information
    px = 1100

    draw.text((px, 150), "SCORE", font=font_medium, fill=WHITE)
    draw.text((px, 205), str(score), font=font_big, fill=(255, 220, 0))

    draw.text((px, 320), "LEVEL", font=font_medium, fill=WHITE)
    draw.text((px, 370), str(level), font=font_big, fill=(0, 220, 255))

    draw.text((px, 480), "LINES", font=font_medium, fill=WHITE)
    draw.text((px, 530), str(lines), font=font_big, fill=(50, 220, 100))

    # Next piece
    draw.text((px, 650), "NEXT", font=font_medium, fill=WHITE)

    for y, row in enumerate(next_piece["shape"]):

        for x, value in enumerate(row):

            if value:

                sx = px + 80 + x * 35
                sy = 720 + y * 35

                draw.rectangle(
                    (sx, sy, sx + 32, sy + 32),
                    fill=next_piece["color"],
                    outline=WHITE
                )

    # Controls
    draw.text((100, 930), "A / D : MOVE", font=font_small, fill=WHITE)
    draw.text((100, 975), "W : ROTATE", font=font_small, fill=WHITE)

    draw.text((650, 930), "S : DOWN", font=font_small, fill=WHITE)
    draw.text((650, 975), "SPACE : DROP", font=font_small, fill=WHITE)

    draw.text((1200, 930), "Q : QUIT", font=font_small, fill=WHITE)
    draw.text((1200, 975), "R : RESTART", font=font_small, fill=WHITE)

    # Volume line
    draw.text(
        (100, 880),
        "+ / - : VOLUME (" + str(VOLUME) + "%)",
        font=font_small,
        fill=(255, 150, 20)
    )

    if game_over:

        draw.rectangle(
            (BOARD_X + 20, 420, BOARD_X + 360, 600),
            fill=(20, 20, 30),
            outline=(255, 50, 50),
            width=4
        )

        draw.text(
            (BOARD_X + 45, 455),
            "GAME OVER",
            font=font_big,
            fill=(255, 50, 50)
        )

        draw.text(
            (BOARD_X + 65, 535),
            "Press R to restart",
            font=font_small,
            fill=WHITE
        )


# --------------------------------
# FFmpeg
# --------------------------------

os.makedirs("/storage/videos", exist_ok=True)

if os.path.exists(FIFO):
    os.remove(FIFO)

os.mkfifo(FIFO)

cmd = [
    "ffmpeg",
    "-hide_banner",
    "-loglevel", "warning",

    "-f", "rawvideo",
    "-pixel_format", "rgb24",
    "-video_size", str(WIDTH) + "x" + str(HEIGHT),
    "-framerate", str(FPS),
    "-i", "pipe:0",

    "-an",
    "-c:v", "rawvideo",
    "-pix_fmt", "yuyv422",
    "-f", "nut",
    "-y", FIFO
]


# --------------------------------
# Main
# --------------------------------

old_terminal = termios.tcgetattr(sys.stdin.fileno())
ffmpeg = None

try:

    tty.setcbreak(sys.stdin.fileno())

    ffmpeg = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE
    )

    time.sleep(0.5)

    subprocess.run([
        "kodi-send",
        '--action=PlayMedia(' + FIFO + ')'
    ])

    print("")
    print("TETRIS STARTED")
    print("A/D: Move | W: Rotate | S: Down")
    print("SPACE: Drop | R: Restart | Q: Quit")
    print("+/-: Volume")
    print("")

    frame_time = 1.0 / FPS
    last_fall = time.monotonic()

    while True:

        start = time.monotonic()

        key = keyboard()

        if key == "quit":
            break

        # Automatic gravity
        if not game_over:

            interval = max(0.10, 0.55 - (level - 1) * 0.045)

            if time.monotonic() - last_fall >= interval:

                move(0, 1)
                last_fall = time.monotonic()

        render()

        ffmpeg.stdin.write(img.tobytes())

        delay = frame_time - (time.monotonic() - start)

        if delay > 0:
            time.sleep(delay)

except (KeyboardInterrupt, BrokenPipeError):
    pass

finally:

    termios.tcsetattr(
        sys.stdin.fileno(),
        termios.TCSADRAIN,
        old_terminal
    )

    if ffmpeg:

        if ffmpeg.stdin and not ffmpeg.stdin.closed:
            ffmpeg.stdin.close()

        ffmpeg.terminate()
        ffmpeg.wait()

    # Finish pending sounds
    audio_queue.put(None)
    audio_thread.join(timeout=2)

    if os.path.exists(FIFO):
        os.remove(FIFO)

    shutil.rmtree(sound_dir, ignore_errors=True)

    print("")
    print("Tetris stopped.")