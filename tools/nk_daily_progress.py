"""Read the NIKKE daily activity counter from one game frame."""

import argparse
from pathlib import Path
import re

import cv2
import numpy as np

from rapidocr import RapidOCR


SCORE = re.compile(r"(0|[1-9][0-9]{0,2})/100")


def _crop(frame, x, y, offsets):
    height, width = frame.shape[:2]
    left, top, right, bottom = offsets
    x1, x2 = round((x + left) * width), round((x + right) * width)
    y1, y2 = round(y * height + top * width), round(y * height + bottom * width)
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        return None
    return cv2.resize(frame[y1:y2, x1:x2], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)


def read_frame(frame, engine):
    """Accept a unique counter and confirm its page title and value on the same pixels."""
    height, width = frame.shape[:2]
    page = engine(frame)
    if getattr(page, "boxes", None) is None or not page.txts:
        return None
    candidates = []
    for box, label in zip(page.boxes, page.txts):
        token = "".join(label.split())
        if not SCORE.fullmatch(token):
            continue
        xs, ys = zip(*box)
        x = (min(xs) + max(xs)) / (2 * width)
        y = (min(ys) + max(ys)) / (2 * height)
        if 0.36 < x < 0.42 and 0.36 < y < 0.45:
            candidates.append((token, x, y))
    if len(candidates) != 1:
        return None
    token, x, y = candidates[0]
    # The title and counter move together with the centered panel.
    title = _crop(frame, x, y, (-.017, -.078, .071, -.056))
    counter = _crop(frame, x, y, (-.020, -.008, .020, .007))
    if title is None or counter is None:
        return None
    # Calling the recognition stage preserves the detector settings used by the next frame.
    labels = engine.recognize_txt([title, counter])
    if not labels.txts or len(labels.txts) != 2 or min(labels.scores) < 0.90:
        return None
    title_text, counter_text = ("".join(s.split()).upper() for s in labels.txts)
    if title_text != "DAILYMISSION" or counter_text != token:
        return None
    return int(token.split("/")[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--expect", help="expected integer points or 'unknown'")
    args = parser.parse_args()
    frame = cv2.imdecode(np.fromfile(args.image, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        parser.error("unable to decode the image")
    points = read_frame(frame, RapidOCR())
    result = "unknown" if points is None else str(points)
    print(f"{args.image.name} {result}")
    if args.expect is not None:
        return int(result != args.expect)
    return int(points is None)


if __name__ == "__main__":
    raise SystemExit(main())
