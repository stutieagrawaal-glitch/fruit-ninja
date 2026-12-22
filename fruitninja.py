import tkinter as tk
import random
import math
import time
import threading
import queue
from pathlib import Path

try:
    import serial
except ImportError:
    print("Install pyserial: py -m pip install pyserial")
    raise SystemExit

try:
    from PIL import Image, ImageOps, ImageTk
except ImportError:
    Image = None
    print("To use photos: py -m pip install pillow")

PORT = "COM26"       # Change to your ESP32 COM port
BAUD = 115200

WIDTH = 1000
HEIGHT = 650

SWING_THRESHOLD = 150
GYRO_SCALE = 65.5
SLICE_SPEED = 30
SLICE_TIME = 0.25
SLICE_MARGIN = 20
SENSITIVITY = 650

BG = "#101629"
WHITE = "#ffffff"
GREEN = "#39e75f"
RED = "#ff4545"
YELLOW = "#ffe45c"

FRUIT_COLORS = [
    "#ff3030",
    "#ff9900",
    "#ffff30",
    "#39e75f",
    "#ee65bb"
]

root = tk.Tk()
root.title("MOTION FRUIT NINJA")
root.geometry(f"{WIDTH}x{HEIGHT}")
root.resizable(False, False)
root.configure(bg=BG)

canvas = tk.Canvas(
    root,
    width=WIDTH,
    height=HEIGHT,
    bg=BG,
    highlightthickness=0
)

canvas.pack()

IMAGE_FOLDER = Path(__file__).resolve().parent / "images"
BACKGROUND_FOLDER = IMAGE_FOLDER / "backgrounds"
FRUIT_FOLDER = IMAGE_FOLDER / "fruits"
BOMB_FOLDER = IMAGE_FOLDER / "bomb"

for folder in (BACKGROUND_FOLDER, FRUIT_FOLDER, BOMB_FOLDER):
    folder.mkdir(parents=True, exist_ok=True)


def load_images(folder):

    images = []

    if Image is None:
        return images

    for path in sorted(folder.iterdir()):

        if path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue

        try:
            images.append(Image.open(path).convert("RGBA"))
        except OSError as error:
            print("Could not load", path.name, error)

    return images


fruit_images = load_images(FRUIT_FOLDER)
bomb_images = load_images(BOMB_FOLDER)

backgrounds = [
    ImageTk.PhotoImage(ImageOps.fit(image, (WIDTH, HEIGHT)))
    for image in load_images(BACKGROUND_FOLDER)
]

background = random.choice(backgrounds) if backgrounds else None

image_cache = {}


def fruit_photo(image, size):

    key = (id(image), size)

    if key not in image_cache:
        image_cache[key] = ImageTk.PhotoImage(
            ImageOps.contain(image, (size, size))
        )

    return image_cache[key]

esp = None
sensor_queue = queue.Queue()
serial_running = True

def serial_reader():

    global esp

    try:
        esp = serial.Serial(
            PORT,
            BAUD,
            timeout=0.1
        )

        time.sleep(2)
        esp.reset_input_buffer()

        print("ESP32 connected!")

    except Exception as error:

        print("ESP32 connection error:", error)
        esp = None
        return

    while serial_running:

        try:

            line = esp.readline().decode(
                "utf-8",
                errors="ignore"
            ).strip()

            if not line.startswith("D,"):
                continue

            values = line.split(",")

            if len(values) != 8:
                continue

            try:
                ax, ay, az, gx, gy, gz = map(float, values[1:7])
                button = int(values[7])
            except ValueError:
                continue

            sensor_queue.put(
                (ax, ay, az, gx, gy, gz, button)
            )

        except Exception as error:

            print("Serial reading error:", error)
            break

score = 0
lives = 3

running = False
game_over = False

fruits = []
particles = []

blade_x = WIDTH // 2
blade_y = HEIGHT // 2

target_x = blade_x
target_y = blade_y
trail = []

previous_button = 0
zero_pitch = 0
zero_roll = 0
blade_until = 0

spawn_counter = 0

connection_text = "CONNECTING TO ESP32..."

