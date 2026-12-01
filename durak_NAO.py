# -*- coding: utf-8 -*-
# NAO plays durak (only this, nothing else).
# Start:  py -V:2.7 durak_NAO.py        (Python 2.7)
# Needs in the same folder: camera.py (runs on Python 3) and playing-cards.pt
#
# On start a window opens: enter the robot IP and port, then you see the robot camera
# and a short help on how to control the robot.
#
# Touch controls:  head        = look   - see my cards and remember them
#                  right foot  = trump  - show ONE card, it gives the trump suit
#                  right hand  = attack - choose a card to attack, point at it
#                  left hand   = defend - put the card to beat on the table, NAO points at the answer
#                  left foot   = round  - clear the table, new round; NAO looks at its cards
#                                         and if it has none left, it wins and the game ends
#                  chest button = stop  - quit (works at any moment, even during an action)
#                  "Выключить" button in the window = the same as the chest button
#
# The same five commands (look, trump, attack, defend, round) can also be given with the
# buttons in the window ("Control from the computer"). Touch and buttons work together.
# The deck (36 or 52 cards) is chosen in the start window. The robot counts the cards
# (his hand, the table, the discard, cards that were never seen) and shows it in the window.
import json
import os
import Queue
import struct
import subprocess
import threading
import time
import zlib
import Tkinter as tk
from naoqi import ALProxy
import math
import sys

# default values shown in the start window (the user can change them there)
IP = "192.168.253.19"       # check the current robot IP (press the chest button)
PORT = 9561
SPEED = 0.5

THROW_IN_TRUMPS = False   
# photos
PHOTO_DIR = os.path.join(os.environ.get("APPDATA", "."), "DurakNAO", "photos")
PHOTO_RES = 3               # 3 = 1280x960
PHOTO_CAMERA = 0            # 0 = top camera
CAMERA_BRIGHTNESS = 35      # darker image against glare (default is 55; None = do not change)

# live view in the window: camera frame is 320x240, shown at zoom/sub = 1.5x -> 480x360
VIEW_ZOOM = 3
VIEW_SUB = 2

# card recognition: camera.py runs on Python 3
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    SCRIPT_DIR = os.path.dirname(sys.executable)
    CARD_CMD = [os.path.join(SCRIPT_DIR, "camera", "camera.exe")]
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    CARD_CMD = ["py", "-3", os.path.join(SCRIPT_DIR, "camera.py")]

CARD_TIMEOUT = 60
CARD_SCRIPT = os.path.join(SCRIPT_DIR, "camera.py")
CARD_PYTHON = ["py", "-3"]
CARD_TIMEOUT = 60

# looking and pointing (tune these on the real robot!)
HEAD_PITCH = 0.45           # head tilt down when looking at the cards (rad, max ~0.51)
TABLE_HEAD_PITCH = HEAD_PITCH   # head tilt when looking at the table (defend / throw in); 0.0 = straight
POINT_X = 0.20              # pointing target, metres forward from the torso
POINT_Z = -0.05             # metres up (+) / down (-) from the torso centre, ~ table height
SPAN_Y = 0.30               # metres: width of the row of cards within the robot's reach
POINT_HOLD = 3              # seconds to keep the arm pointing

# touch sensors -> command (ALMemory keys; touching any key of the list triggers it)
# the chest button (stop) is watched by a separate thread, see watch_stop()
TOUCH = [
    ("look",   ["FrontTactilTouched", "MiddleTactilTouched", "RearTactilTouched"]),      # head
    ("trump",  ["RightBumperPressed"]),                                                  # right foot
    ("attack", ["HandRightBackTouched", "HandRightLeftTouched", "HandRightRightTouched"]),  # right hand
    ("defend", ["HandLeftBackTouched", "HandLeftLeftTouched", "HandLeftRightTouched"]),     # left hand
    ("round",  ["LeftBumperPressed"]),                                                   # left foot
]

# ---------------------------------------------------------- interface texts ----
# Every text of the window is here, in two languages. LANG is switched by the RU/EN buttons.
# (The robot itself always speaks English.)
LANG = "ru"

