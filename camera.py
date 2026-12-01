# Recognizes playing cards on a photo saved by the robot, locally with ultralytics YOLO.
# No API, no limits. Python 3.12 recommended (see notes).
#
#   py -V:3.12 card_yolo.py                  -> newest photo in the "photos" folder
#   py -V:3.12 card_yolo.py photos\my.png    -> the given photo
#
# Needs a YOLO model trained on playing cards (52 classes) saved as playing-cards.pt
import glob
import json
import os
import sys
sys.stdout.reconfigure(errors="replace")
from ultralytics import YOLO

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODEL_PATH = os.path.join(BASE_DIR, "playing-cards.pt")
PHOTO_DIR = "photos"
CONF = 0.5
OUT_DIR = os.path.join(os.environ.get("APPDATA", BASE_DIR), "DurakNAO")
if not os.path.isdir(OUT_DIR):
    os.makedirs(OUT_DIR)
RESULT_IMAGE = os.path.join(OUT_DIR, "last_result.jpg")   # photo with the detected cards drawn on it

RANKS = {"A": "ace", "J": "jack", "Q": "queen", "K": "king"}
SUITS = {"C": "clubs", "D": "diamonds", "H": "hearts", "S": "spades"}


def pretty(code):
    """'10H' -> '10 of hearts', 'KS' -> 'king of spades'. Unknown names stay as they are."""
    code = code.strip().upper()
    if len(code) >= 2 and code[-1] in SUITS:
        rank = code[:-1]
        return "%s of %s" % (RANKS.get(rank, rank), SUITS[code[-1]])
    return code


def newest_photo():
    files = []
    for pattern in ("*.png", "*.jpg", "*.jpeg"):
        files += glob.glob(os.path.join(PHOTO_DIR, pattern))
    if not files:
        raise SystemExit("No photos found in the '%s' folder." % PHOTO_DIR)
    return max(files, key=os.path.getmtime)


def main():
    if not os.path.isfile(MODEL_PATH):
        raise SystemExit("Model file '%s' not found. Download the weights and put them next to this script."
                         % MODEL_PATH)

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    as_json = "--json" in sys.argv          # list ALL cards with positions (for durak)
    photo = args[0] if args else newest_photo()
    result_path = os.path.splitext(photo)[0] + "_result.jpg"
    print("Photo: " + photo)

    model = YOLO(MODEL_PATH)
    result = model.predict(photo, conf=CONF, verbose=False)[0]

    if as_json:
        # one entry per card: best box, centre as fraction of the image (0..1)
        best = {}
        for box in result.boxes:
            code = result.names[int(box.cls[0])].strip().upper()
            conf = float(box.conf[0])
            xn, yn = box.xywhn[0].tolist()[:2]
            if code not in best or conf > best[code][0]:
                best[code] = (conf, xn, yn)
        cards = [{"card": c, "conf": round(v[0], 3), "x": round(v[1], 3), "y": round(v[2], 3)}
                 for c, v in best.items()]
        result.save(filename=result_path)
        print("JSON: " + json.dumps(cards))     # line read by speka_NAO.py
        return

    if len(result.boxes) == 0:
        print("No card found. Hold one card closer, flat, in good light.")
        print("ANSWER: none")          # line read by speka_NAO.py
        return

    # the same card can be detected several times: keep the best score per class
    found = {}
    for box in result.boxes:
        name = result.names[int(box.cls[0])]
        conf = float(box.conf[0])
        if name not in found or conf > found[name]:
            found[name] = conf
    ranked = sorted(found.items(), key=lambda item: -item[1])

    best_name, best_conf = ranked[0]
    print("Card: %s (confidence %.0f%%)" % (pretty(best_name), best_conf * 100))
    if len(ranked) > 1:
        print("Other candidates:")
        for name, conf in ranked[1:]:
            print("  %s (%.0f%%)" % (pretty(name), conf * 100))

    result.save(filename=result_path)
    print("Saved the marked photo: " + os.path.abspath(RESULT_IMAGE))
    print("ANSWER: " + pretty(best_name))     # line read by speka_NAO.py


if __name__ == "__main__":
    main()