class Fruit:

    def __init__(self):

        self.x = random.randint(100, WIDTH - 100)
        self.y = HEIGHT + 40

        self.radius = random.randint(25, 36)

        self.vx = random.uniform(-3, 3)
        self.vy = random.uniform(-20, -15)

        self.gravity = 0.35

        self.bomb = random.random() < 0.12

        if self.bomb:
            self.color = "#222222"
        else:
            self.color = random.choice(FRUIT_COLORS)

        self.sliced = False
        self.photo = None

        choices = bomb_images if self.bomb else fruit_images

        if choices:
            image = random.choice(choices)
            self.photo = fruit_photo(image, int(self.radius * 2.4))

            if not self.bomb:
                red, green, blue, alpha = image.resize((1, 1)).getpixel((0, 0))
                self.color = f"#{red:02x}{green:02x}{blue:02x}"

    def update(self):

        self.x += self.vx
        self.y += self.vy

        self.vy += self.gravity

    def draw(self):

        if self.sliced:
            return

        x = int(self.x)
        y = int(self.y)

        if self.photo:
            canvas.create_image(x, y, image=self.photo)
            return

        canvas.create_oval(
            x-self.radius,
            y-self.radius,
            x+self.radius,
            y+self.radius,
            fill=self.color,
            outline="white",
            width=2
        )

        if self.bomb:

            canvas.create_text(
                x, y,
                text="!",
                fill="white",
                font=("Arial", 25, "bold")
            )

        else:

            canvas.create_oval(
                x-10, y-12,
                x-2, y-4,
                fill="white",
                outline=""
            )

class Particle:

    def __init__(self, x, y, color):

        self.x = x
        self.y = y

        self.vx = random.uniform(-5, 5)
        self.vy = random.uniform(-6, 3)

        self.life = 20
        self.color = color

    def update(self):

        self.x += self.vx
        self.y += self.vy

        self.vy += 0.3
        self.life -= 1

    def draw(self):

        if self.life <= 0:
            return

        canvas.create_oval(
            self.x-4,
            self.y-4,
            self.x+4,
            self.y+4,
            fill=self.color,
            outline=""
        )

def beep():

    if esp is not None:

        try:
            esp.write(b"BEEP\n")
        except Exception:
            pass

def distance_to_path(px, py, x1, y1, x2, y2):

    dx = x2 - x1
    dy = y2 - y1
    length = dx*dx + dy*dy

    if length == 0:
        return math.hypot(px-x1, py-y1)

    t = max(0, min(1, ((px-x1)*dx + (py-y1)*dy) / length))

    return math.hypot(px - (x1 + t*dx), py - (y1 + t*dy))

def move_blade():

    global blade_x, blade_y, blade_until

    old_x, old_y = blade_x, blade_y

    gap = math.hypot(target_x-blade_x, target_y-blade_y)
    follow = min(0.75, 0.2 + gap/400)

    blade_x += (target_x-blade_x) * follow
    blade_y += (target_y-blade_y) * follow

    if math.hypot(blade_x-old_x, blade_y-old_y) > SLICE_SPEED:
        blade_until = time.time() + SLICE_TIME

    trail.append((blade_x, blade_y))
    del trail[:-8]

    return old_x, old_y

def slice_fruits(old_x, old_y):

    global score, lives

    if time.time() >= blade_until:
        return

    hit_anything = False

    for fruit in fruits:

        if fruit.sliced:
            continue

        distance = distance_to_path(
            fruit.x, fruit.y,
            old_x, old_y,
            blade_x, blade_y
        )

        if distance > fruit.radius + SLICE_MARGIN:
            continue

        fruit.sliced = True
        hit_anything = True

        for i in range(12):
            particles.append(Particle(fruit.x, fruit.y, fruit.color))

        if fruit.bomb:
            lives -= 1
        else:
            score += 10

    if hit_anything:
        beep()

def process_sensors():

    global target_x, target_y
    global background
    global previous_button
    global zero_pitch, zero_roll
    global blade_until
    global running, game_over
    global score, lives, spawn_counter

    while not sensor_queue.empty():

        try:
            ax, ay, az, gx, gy, gz, button = sensor_queue.get_nowait()
        except queue.Empty:
            break

        pitch = math.atan2(ax, math.hypot(ay, az))
        roll = math.atan2(ay, math.hypot(ax, az))

        if button == 1 and previous_button == 0:
            zero_pitch, zero_roll = pitch, roll

        target_x = max(20, min(WIDTH-20, WIDTH/2 + (pitch-zero_pitch)*SENSITIVITY))
        target_y = max(20, min(HEIGHT-20, HEIGHT/2 - (roll-zero_roll)*SENSITIVITY))

        if button == 1 and previous_button == 0 and not running:

            score = 0
            lives = 3
            spawn_counter = 0
            blade_until = 0

            fruits.clear()
            particles.clear()
            trail.clear()

            game_over = False
            running = True

            if backgrounds:
                others = [b for b in backgrounds if b is not background]
                background = random.choice(others or backgrounds)

        previous_button = button

        if math.sqrt(gx*gx + gy*gy + gz*gz) / GYRO_SCALE > SWING_THRESHOLD:
            blade_until = time.time() + SLICE_TIME