STR = {
    "title": {"ru": u"NAO plays Durak", "en": u"NAO plays Durak"},
    "lang_label": {"ru": u"Язык:", "en": u"Language:"},
    "conn_title": {"ru": u"Подключение к роботу NAO", "en": u"Connect to the NAO robot"},
    "conn_hint": {"ru": u"Нажмите кнопку на груди робота — он назовёт свой IP-адрес.",
                  "en": u"Press the button on the robot's chest - it will say its IP address."},
    "ip_label": {"ru": u"IP-адрес робота:", "en": u"Robot IP address:"},
    "ip_example": {"ru": u"Пример: 192.168.1.25", "en": u"Example: 192.168.1.25"},
    "port_label": {"ru": u"Порт:", "en": u"Port:"},
    "port_example": {"ru": u"Пример: 9559", "en": u"Example: 9559"},
    "connect_btn": {"ru": u"Подключиться", "en": u"Connect"},
    "connecting": {"ru": u"Подключаюсь к роботу...", "en": u"Connecting to the robot..."},
    "err_ip": {"ru": u"IP-адрес записан неверно.\nНужно 4 числа от 0 до 255, разделённых точками, например 192.168.1.25",
               "en": u"The IP address is not valid.\nUse 4 numbers from 0 to 255 separated by dots, for example 192.168.1.25"},
    "err_port": {"ru": u"Порт записан неверно.\nНужно целое число от 1 до 65535, обычно 9559",
                 "en": u"The port is not valid.\nUse a whole number from 1 to 65535, usually 9559"},
    "conn_fail": {"ru": u"Не удалось подключиться к роботу.\nПроверьте IP-адрес и порт, что робот включён и в той же сети, что и компьютер.",
                  "en": u"Could not connect to the robot.\nCheck the IP address and port, that the robot is on and in the same network as the computer."},
    "video_wait": {"ru": u"Жду картинку с камеры робота...", "en": u"Waiting for the robot camera image..."},
    "help_title": {"ru": u" Как управлять роботом (касайтесь его) ", "en": u" How to control the robot (touch it) "},
    "pc_title": {"ru": u" Управление с компьютера ", "en": u" Control from the computer "},
    "pc_pressed": {"ru": u"Команда с компьютера: %s", "en": u"Command from the computer: %s"},
    "n_taken": {"ru": u"Соперник взял", "en": u"Opponent took"},
    "n_reset": {"ru": u"Сбросить счёт", "en": u"Reset counter"},
    "deck_label": {"ru": u"Колода:", "en": u"Deck:"},
    "deck_36": {"ru": u"36 карт", "en": u"36 cards"},
    "deck_52": {"ru": u"52 карты", "en": u"52 cards"},
    "count_title": {"ru": u" Счёт карт ", "en": u" Card counter "},
    "count_deck": {"ru": u"Колода: %d карт", "en": u"Deck: %d cards"},
    "count_hand": {"ru": u"У робота: %d", "en": u"Robot's hand: %d"},
    "count_hand_cards": {"ru": u"Карты робота: %s", "en": u"Robot's cards: %s"},
    "count_table": {"ru": u"На столе: %d", "en": u"On the table: %d"},
    "count_discard": {"ru": u"Бито: %d", "en": u"Discarded: %d"},
    "count_trump": {"ru": u"Козырь (внизу колоды): %s", "en": u"Trump card (deck bottom): %s"},
    "count_opp": {"ru": u"Точно у соперника: %s", "en": u"Known in opponent's hand: %s"},
    "count_unseen": {"ru": u"Не выходили (колода + рука соперника): %d",
                     "en": u"Never seen (deck + opponent's hand): %d"},
    "help_intro": {"ru": u"Команды можно давать касанием робота (таблица ниже) или кнопками выше. Сначала «Посмотреть» (робот увидит свои карты), потом «Козырь». Дальше — атака или защита. «Соперник взял» — если соперник не отбился и забрал карты (только кнопка в окне); нажимайте её вместо «Новый раунд».",
                   "en": u"Give commands by touching the robot (table below) or with the buttons above. First \"Look\" (the robot sees its cards), then \"Trump\". After that - attack or defend. \"Opponent took\" - if the opponent could not beat and took the cards (window button only); press it instead of \"New round\"."},
    "w_head": {"ru": u"Голова", "en": u"Head"},
    "w_rfoot": {"ru": u"Правая стопа", "en": u"Right foot"},
    "w_rhand": {"ru": u"Правая рука", "en": u"Right hand"},
    "w_lhand": {"ru": u"Левая рука", "en": u"Left hand"},
    "w_lfoot": {"ru": u"Левая стопа", "en": u"Left foot"},
    "w_chest": {"ru": u"Кнопка на груди", "en": u"Chest button"},
    "n_look": {"ru": u"Посмотреть", "en": u"Look"},
    "n_trump": {"ru": u"Козырь", "en": u"Trump"},
    "n_attack": {"ru": u"Атака", "en": u"Attack"},
    "n_defend": {"ru": u"Защита", "en": u"Defend"},
    "n_round": {"ru": u"Новый раунд", "en": u"New round"},
    "n_stop": {"ru": u"Стоп", "en": u"Stop"},
    "t_look": {"ru": u"Робот смотрит на свои карты, запоминает и называет их.",
               "en": u"The robot looks at its cards, remembers them and names them."},
    "t_trump": {"ru": u"Покажите роботу ОДНУ карту — он запомнит козырную масть.",
                "en": u"Show the robot ONE card - it remembers the trump suit."},
    "t_attack": {"ru": u"Робот выбирает карту для хода и показывает на неё рукой.",
                 "en": u"The robot chooses a card to play and points at it."},
    "t_defend": {"ru": u"Положите на стол карту, которую надо побить, — робот покажет карту для ответа.",
                 "en": u"Put the card to beat on the table - the robot points at its answer."},
    "t_round": {"ru": u"Уберите карты со стола. Робот пересчитает свои карты; если их нет — он выиграл.",
                "en": u"Clear the table. The robot checks its cards; if it has none, it wins."},
    "t_stop": {"ru": u"Остановить игру и выйти (работает в любой момент).",
               "en": u"Stop the game and quit (works at any moment)."},
    "status_init": {"ru": u"Подключено. Робот готовится...", "en": u"Connected. The robot is getting ready..."},
    "stop_btn": {"ru": u"Выключить", "en": u"Turn off"},
    "stopping_btn": {"ru": u"Выключаюсь...", "en": u"Shutting down..."},
    "stopping_status": {"ru": u"Выключаюсь: робот садится и отдыхает. Подождите несколько секунд...",
                        "en": u"Shutting down: the robot sits down and rests. Please wait a few seconds..."},
    # messages from the game thread
    "robot_says": {"ru": u"Робот говорит: %s", "en": u"Robot says: %s"},
    "scanning": {"ru": u"Смотрю на карты и распознаю их...", "en": u"Looking at the cards and recognizing them..."},
    "preparing": {"ru": u"Готовлю робота (встаю)...", "en": u"Preparing the robot (standing up)..."},
    "ready": {"ru": u"Готов к игре. Касайтесь датчиков робота.", "en": u"Ready to play. Touch the robot's sensors."},
    "pressed_look": {"ru": u"Нажато: Посмотреть (голова)", "en": u"Touched: Look (head)"},
    "pressed_trump": {"ru": u"Нажато: Козырь (правая стопа)", "en": u"Touched: Trump (right foot)"},
    "pressed_attack": {"ru": u"Нажато: Атака (правая рука)", "en": u"Touched: Attack (right hand)"},
    "pressed_defend": {"ru": u"Нажато: Защита (левая рука)", "en": u"Touched: Defend (left hand)"},
    "pressed_round": {"ru": u"Нажато: Новый раунд (левая стопа)", "en": u"Touched: New round (left foot)"},
    "action_failed": {"ru": u"Действие не удалось: %s", "en": u"The action failed: %s"},
    "error": {"ru": u"Ошибка: %s", "en": u"Error: %s"},
    "game_over": {"ru": u"Игра окончена. Робот садится и отдыхает...", "en": u"Game over. The robot sits down and rests..."},
}

