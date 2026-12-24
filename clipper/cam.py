"""Finds the streamer's webcam box on screen by itself, so a layout change is followed without editing config.

Gemini looks at one frame and says where the webcam overlay is (real people, not game characters);
the box edges are then snapped to the overlay's border lines (they stay still while the game moves),
and the face finder must see someone inside it."""
from pathlib import Path

import cv2
import numpy as np

from .render import FACE_MODEL


def frames(videos: list[Path], per_video: int = 1) -> list[np.ndarray]:
    """A few frames spread over the given videos (pieces some time apart work best)."""
    out = []
    for v in videos:
        cap = cv2.VideoCapture(str(v))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        for k in range(per_video):
            if n > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, int((k + 0.5) / per_video * n))
            ok, fr = cap.read()
            if not ok and n > 0:  # some streams' raw pieces cannot be jumped into: walk to the frame from the start
                cap.release()
                cap = cv2.VideoCapture(str(v))
                for _ in range(int((k + 0.5) / per_video * n)):
                    if not cap.grab():
                        break
                ok, fr = cap.read()
            if ok:
                out.append(fr)
        cap.release()
    return out


def _snap(frs, x0, y0, x1, y1):
    """Moves each edge to the strongest still line nearby (the overlay's border)."""
    g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32) for f in frs]
    H, W = g[0].shape
    gx = np.mean([np.abs(np.diff(a, axis=1)) for a in g], axis=0)  # still edges add up, moving ones blur out
    gy = np.mean([np.abs(np.diff(a, axis=0)) for a in g], axis=0)
    tol_x, tol_y = int(W * 0.04), int(H * 0.05)

    def best(prof, guess, lo, hi):
        lo, hi = max(lo, 0), min(hi, len(prof))
        if hi - lo < 3:
            return guess
        seg = prof[lo:hi]
        k = int(np.argmax(seg))
        return lo + k + 1 if seg[k] > 2.5 * (np.median(seg) + 1e-3) else guess

    ya, yb = max(y0, 0), min(y1, H)
    xa, xb = max(x0, 0), min(x1, W)
    if x0 > W * 0.015:
        x0 = best(gx[ya:yb].mean(axis=0), x0, x0 - tol_x, x0 + tol_x)
    else:
        x0 = 0
    if x1 < W * 0.985:
        x1 = best(gx[ya:yb].mean(axis=0), x1, x1 - tol_x, x1 + tol_x)
    else:
        x1 = W
    if y0 > H * 0.015:
        y0 = best(gy[:, xa:xb].mean(axis=1), y0, y0 - tol_y, y0 + tol_y)
    else:
        y0 = 0
    if y1 < H * 0.985:
        y1 = best(gy[:, xa:xb].mean(axis=1), y1, y1 - tol_y, y1 + tol_y)
    else:
        y1 = H

    # A little taller than 16:9: a stronger line of the game above or below was taken for the border, and a strip of
    # game stays on the webcam. Cut to 16:9, but only where a still line really is.
    want = round((x1 - x0) * 9 / 16)
    if want * 1.02 < y1 - y0 < want * 1.25:
        prof, near = gy[:, max(x0, 0):min(x1, W)].mean(axis=1), max(int(H * 0.008), 3)

        def line(y):
            """(strength against its surroundings, exact place) of the strongest line close to y."""
            lo, hi = max(y - near, 0), min(y + near, len(prof))
            around = prof[max(y - tol_y, 0):min(y + tol_y, len(prof))]
            if hi - lo < 2:
                return 0.0, y
            k = int(np.argmax(prof[lo:hi]))
            return float(prof[lo + k] / (np.median(around) + 1e-3)), lo + k + 1

        top, bottom = line(y1 - want), line(y0 + want)
        if top[0] > 2.5 and (y1 == H or top[0] >= bottom[0]):
            y0 = top[1]
        elif bottom[0] > 2.5 and y1 != H:
            y1 = bottom[1]
    return x0, y0, x1, y1