def draw_start_screen():

    canvas.create_text(
        WIDTH//2,
        150,
        text="FRUIT NINJA",
        fill=YELLOW,
        font=("Arial", 60, "bold")
    )

    canvas.create_text(
        WIDTH//2,
        280,
        text="MOTION CONTROLLED GAME",
        fill=WHITE,
        font=("Arial", 23, "bold")
    )

    canvas.create_text(
        WIDTH//2,
        380,
        text="PRESS YOUR ESP32 BUTTON TO START",
        fill=GREEN,
        font=("Arial", 22, "bold")
    )

    canvas.create_text(
        WIDTH//2,
        480,
        text=connection_text,
        fill=WHITE,
        font=("Arial", 15)
    )

def draw_game_over():

    canvas.create_text(
        WIDTH//2,
        HEIGHT//2-60,
        text="GAME OVER",
        fill=RED,
        font=("Arial", 60, "bold")
    )

    canvas.create_text(
        WIDTH//2,
        HEIGHT//2+30,
        text=f"FINAL SCORE: {score}",
        fill=WHITE,
        font=("Arial", 30, "bold")
    )

    canvas.create_text(
        WIDTH//2,
        HEIGHT//2+100,
        text="PRESS PHYSICAL BUTTON TO RESTART",
        fill=YELLOW,
        font=("Arial", 18, "bold")
    )

def game_loop():

    global running
    global game_over
    global lives
    global spawn_counter

    canvas.delete("all")

    if background:
        canvas.create_image(0, 0, image=background, anchor="nw")

    process_sensors()

    old_x, old_y = move_blade()

    if not running:

        if game_over:
            draw_game_over()
        else:
            draw_start_screen()

        root.after(16, game_loop)
        return

    canvas.create_text(
        WIDTH//2,
        35,
        text="FRUIT NINJA",
        fill=WHITE,
        font=("Arial", 35, "bold")
    )

    spawn_counter += 1

    if spawn_counter >= 65:

        fruits.append(Fruit())
        spawn_counter = 0

    for fruit in fruits:
        fruit.update()

    slice_fruits(old_x, old_y)

    for fruit in fruits:

        fruit.draw()

        if fruit.y > HEIGHT+80 and not fruit.sliced:

            if not fruit.bomb:
                lives -= 1

            fruit.sliced = True

    fruits[:] = [
        fruit for fruit in fruits
        if not fruit.sliced
    ]

    for particle in particles:

        particle.update()
        particle.draw()

    particles[:] = [
        p for p in particles
        if p.life > 0
    ]

    if time.time() < blade_until:

        for i in range(1, len(trail)):
            canvas.create_line(
                *trail[i-1],
                *trail[i],
                fill=WHITE,
                width=i*2,
                capstyle=tk.ROUND
            )

    canvas.create_oval(
        blade_x-12,
        blade_y-12,
        blade_x+12,
        blade_y+12,
        fill=GREEN,
        outline=WHITE,
        width=2
    )

    canvas.create_text(
        110, 100,
        text=f"SCORE: {score}",
        fill=WHITE,
        font=("Arial", 24, "bold")
    )

    canvas.create_text(
        WIDTH-120, 100,
        text=f"LIVES: {lives}",
        fill=RED,
        font=("Arial", 24, "bold")
    )

    if lives <= 0:

        running = False
        game_over = True

    root.after(16, game_loop)

def close_game():

    global serial_running

    serial_running = False

    if esp is not None:
        try:
            esp.close()
        except Exception:
            pass

    root.destroy()

threading.Thread(
    target=serial_reader,
    daemon=True
).start()

root.protocol("WM_DELETE_WINDOW", close_game)

game_loop()

root.mainloop()