# help table: (where to touch, command name, explanation) - keys of STR
HELP_ROWS = [("w_head", "n_look", "t_look"), ("w_rfoot", "n_trump", "t_trump"),
             ("w_rhand", "n_attack", "t_attack"), ("w_lhand", "n_defend", "t_defend"),
             ("w_lfoot", "n_round", "t_round"), ("w_chest", "n_stop", "t_stop")]


def tr(key):
    return STR[key][LANG]

# ------------------------------------------------------------ durak rules ----
# A card is a code like "10H", "KS", "AC". RANKS is the full 52-card order.
# The deck (36: 6..A or 52: 2..A) is chosen in the start window, see set_deck().
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A"]
SUITS = {"C": "clubs", "D": "diamonds", "H": "hearts", "S": "spades"}
SUIT_SYMBOLS = {"S": u"♠", "H": u"♥", "D": u"♦", "C": u"♣"}
RANK_NAMES = {"J": "jack", "Q": "queen", "K": "king", "A": "ace"}
CFG = [["MaxStepFrequency", SPEED]]

DECK_SIZE = 36              # 36 or 52 (set in the start window)
VALID_RANKS = RANKS[4:]     # ranks that exist in the chosen deck
MAX_TABLE = 12              # at most 6 attacking + 6 defending cards on the table


def set_deck(size):
    """Choose the deck: 36 cards (6..A) or 52 cards (2..A)."""
    global DECK_SIZE, VALID_RANKS
    DECK_SIZE = size
    VALID_RANKS = RANKS if size == 52 else RANKS[4:]


def all_cards():
    """Codes of all cards of the chosen deck."""
    return [r + s for r in VALID_RANKS for s in ("S", "H", "D", "C")]


def card_short(code):
    """'10H' -> u'10♥'"""
    rank, suit = parse(code)
    return rank + SUIT_SYMBOLS[suit]


def parse(code):
    """'10h' -> ('10', 'H'); None if it is not a card of the chosen deck."""
    code = code.strip().upper()
    if len(code) < 2 or code[-1] not in SUITS:
        return None
    rank = code[:-1]
    if rank not in VALID_RANKS:
        return None
    return rank, code[-1]


def card_name(code):
    rank, suit = parse(code)
    return str("%s of %s" % (RANK_NAMES.get(rank, rank), SUITS[suit]))


def strength(code):
    rank, suit = parse(code)
    return (1 if suit == trump else 0, RANKS.index(rank))   # trump beats everything


def beats(defender, attacker):
    d_rank, d_suit = parse(defender)
    a_rank, a_suit = parse(attacker)
    if d_suit == a_suit:
        return RANKS.index(d_rank) > RANKS.index(a_rank)
    return d_suit == trump

def choose_attack():
    THROW_IN_TRUMPS = False
    if len(unseen_cards())<=12:
        THROW_IN_TRUMPS = True
    cards = list(hand)
    if table_ranks:                                     # подкидываем
        cards = [c for c in cards if parse(c)[0] in table_ranks]
        if not THROW_IN_TRUMPS:
            cards = [c for c in cards if parse(c)[1] != trump]
    if not cards:
        return None
    return sorted(cards, key=strength)[0]


def choose_defense(attacker):
    """Weakest card that beats the attacker, or None (robot takes the cards)."""
    cards = [c for c in hand if beats(c, attacker)]
    if not cards:
        return None
    return sorted(cards, key=strength)[0]


# ------------------------------------------------------------------ robot ----
# The proxies are created in connect() after the user has entered IP and port.
life = None
tts = None
audio = None
memory = None
motion = None
posture = None
tracker = None
video = None
leds = None

hand = {}               # card code -> (x, y) position on the last photo
trump = None            # trump suit letter: C D H S
table_ranks = []        # ranks of the cards on the table in this round

# ---- card counting ----
table_cards = set()     # cards seen on the table in this round (also the ones I played)
discard = set()         # cards that left the game (beaten, "бито")
opp_known = set()       # cards the opponent took from the table (he still holds them)
trump_card = None       # the card under the deck (shown at the start), or None
robot_took = False      # the robot could not beat and took the table in this round
robot_defended = False  # the robot beat a card in this round (so the round ends in "бито")
last_table = set()      # cards of the round that was closed automatically (to fix it if the opponent took them)
trusted_table = set() 

def end_round_table():
    """The attack is over (nothing to add / table full): the table goes to the discard
    and the round state is cleared. If it turns out that the opponent took the cards,
    the button "Opponent took" moves them back (see round_command)."""
    global last_table
    last_table = set(table_cards)
    discard.update(table_cards)
    table_cards.clear()
    del table_ranks[:]


def sync_table_ranks():
    table_ranks[:] = [parse(c)[0] for c in table_cards]


def update_table(found):
    """Photo taken: my cards keep their new positions. The table = cards the robot knows
    for sure (trusted_table, they may be covered by other cards) + what the photo shows."""
    for code in found:
        if code in hand:
            hand[code] = found[code]
    seen = [c for c in found if c not in hand]
    table_cards.clear()                     # ghosts from earlier photos disappear
    table_cards.update(trusted_table)
    table_cards.update(seen)
    discard.difference_update(table_cards)
    opp_known.difference_update(table_cards)
    sync_table_ranks()
    return seen


def unseen_cards():
    """Cards that were never seen: they are in the deck or in the opponent's hand."""
    known = set(hand) | table_cards | discard | opp_known
    if trump_card:
        known.add(trump_card)
    return [c for c in all_cards() if c not in known]