def people_in(frs, box) -> int:
    """In how many frames the face finder sees someone inside box (fractions); small faces are looked at closer."""
    H, W = frs[0].shape[:2]
    x, y, w, h = int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H)
    seen = 0
    for fr in frs:
        crop = fr[y:y + h, x:x + w]
        if crop.size == 0:
            continue
        crop = cv2.resize(crop, None, fx=2, fy=2) if h < H * 0.5 else crop
        det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (crop.shape[1], crop.shape[0]), 0.6)
        _, faces = det.detect(crop)
        seen += faces is not None and len(faces) > 0
    return seen


def _ask(llm, fr, frs, W, H):
    jpg = cv2.imencode(".jpg", cv2.resize(fr, (1280, int(1280 * H / W))), [cv2.IMWRITE_JPEG_QUALITY, 85])[1]
    a = llm.json("""This is a frame of a live game stream. Streamers often put a WEBCAM overlay on top of the game:
a rectangle (usually in a corner) showing the real streamer or a group of real people in a room.
Game characters, cutscenes, trailers and videos on screen are NOT the webcam.
If the whole screen is the camera (just chatting, no game), that is not an overlay: webcam=false.
Answer JSON: {"webcam": true/false, "box_2d": [ymin, xmin, ymax, xmax]} with the overlay's outer border,
coordinates normalized to 0-1000.""", images=[jpg.tobytes()])
    if isinstance(a, list):  # sometimes the answer comes wrapped in a list
        a = next((x for x in a if isinstance(x, dict)), {})
    if not a.get("webcam") or len(a.get("box_2d") or []) != 4:
        return None
    y0, x0, y1, x1 = (float(v) / 1000 for v in a["box_2d"])
    x0, y0, x1, y1 = _snap(frs, int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H))
    w, h = (x1 - x0) / W, (y1 - y0) / H
    if not (0.08 < w < 0.7 and 0.08 < h < 0.7):  # not a corner overlay
        return None
    box = [round(x0 / W, 3), round(y0 / H, 3), round(w, 3), round(h, 3)]
    return box if people_in(frs, box) >= max(1, len(frs) // 3) else None


def faces_outside(frs, box) -> int:
    """In how many frames a clear face is seen outside box: the whole screen is a camera (no overlay)."""
    H, W = frs[0].shape[:2]
    x, y, w, h = box[0] * W, box[1] * H, box[2] * W, box[3] * H
    det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (W, H), 0.8)
    n = 0
    for fr in frs:
        _, faces = det.detect(fr)
        out = [f for f in (faces if faces is not None else [])
               if not (x <= f[0] + f[2] / 2 <= x + w and y <= f[1] + f[3] / 2 <= y + h)]
        n += len(out) > 0
    return n