def counting_info():
    """Numbers for the window."""
    order = lambda c: (parse(c)[1], RANKS.index(parse(c)[0]))
    return {"deck": DECK_SIZE, "hand": len(hand), "table": len(table_cards),
            "discard": len(discard), "trump_card": trump_card,
            "hand_cards": sorted(hand, key=order),
            "opp": sorted(opp_known, key=order),
            "unseen": unseen_cards()}
stop_flag = threading.Event()   # set = the game is over (chest button, window button or robot won)
game_done = threading.Event()   # set = the game thread has finished and the robot is at rest
ready = threading.Event()       # set = the robot is standing and waits for commands
busy = threading.Event()        # set = a command is being carried out right now
command_queue = Queue.Queue()   # commands from the window buttons (names as in COMMANDS)

status_queue = Queue.Queue()    # messages for the window (only the window thread touches widgets)
latest_frame = [None]           # (width, height, raw RGB bytes) of the live view
photo_request = threading.Event()   # set while take_photo() needs the camera
stream_idle = threading.Event()     # set by the live view when it has released the camera


def log(key, *args):
    """Status message for the window: a key of STR (+ values for %s). Translated by the window."""
    status_queue.put((key, args))


def err_text(e):
    try:
        return unicode(str(e), "utf-8", "replace")
    except Exception:
        return u"?"


def connect(ip, port):
    """Create all proxies. Raises an exception if the robot is not reachable."""
    global IP, PORT, life, tts, audio, memory, motion, posture, tracker, video, leds
    IP = ip
    PORT = port
    tts = ALProxy("ALTextToSpeech", ip, port)           # first: fails fast on a wrong address
    life = ALProxy("ALAutonomousLife", ip, port)
    audio = ALProxy("ALAudioDevice", ip, port)
    memory = ALProxy("ALMemory", ip, port)
    motion = ALProxy("ALMotion", ip, port)
    posture = ALProxy("ALRobotPosture", ip, port)
    tracker = ALProxy("ALTracker", ip, port)
    video = ALProxy("ALVideoDevice", ip, port)
    leds = ALProxy("ALLeds", ip, port)


def watch_stop():
    """Background thread: the chest button works even during a long action."""
    mem = ALProxy("ALMemory", IP, PORT)
    speech = ALProxy("ALTextToSpeech", IP, PORT)
    while not stop_flag.is_set():
        try:
            if mem.getData("ChestButtonPressed") == 1.0:
                stop_flag.set()
                try:
                    speech.stopAll()            # interrupt the current phrase
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(0.05)


def say(text):
    """Speak, unless the game is already over."""
    if not stop_flag.is_set():
        log("robot_says", unicode(text))
        tts.say(text)


def is_touched(keys):
    for key in keys:
        if memory.getData(key) == 1.0:
            return True
    return False


def touched_command():
    """Name of the command whose sensor is touched right now, or None."""
    for command, keys in TOUCH:
        if is_touched(keys):
            return command
    return None


def wait_release():
    """Wait until no sensor is touched, so one touch gives one command."""
    start = time.time()
    while time.time() - start < 5:
        if touched_command() is None:
            break
        time.sleep(0.1)
    time.sleep(0.5)


# -------------------------------------------------------------- live view ----
def stream_loop():
    """Background thread: grabs small frames from the camera for the window.
    It lets go of the camera while take_photo() makes a big photo."""
    cam = ALProxy("ALVideoDevice", IP, PORT)
    handle = None
    while not stop_flag.is_set():
        try:
            if photo_request.is_set():
                if handle is not None:
                    cam.unsubscribe(handle)
                    handle = None
                stream_idle.set()
                time.sleep(0.1)
                continue
            stream_idle.clear()
            if handle is None:
                handle = cam.subscribeCamera("duro_view", PHOTO_CAMERA, 1, 11, 10)   # 320x240 RGB
            frame = cam.getImageRemote(handle)
            if frame and frame[6]:
                latest_frame[0] = (frame[0], frame[1], str(frame[6]))
            time.sleep(0.08)
        except Exception:
            if handle is not None:
                try:
                    cam.unsubscribe(handle)
                except Exception:
                    pass
                handle = None
            time.sleep(0.5)
    if handle is not None:
        try:
            cam.unsubscribe(handle)
        except Exception:
            pass


# ------------------------------------------------------------------ photo ----
def save_png(path, width, height, rgb):
    """Write an RGB image as PNG using only the standard library."""
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    row = width * 3
    raw = b"".join(b"\x00" + bytes(rgb[y * row:(y + 1) * row]) for y in range(height))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def take_photo():
    """Grab one frame, save it as PNG, return the full path."""
    if not os.path.isdir(PHOTO_DIR):
        os.makedirs(PHOTO_DIR)
    stream_idle.clear()
    photo_request.set()                                 # ask the live view to release the camera
    try:
        stream_idle.wait(2)
        handle = video.subscribeCamera("duro_cam", PHOTO_CAMERA, PHOTO_RES, 11, 10)   # RGB
        try:
            if CAMERA_BRIGHTNESS is not None:
                video.setCameraParameter(handle, 0, CAMERA_BRIGHTNESS)   # 0 = brightness
            time.sleep(1.5)                             # camera warm-up + exposure settles
            frame = None
            for _ in range(10):                         # the first frames can be empty
                frame = video.getImageRemote(handle)
                if frame:
                    break
                time.sleep(0.2)
        finally:
            video.unsubscribe(handle)                   # ALWAYS unsubscribe
    finally:
        photo_request.clear()                           # the live view continues
    if not frame:
        raise RuntimeError("camera returned no image")
    width, height, data = frame[0], frame[1], bytearray(frame[6])
    path = os.path.join(PHOTO_DIR, time.strftime("photo_%Y%m%d_%H%M%S.png"))
    save_png(path, width, height, data)
    print("Saved: " + os.path.abspath(path))
    leds.fadeRGB("FaceLeds", 0xFFFFFF, 0.05)            # short flash
    return os.path.abspath(path)


def recognize_all(photo_path):
    """Run camera.py (Python 3). Return {card_code: (x, y)}, x and y are 0..1."""
    proc = subprocess.Popen(CARD_CMD + [photo_path, "--json"],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        cwd=SCRIPT_DIR, creationflags=0x08000000)  # без чёрного окна
    start = time.time()
    while proc.poll() is None:
        if stop_flag.is_set():                          # chest button: abort recognition
            proc.kill()
            raise RuntimeError("stopped")
        if time.time() - start > CARD_TIMEOUT:
            proc.kill()
            raise RuntimeError("card recognition timed out")
        time.sleep(0.2)
    output = proc.stdout.read()
    print(output)
    for line in output.splitlines():
        if line.startswith("JSON:"):
            found = {}
            for item in json.loads(line[len("JSON:"):]):
                code = str(item["card"]).upper()        # NAOqi wants str, not unicode
                if parse(code):                         # ignores 2..5 and unknown classes
                    found[code] = (item["x"], item["y"])
            try:
                os.startfile(os.path.splitext(photo_path)[0] + "_result.jpg")
            except Exception:
                pass
            return found
    raise RuntimeError("camera.py gave no JSON line")


def scan_cards():
    """Look down at the cards, take a photo, return {code: (x, y)}."""
    log("scanning")
    motion.setAngles(["HeadYaw", "HeadPitch"], [0.0, HEAD_PITCH], 0.2)
    time.sleep(1)
    try:
        path = take_photo()
    finally:
        motion.setAngles(["HeadYaw", "HeadPitch"], [0.0, 0.0], 0.2)
    return recognize_all(path)


def scan_cards_def():
    """Look at the table (defend / throw in), take a photo, return {code: (x, y)}.
    The head is tilted like in scan_cards(), otherwise the cards are cut off at the
    bottom edge of the picture or not visible at all."""
    log("scanning")
    motion.setAngles(["HeadYaw", "HeadPitch"], [0.0, TABLE_HEAD_PITCH], 0.2)
    time.sleep(1)
    try:
        path = take_photo()
    finally:
        motion.setAngles(["HeadYaw", "HeadPitch"], [0.0, 0.0], 0.2)
    return recognize_all(path)


# --------------------------------------------------------------- pointing ----
def point_at_card(x):
    """Point at the card whose photo x is given (0 = image left, 1 = image right)."""
    y = (0.5 - x) * SPAN_Y                              # image left = robot's left = +y
    arm = "LArm" if y > 0 else "RArm"
    tracker.pointAt(arm, [POINT_X, y, POINT_Z], 0, 0.3)  # frame 0 = torso
    for _ in range(int(POINT_HOLD * 10)):               # hold, but react to the stop button
        if stop_flag.is_set():
            break
        time.sleep(0.1)
    posture.goToPosture("StandInit", SPEED)             # arm back


def play_card(code):
    """Say it, point at it, forget it (the human moves the card for the robot)."""
    say("I play " + card_name(code))
    point_at_card(hand[code][0])
    del hand[code]
    table_cards.add(code)                               # the human moves it onto the table
    trusted_table.add(code)                             # robot knows it is on the table, even if covered
    sync_table_ranks()
    if not hand:
        # not the end yet: the human may still deal new cards from the deck.
        # The end is decided in round_command().
        say("That was my last card")

# --------------------------------------------------------------- commands ----
def look_command():
    found = scan_cards()
    hand.clear()
    hand.update(found)
    for cards in (table_cards, discard, opp_known, trusted_table):   # a card in my hand is not anywhere else
        cards.difference_update(hand)
    sync_table_ranks()
    if not hand:
        say("I see no cards")
        return
    print("Hand: " + " ".join(sorted(hand)))              # only in the console
    say("I have %d cards" % len(hand))                    # only the number is spoken

def trump_command():
    global trump, trump_card
    found = scan_cards()
    if not found:
        say("I see no card")
    elif len(found) > 1:
        say("Show me only one card")
    else:
        trump_card = list(found.keys())[0]
        trump = parse(trump_card)[1]
        say("Trump is " + SUITS[trump])


def attack_command():
    """First attack of the round: the weakest card. Next attacks (throwing in):
    the robot looks at the table and plays only ranks that are already on it.
    If the robot has just defended, its next attack means that the old round ended
    in "бито" and the opponent dealt new cards: the robot closes that round (discard,
    new hand) and attacks as in a new round."""
    if robot_defended:
        round_command()                                 # counts the discard, looks at the new hand
        if stop_flag.is_set():                          # no cards left: the robot has won
            return
    if not hand:
        say("Let me look at my cards first")
        return
    if table_cards:                                     # not the first attack: look at the table
        update_table(scan_cards_def())
        if len(table_cards) >= MAX_TABLE:               # 6 attacking + 6 defending cards
            say("The table is full")
            end_round_table()                           # the attack is over
            say("The round is over. Clear the table")
            return
    code = choose_attack()
    if code is None:
        say("I have nothing to add")
        if table_cards:
            end_round_table()                           # the attack is over: the table is cleared
            say("The round is over. Clear the table")
        return
    play_card(code)


def defend_command():
    global robot_took, robot_defended
    if not hand or trump is None:
        say("I need my cards and the trump first")
        return
    found = scan_cards_def()
    # the card to beat is the only card that is neither mine nor already known on the table
    new = [c for c in found if c not in hand and c not in table_cards]
    if not new:
        say("I do not see the card to beat")
        return
    if len(new) > 1:
        say("Show me only one card to beat")
        return
    update_table(found)
    attacker = new[0]
    trusted_table.add(attacker)                         # robot's answer will cover it
    say("You attack with " + card_name(attacker))
    code = choose_defense(attacker)
    if code is None:
        robot_took = True                               # the table goes to my hand
        say("I take the cards")
        return
    robot_defended = True                               # the round will end in "бито"
    play_card(code)