def find(llm, frs: list[np.ndarray], known=None):
    """[x, y, w, h] fractions of the webcam box, None when there is no webcam, raises when unsure (LLM error).
    Each frame is asked (newest first): a menu or a full-screen cutscene in one frame hides the overlay.
    known: the last box; kept when the look says "no webcam" but people still sit in it and the rest of
    the screen has no faces (a full-screen camera has faces everywhere)."""
    if not frs:
        raise ValueError("kare yok")
    H, W = frs[0].shape[:2]
    for fr in reversed(frs):
        box = _ask(llm, fr, frs, W, H)
        if box:
            return box
    if known and people_in(frs, known) >= max(1, len(frs) // 2) and faces_outside(frs, known) < max(1, len(frs) // 2):
        return list(known)
    return None


def _same(a, b) -> bool:
    """Do two boxes (x, y, w, h) cover mostly the same place?"""
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    both = ix * iy
    return both > 0.5 * (a[2] * a[3] + b[2] * b[3] - both)


def decide(rows: list[dict]):
    """(kind, box) from the per-frame answers. The box is x, y, w, h in 0-1 and only for "overlay".
    "whole" = show the full picture uncut: a video call, a page or video being watched, or a layout that
    changes during the clip (one fixed webcam cut would show the wrong person or an empty room)."""
    kinds = [r.get("layout") for r in rows]
    if kinds.count("call") * 3 >= len(rows):
        return "whole", None
    boxes = []
    for r in rows:
        b = r.get("box_2d") or []
        if r.get("layout") == "overlay" and len(b) == 4:
            y0, x0, y1, x1 = (float(v) / 1000 for v in b)
            if 0.08 < x1 - x0 < 0.7 and 0.08 < y1 - y0 < 0.7:
                boxes.append((x0, y0, x1 - x0, y1 - y0))
    if boxes:
        best = max(([b for b in boxes if _same(a, b)] for a in boxes), key=len)
        if len(best) * 3 >= len(rows) * 2:  # in the same place in at least two thirds of the clip
            return "overlay", [float(v) for v in np.median(np.array(best), axis=0)]
        return "whole", None
    return ("whole" if kinds.count("screen") * 2 >= len(rows) else "none"), None


def layout(llm, frs: list[np.ndarray]):
    """How THIS clip looks: ("overlay", box), ("whole", None) or ("none", None). Raises when it cannot tell."""
    if not frs:
        raise ValueError("kare yok")
    H, W = frs[0].shape[:2]
    jpgs = [cv2.imencode(".jpg", cv2.resize(f, (960, int(960 * H / W))), [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
            for f in frs]
    a = llm.json(f"""These {len(frs)} images are frames of one live stream clip, in time order. For EACH frame say the layout:
"call" = a video call (Discord, Meet, Zoom): camera tiles of two or more different people next to each other, or one
  caller's tile enlarged, or call buttons (red hang-up button) visible. Also when the streamer's own camera is one of the tiles.
"overlay" = ONE webcam rectangle of the streamer (alone or friends in the same room) laid over a game, page or video.
  People inside a video, page or call that is being watched are NOT the webcam.
"screen" = no webcam; a web page, social media, chat, a video being watched, a menu or the desktop.
"full" = no overlay; only a game, or one camera fills the whole picture.
Answer JSON: {{"frames": [{{"layout": "...", "box_2d": [ymin, xmin, ymax, xmax]}}, ...]}} with exactly {len(frs)} entries;
box_2d only for "overlay": the outer border of the webcam rectangle, normalized to 0-1000.""", images=jpgs, must_see=True)
    rows = a if isinstance(a, list) else a.get("frames")
    if not isinstance(rows, list) or len(rows) != len(frs) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("cevap eksik")
    kind, box = decide(rows)
    if kind != "overlay":
        return kind, None
    x, y, w, h = box
    x0, y0, x1, y1 = _snap(frs, int(x * W), int(y * H), int((x + w) * W), int((y + h) * H))
    box = [round(x0 / W, 3), round(y0 / H, 3), round((x1 - x0) / W, 3), round((y1 - y0) / H, 3)]
    if people_in(frs, box) * 2 < len(frs):  # an empty chair on top is worse than no webcam on top
        return "whole", None
    return "overlay", box


def _inside(a, b) -> bool:
    """Does box a lie (at least 90 %) inside box b?"""
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return ix * iy >= 0.9 * a[2] * a[3]


def for_clip(llm, raw: Path, last, log, measured=None):
    """What render needs for this clip: a box, "whole", or None (no webcam). Looked for on the clip itself: the box
    from the 30-minute check can be old. When the look fails, `last` is used.
    measured: a box measured by hand; it wins over a found box inside it (a cut-off edge, e.g. half a head)."""
    try:
        frs = frames([raw], per_video=6)
        kind, box = layout(llm, frs)
    except Exception as e:
        log(f"kesitin kamerası sorulamadı, son bilinen kullanılıyor: {type(e).__name__}: {e}")
        return last
    if measured and (kind == "overlay" and _inside(box, measured)
                     or kind == "none" and people_in(frs, measured) * 3 >= len(frs) * 2):
        kind, box = "overlay", list(measured)  # "none" with a face in the measured place: the webcam was overlooked
    log(f"kesitin düzeni: {kind} {box or ''}")
    return box if kind == "overlay" else "whole" if kind == "whole" else None


def where(box) -> str:
    if not box:
        return "yok"
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    return ("üst" if cy < 0.4 else "alt" if cy > 0.6 else "orta") + " " + \
        ("sol" if cx < 0.4 else "sağ" if cx > 0.6 else "orta")