def round_command(opp_took=False):
    """Round is over: human cleared the table (and dealt new cards if the deck is not empty).
    NAO looks at its cards. No cards at all = NAO has won, the game ends.
    opp_took=True: the opponent could not beat and took the table (button in the window)."""
    global robot_took, last_table, robot_defended
    robot_defended = False
    if robot_took:
        pass                                            # the table cards are in my hand now
    elif opp_took:
        cards = set(table_cards) | last_table           # the round may be already closed automatically
        discard.difference_update(cards)
        opp_known.update(cards)                         # I know these cards: the opponent holds them
    else:
        discard.update(table_cards)                     # beaten: out of the game
    robot_took = False
    last_table = set()
    table_cards.clear()
    del table_ranks[:]
    say("New round")
    found = scan_cards()
    hand.clear()
    hand.update(found)
    discard.difference_update(hand)
    opp_known.difference_update(hand)
    if not hand:
        say("I have no cards left. I win! Good game")
        stop_flag.set()
    else:
        say("I have %d cards" % len(hand))
    trusted_table.clear()    


def taken_command():
    round_command(True)


def reset_command():
    """Forget everything that was counted (table, discard, opponent's cards).
    My hand and the trump stay. Use it after tests or when the counter got wrong."""
    global robot_took, last_table, robot_defended
    table_cards.clear()
    discard.clear()
    opp_known.clear()
    last_table = set()
    robot_took = False
    robot_defended = False
    del table_ranks[:]
    say("Counter reset")
    trusted_table.clear()


COMMANDS = {"look": look_command, "trump": trump_command, "attack": attack_command,
            "defend": defend_command, "round": round_command, "taken": taken_command,
            "reset": reset_command}


# ------------------------------------------------------------- game thread ----
def game_loop():
    """The whole game. Runs in a background thread; the window runs in the main thread."""
    try:
        log("preparing")
        life.setState("disabled")                       # FIRST: autonomous life off
        motion.wakeUp()
        motion.setCollisionProtectionEnabled("Arms", True)
        posture.goToPosture("Stand", SPEED)

        audio.setOutputVolume(30)
        tts.setLanguage("English")

        watcher = threading.Thread(target=watch_stop)
        watcher.daemon = True
        watcher.start()

        say("Ready to play")
        log("ready")
        ready.set()
        while not stop_flag.is_set():
            from_pc = False
            try:
                command = command_queue.get_nowait()    # button in the window
                from_pc = True
            except Queue.Empty:
                command = touched_command()             # touch sensor of the robot
            if command is None:
                time.sleep(0.1)
                continue
            busy.set()
            try:
                if from_pc:
                    print("Clicked: " + command)
                    log("pc_pressed", tr("n_" + command))
                else:
                    print("Touched: " + command)
                    log("pressed_" + command)
                try:
                    COMMANDS[command]()
                except Exception as e:
                    print("Action failed: " + str(e))
                    if not stop_flag.is_set():
                        log("action_failed", err_text(e))
                if not stop_flag.is_set():
                    if from_pc:
                        time.sleep(0.5)
                    else:
                        wait_release()
                try:                                    # forget clicks made during the action
                    while True:
                        command_queue.get_nowait()
                except Queue.Empty:
                    pass
            finally:
                busy.clear()
            if stop_flag.is_set():
                break
        print("Game over")
    except Exception as e:
        print("Game thread error: " + str(e))
        log("error", err_text(e))
    finally:
        stop_flag.set()
        log("game_over")
        try:
            posture.goToPosture("Crouch", SPEED)
            motion.rest()
        except Exception:
            pass
        game_done.set()


# ------------------------------------------------------------------ window ----
def check_input(ip, port):
    """Return (ip, port, None) if the input is correct, otherwise (None, None, key of the error text)."""
    ip = ip.strip()
    port = port.strip()
    parts = ip.split(".")
    ok = len(parts) == 4
    if ok:
        for p in parts:
            if not (p.isdigit() and len(p) <= 3 and int(p) <= 255):
                ok = False
    if not ok:
        return None, None, "err_ip"
    if not (port.isdigit() and 1 <= int(port) <= 65535):
        return None, None, "err_port"
    return ip, int(port), None


class App(object):
    def __init__(self):
        self.root = tk.Tk()
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.connected = False
        self.closing_since = None
        self.conn_queue = Queue.Queue()
        self.last_frame = None
        self.view_image = None
        self.screen = None
        self.texts = []                 # (widget, key): re-translated when the language changes
        self.error_key = None           # error text under the fields (key of STR) or None
        self.error_fg = "#cc0000"
        self.error_label = None
        self.status = ("status_init", ())
        self.status_fg = "#006600"
        self.status_label = None
        self.video_label = None
        self.stop_button = None
        self.count_label = None
        self.count_cache = None
        self.cmd_buttons = []

        # language bar: always on top, for both screens
        bar = tk.Frame(self.root, padx=10, pady=6)
        bar.pack(fill="x")
        self.lang_text = tk.Label(bar, fg="#555555")
        self.lang_text.pack(side="left")
        self.lang_buttons = {}
        for code in ("ru", "en"):
            b = tk.Button(bar, text=code.upper(), width=4,
                          command=lambda c=code: self.set_language(c))
            b.pack(side="left", padx=(6, 0))
            self.lang_buttons[code] = b

        self.show_connect()
        self.apply_language()

    # ---------- language ----------
    def L(self, parent, key, **options):
        """Label whose text is translated and re-translated on language switch."""
        w = tk.Label(parent, text=tr(key), **options)
        self.texts.append((w, key))
        return w

    def set_language(self, code):
        global LANG
        LANG = code
        self.apply_language()

    def apply_language(self):
        self.root.title(tr("title"))
        self.lang_text.config(text=tr("lang_label"))
        for code, b in self.lang_buttons.items():
            if code == LANG:
                b.config(relief="sunken", font=("Arial", 9, "bold"))
            else:
                b.config(relief="raised", font=("Arial", 9))
        for widget, key in self.texts:
            widget.config(text=tr(key))
        if self.error_label is not None:
            text = tr(self.error_key) if self.error_key else u""
            self.error_label.config(text=text, fg=self.error_fg)
        if self.video_label is not None and self.view_image is None:
            self.video_label.config(text=tr("video_wait"))
        if self.status_label is not None:
            self.render_status()
        if self.closing_since is not None and self.stop_button is not None:
            self.stop_button.config(text=tr("stopping_btn"))
        if self.count_label is not None:
            self.render_counting(True)

    def render_status(self):
        key, args = self.status
        text = tr(key) % args if args else tr(key)
        self.status_label.config(text=text, fg=self.status_fg)

    def set_error(self, key, fg="#cc0000"):
        self.error_key = key
        self.error_fg = fg
        self.error_label.config(text=tr(key) if key else u"", fg=fg)

    def clear(self):
        if self.screen is not None:
            self.screen.destroy()
        self.texts = []
        self.error_label = None
        self.video_label = None
        self.status_label = None
        self.stop_button = None
        self.count_label = None
        self.count_cache = None
        self.cmd_buttons = []
        self.screen = tk.Frame(self.root, padx=20, pady=10)
        self.screen.pack()

    # ---------- screen 1: IP and port ----------
    def show_connect(self):
        self.clear()
        f = self.screen
        self.L(f, "conn_title", font=("Arial", 16, "bold")).grid(row=0, column=0, columnspan=2, pady=(0, 6))
        self.L(f, "conn_hint", fg="#555555").grid(row=1, column=0, columnspan=2, pady=(0, 12))

        self.L(f, "ip_label", font=("Arial", 11)).grid(row=2, column=0, sticky="e", pady=4)
        self.ip_var = tk.StringVar(value=IP)
        ip_entry = tk.Entry(f, textvariable=self.ip_var, width=20, font=("Arial", 12))
        ip_entry.grid(row=2, column=1, sticky="w", padx=8)
        self.L(f, "ip_example", fg="#888888").grid(row=3, column=1, sticky="w", padx=8)

        self.L(f, "port_label", font=("Arial", 11)).grid(row=4, column=0, sticky="e", pady=4)
        self.port_var = tk.StringVar(value=str(PORT))
        port_entry = tk.Entry(f, textvariable=self.port_var, width=8, font=("Arial", 12))
        port_entry.grid(row=4, column=1, sticky="w", padx=8)
        self.L(f, "port_example", fg="#888888").grid(row=5, column=1, sticky="w", padx=8)

        self.L(f, "deck_label", font=("Arial", 11)).grid(row=6, column=0, sticky="e", pady=(8, 4))
        deck_box = tk.Frame(f)
        deck_box.grid(row=6, column=1, sticky="w", padx=8, pady=(8, 4))
        self.deck_var = tk.IntVar(value=DECK_SIZE)
        for size in (36, 52):
            rb = tk.Radiobutton(deck_box, text=tr("deck_%d" % size), variable=self.deck_var,
                                value=size, font=("Arial", 11))
            rb.pack(side="left", padx=(0, 10))
            self.texts.append((rb, "deck_%d" % size))

        self.error_label = tk.Label(f, text=u"", fg="#cc0000", justify="left", wraplength=400)
        self.error_label.grid(row=7, column=0, columnspan=2, pady=(10, 4))
        self.error_key = None

        self.connect_button = tk.Button(f, text=tr("connect_btn"), font=("Arial", 12, "bold"),
                                        width=18, command=self.on_connect)
        self.texts.append((self.connect_button, "connect_btn"))
        self.connect_button.grid(row=8, column=0, columnspan=2, pady=(6, 0))
        self.root.bind("<Return>", lambda event: self.on_connect())
        ip_entry.focus_set()

    def on_connect(self):
        if self.connected or str(self.connect_button["state"]) == "disabled":
            return
        ip, port, error = check_input(self.ip_var.get(), self.port_var.get())
        if error:
            self.set_error(error)
            return
        set_deck(self.deck_var.get())                   # 36 or 52 cards, fixed for the game
        self.set_error("connecting", "#333333")
        self.connect_button.config(state="disabled")

        def work():
            try:
                connect(ip, port)
                self.conn_queue.put(None)
            except Exception as e:
                self.conn_queue.put(err_text(e))
        t = threading.Thread(target=work)
        t.daemon = True
        t.start()
        self.root.after(100, self.poll_connect)

    def poll_connect(self):
        try:
            result = self.conn_queue.get_nowait()
        except Queue.Empty:
            self.root.after(100, self.poll_connect)
            return
        if result is None:
            self.connected = True
            self.root.unbind("<Return>")
            self.show_main()
        else:
            self.connect_button.config(state="normal")
            self.set_error("conn_fail")
            print("Connect failed: " + result.encode("utf-8", "replace"))

    # ---------- screen 2: camera, help, stop button ----------
    if not os.path.isdir(PHOTO_DIR):
        os.makedirs(PHOTO_DIR)
    def show_main(self):
        self.clear()
        f = self.screen
        w, h = 320 * VIEW_ZOOM // VIEW_SUB, 240 * VIEW_ZOOM // VIEW_SUB
        top = tk.Frame(f)
        top.pack()
        box = tk.Frame(top, width=w, height=h, bg="black")
        box.pack(side="left")
        box.pack_propagate(False)
        self.video_label = tk.Label(box, bg="black", fg="white", text=tr("video_wait"))
        self.video_label.pack(expand=True, fill="both")

        count_frame = tk.LabelFrame(top, text=tr("count_title"), font=("Arial", 10, "bold"),
                                    padx=8, pady=4)
        count_frame.pack(side="left", fill="y", padx=(10, 0))
        self.texts.append((count_frame, "count_title"))
        self.count_label = tk.Label(count_frame, text=u"", justify="left", anchor="nw",
                                    font=("Arial", 10), width=30, wraplength=240)
        self.count_label.pack(fill="both", expand=True)

        pc_frame = tk.LabelFrame(f, text=tr("pc_title"), font=("Arial", 10, "bold"), padx=8, pady=6)
        pc_frame.pack(fill="x", pady=(10, 0))
        self.texts.append((pc_frame, "pc_title"))
        self.cmd_buttons = []
        for i, command in enumerate(("look", "trump", "attack", "defend", "round", "taken", "reset")):
            b = tk.Button(pc_frame, text=tr("n_" + command), width=14, state="disabled",
                          command=lambda c=command: self.on_command(c))
            b.grid(row=i // 3, column=i % 3, padx=3, pady=2)
            self.texts.append((b, "n_" + command))
            self.cmd_buttons.append(b)

        help_frame = tk.LabelFrame(f, text=tr("help_title"), font=("Arial", 10, "bold"), padx=8, pady=4)
        help_frame.pack(fill="x", pady=(10, 4))
        self.texts.append((help_frame, "help_title"))
        self.L(help_frame, "help_intro", justify="left", anchor="w", wraplength=w - 20,
               fg="#333333").grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        for i, (where, name, text) in enumerate(HELP_ROWS):
            self.L(help_frame, where, font=("Arial", 10, "bold"), anchor="w",
                   width=15).grid(row=i + 1, column=0, sticky="nw")
            self.L(help_frame, name, font=("Arial", 10, "bold"), fg="#0055aa", anchor="w",
                   width=12).grid(row=i + 1, column=1, sticky="nw")
            self.L(help_frame, text, anchor="w", justify="left",
                   wraplength=w - 200).grid(row=i + 1, column=2, sticky="nw", pady=1)

        self.status = ("status_init", ())
        self.status_fg = "#006600"
        self.status_label = tk.Label(f, text=u"", anchor="w", wraplength=w, justify="left")
        self.status_label.pack(fill="x", pady=(6, 6))
        self.render_status()

        self.stop_button = tk.Button(f, text=tr("stop_btn"), font=("Arial", 12, "bold"),
                                     bg="#cc2222", fg="white", activebackground="#aa0000",
                                     activeforeground="white", width=22, command=self.on_close)
        self.stop_button.pack()
        self.texts.append((self.stop_button, "stop_btn"))
        tk.Button(f, text=u"Photos", width=22,
          command=lambda: os.startfile(os.path.abspath(PHOTO_DIR))).pack(pady=(0, 6))

        for target in (stream_loop, game_loop):
            t = threading.Thread(target=target)
            t.daemon = True
            t.start()
        self.root.after(100, self.tick)

    def tick(self):
        # newest camera frame
        frame = latest_frame[0]
        if frame is not None and frame is not self.last_frame:
            self.last_frame = frame
            try:
                width, height, data = frame
                ppm = "P6 %d %d 255\n" % (width, height) + data
                image = tk.PhotoImage(data=ppm, format="PPM")
                image = image.zoom(VIEW_ZOOM).subsample(VIEW_SUB)
                self.view_image = image                 # keep a reference or Tk drops it
                self.video_label.config(image=image, text=u"")
            except Exception as e:
                print("Frame error: " + str(e))
        # newest message from the robot
        message = None
        try:
            while True:
                message = status_queue.get_nowait()
        except Queue.Empty:
            pass
        if message is not None and self.closing_since is None:
            self.status = message
            self.status_fg = "#006600"
            self.render_status()
        self.update_buttons()
        self.render_counting()
        # finish
        if game_done.is_set() or (self.closing_since is not None
                                  and time.time() - self.closing_since > 30):
            self.root.destroy()
            return
        self.root.after(100, self.tick)

    def update_buttons(self):
        """Command buttons work only when the robot is ready and not busy."""
        enabled = (ready.is_set() and not busy.is_set() and self.closing_since is None
                   and not stop_flag.is_set())
        state = "normal" if enabled else "disabled"
        for b in self.cmd_buttons:
            if str(b["state"]) != state:
                b.config(state=state)

    def render_counting(self, force=False):
        """Card counter panel: what the robot knows about the cards."""
        if self.count_label is None:
            return
        try:
            info = counting_info()
        except RuntimeError:                            # sets changed while reading: next time
            return
        trump_text = card_short(info["trump_card"]) if info["trump_card"] else u"-"
        opp_text = u" ".join(card_short(c) for c in info["opp"]) or u"-"
        hand_text = u" ".join(card_short(c) for c in info["hand_cards"]) or u"-"
        lines = [tr("count_deck") % info["deck"],
                 tr("count_hand") % info["hand"],
                 tr("count_hand_cards") % hand_text,
                 tr("count_table") % info["table"],
                 tr("count_discard") % info["discard"],
                 tr("count_trump") % trump_text,
                 tr("count_opp") % opp_text,
                 tr("count_unseen") % len(info["unseen"])]
        for suit in ("S", "H", "D", "C"):                # which cards were never seen, by suit
            ranks = [c[:-1] for c in info["unseen"] if c[-1] == suit]
            lines.append(SUIT_SYMBOLS[suit] + u"  " + (u" ".join(ranks) or u"-"))
        text = u"\n".join(lines)
        if force or text != self.count_cache:
            self.count_cache = text
            self.count_label.config(text=text)

    def on_command(self, command):
        """A command button was pressed: give the command to the game thread."""
        if busy.is_set() or not ready.is_set() or self.closing_since is not None:
            return
        busy.set()                                      # blocks a double click at once
        command_queue.put(command)
        self.update_buttons()

    def on_close(self):
        """'Turn off' button or the window cross."""
        if not self.connected:
            self.root.destroy()
            return
        if self.closing_since is not None:
            return
        self.closing_since = time.time()
        stop_flag.set()
        self.stop_button.config(state="disabled", text=tr("stopping_btn"))
        self.status = ("stopping_status", ())
        self.status_fg = "#aa5500"
        self.render_status()

        def silence():
            try:
                tts.stopAll()
            except Exception:
                pass
        t = threading.Thread(target=silence)
        t.daemon = True
        t.start()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().run()