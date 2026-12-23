"""A stream moment -> vertical Short: webcam on top when there is one (found with a face detector),
large gameplay otherwise; Turkish word-timed captions (spoken word in yellow), hook, streamer credit."""
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
FACE_MODEL = ROOT / "models" / "face_yunet.onnx"
SWEARS = re.compile(r"\b(sik\w*|am[ıi]na?\w*|orospu\w*|piç\w*|göt\w*|yarra\w*|yarak\w*|siktir\w*|amk|aq|mk)\b", re.I)
# English channel: swears are masked in captions, slurs never reach a caption (describe() rejects those clips)
SWEARS_EN = re.compile(r"\b(\w*fuck\w*|\w*shit\w*|bitch\w*|asshole\w*|cunt\w*|dick\w*|pussy|bastard\w*)\b", re.I)
_whisper = None


def tr_upper(t: str) -> str:
    return t.replace("i", "İ").replace("ı", "I").upper()


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def known_cam(src: Path, dur: float, box):
    """The streamer's webcam box from config ([x, y, w, h] as fractions), if people are seen in it.
    A wide group camera has faces too small for find_facecam; and the box is empty when the cam is off."""
    cap = cv2.VideoCapture(str(src))
    W, H = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    x, y, w, h = int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H)
    seen = 0
    for k in range(8):
        cap.set(cv2.CAP_PROP_POS_MSEC, (k + 0.5) / 8 * dur * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        crop = cv2.resize(fr[y:y + h, x:x + w], None, fx=2, fy=2)  # small faces: look closer
        det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (crop.shape[1], crop.shape[0]), 0.6)
        _, faces = det.detect(crop)
        seen += faces is not None and len(faces) > 0
    cap.release()
    return (x, y, w, h) if seen >= 2 else None


def find_facecam(src: Path, dur: float):
    """(x, y, w, h) of the webcam box in source pixels, or None (faces must stay in one place)."""
    cap = cv2.VideoCapture(str(src))
    W, H = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
    det = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (int(W), int(H)), 0.8)
    hits = []
    for k in range(8):
        cap.set(cv2.CAP_PROP_POS_MSEC, (k + 0.5) / 8 * dur * 1000)
        ok, fr = cap.read()
        if not ok:
            continue
        _, faces = det.detect(fr)
        # a webcam is a small box near an edge; a big face in the middle is a video/game on screen
        # (an eray test picked a GTA artwork face as the "webcam")
        faces = [f[:4] for f in (faces if faces is not None else [])
                 if H * 0.06 <= f[3] <= H * 0.22 and not (W * 0.3 < f[0] + f[2] / 2 < W * 0.7)]
        if faces:
            hits.append(max(faces, key=lambda f: f[2] * f[3]))
    cap.release()
    if len(hits) < 4:
        return None
    a = np.array(hits, float)
    cx, cy, s = np.median(a[:, 0] + a[:, 2] / 2), np.median(a[:, 1] + a[:, 3] / 2), np.median(a[:, 2])
    if sum(abs(h[0] + h[2] / 2 - cx) < s and abs(h[1] + h[3] / 2 - cy) < s for h in a) < 4:
        return None
    w = max(s * 3.2, s * 2.6 * 1080 / 700)
    h = w * 700 / 1080
    x = min(max(cx - w / 2, 0), W - w)
    y = min(max(cy - h / 2 + s * 0.2, 0), H - h)
    return int(x), int(y), int(w), int(h)


def transcribe(video: Path, lang: str = "tr"):
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = _whisper.transcribe(str(video), language=lang, word_timestamps=True, vad_filter=True)
    return [(w.start, w.end, w.word.strip()) for s in segs for w in s.words if w.word.strip()]


def _t(t):
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _clean(text: str, lang: str = "tr") -> str:
    text = (SWEARS if lang == "tr" else SWEARS_EN).sub(lambda m: m.group(0)[0] + "*" * (len(m.group(0)) - 1), text)
    text = text.replace("{", "(").replace("}", ")").replace("\\", "/")
    return tr_upper(text) if lang == "tr" else text.upper()


def write_ass(words, hook, credit, dur, path, cap_y, hook_y, lang="tr", credit_y=None):
    # credit_y: under the webcam, on a dark label and after the hook (at the bottom it lands on the game's own texts)
    place = "3,10,0,8,60,60," + str(credit_y) if credit_y else "1,4,2,2,60,60,90"
    lines = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,Anton,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,0,0,0,0,100,100,0,0,3,14,0,8,60,60,{hook_y},1
Style: Cap,Anton,100,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,1,9,3,8,50,50,{cap_y},1
Style: Credit,Anton,50,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,0,0,{place},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text""",
             f"Dialogue: 0,{_t(0)},{_t(min(dur, 4.5))},Hook,,0,0,0,,{_clean(hook, lang)}",
             f"Dialogue: 0,{_t(min(dur, 4.5) if credit_y else 0)},{_t(dur)},Credit,,0,0,0,,{_clean(credit, lang)}"]

    def flush(chunk):
        after = words.index(chunk[-1]) + 1
        stop = words[after][0] if lang != "tr" and after < len(words) else 1e9  # two captions never overlap
        for k, cw in enumerate(chunk):  # the word being spoken in yellow
            parts = [("{\\c&H00D2FF&}" + _clean(c[2], lang) + "{\\c&HFFFFFF&}") if j == k else _clean(c[2], lang)
                     for j, c in enumerate(chunk)]
            end = chunk[k + 1][0] if k + 1 < len(chunk) else min(chunk[-1][1] + 0.15, stop)
            lines.append(f"Dialogue: 0,{_t(cw[0])},{_t(end)},Cap,,0,0,0,,{' '.join(parts)}")

    chunk = []
    for w in words + [None]:
        # English channel: a pause ends the caption, so old words never hang on screen
        if lang != "tr" and w is not None and chunk and w[0] - chunk[-1][1] > 0.7:
            flush(chunk)
            chunk = []
        if w is not None:
            chunk.append(w)
        if chunk and (w is None or len(chunk) == 3 or w[2].endswith((".", "?", "!"))):
            flush(chunk)
            chunk = []
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def tighten(src: Path, out: Path, words, drop_db: float = 18.0, min_gap: float = 2.0):
    """Cuts long quiet stretches (no words, far below the clip's loud parts). Returns (video, moved words)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, np.int16).astype(np.float32)
    n = len(a) // 2000  # quarter seconds
    if n < 20:
        return src, words
    db = 20 * np.log10(np.sqrt((a[:n * 2000].reshape(n, 2000) ** 2).mean(1)) + 1)
    keep = db > np.percentile(db, 90) - drop_db
    for w0, w1, _ in words:
        keep[max(int(w0 * 4), 0):int(w1 * 4) + 1] = True
    on = np.flatnonzero(keep)
    if len(on) == 0:
        return src, words
    spans, total = [], n / 4
    for k in on:
        t0, t1 = max(k / 4 - 0.6, 0), min(k / 4 + 0.25 + 0.8, total)
        if spans and t0 - spans[-1][1] < min_gap - 1.4:
            spans[-1][1] = t1
        else:
            spans.append([t0, t1])
    length = sum(b - a_ for a_, b in spans)
    if length > total - 2 or length < 10:  # nothing worth cutting, or too little would be left
        return src, words
    vf = "".join(f"[0:v]trim={a_:.2f}:{b:.2f},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a_:.2f}:{b:.2f},asetpts=PTS-STARTPTS[a{i}];"
                 for i, (a_, b) in enumerate(spans))
    vf += "".join(f"[v{i}][a{i}]" for i in range(len(spans))) + f"concat=n={len(spans)}:v=1:a=1[v][a]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter_complex", vf, "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", str(out)], check=True)
    moved, before = [], 0.0
    for a_, b in spans:
        moved += [(w0 - a_ + before, w1 - a_ + before, t) for w0, w1, t in words if a_ <= w0 < b]
        before += b - a_
    return out, moved


def render(src: Path, out: Path, words, hook: str, streamer: str, cam_box=None, lang: str = "tr") -> Path:
    dur = duration(src)
    whole = cam_box == "whole"  # a video call or a page: nothing is cut off
    cam = None if whole else known_cam(src, dur, cam_box) if cam_box else find_facecam(src, dur)
    ass = out.with_suffix(".ass")
    fonts = out.parent / "fonts"  # relative: Windows drive colons break the ass filter
    if not fonts.exists():
        import shutil
        shutil.copytree(FONTS, fonts)
    if cam:
        x, y, w, h = cam
        # the game part is cut from the middle, but moved so the webcam box is not in it twice
        W = cv2.VideoCapture(str(src)).get(cv2.CAP_PROP_FRAME_WIDTH) or 1920
        l, r = x / W, (x + w) / W
        gx = "(iw-1080)/2"
        if l > 0.5:
            gx = f"max(0,min((iw-1080)/2,{l:.4f}*iw-1080))"
        elif r < 0.5:
            gx = f"min(iw-1080,max((iw-1080)/2,{r:.4f}*iw))"
        # a row of several people (wide strip) keeps its shape: filling 1080x700 would cut off the outer ones
        top = max(int(1080 * h / w) // 2 * 2, 200) if w > 2.2 * h else 700
        vf = (f"[0:v]split[a][b];[a]crop={w}:{h}:{x}:{y},scale=1080:{top}:force_original_aspect_ratio=increase,crop=1080:{top}[cam];"
              f"[b]scale=1080:{1920 - top}:force_original_aspect_ratio=increase,crop=1080:{1920 - top}:'{gx}':0[game];[cam][game]vstack[v]")
        write_ass(words, hook, f"KICK: {streamer}", dur, ass, cap_y=1380, hook_y=top - 100 if top == 700 else top + 25,
                  lang=lang, credit_y=top + 25)
    elif whole:
        vf = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              "boxblur=30:3,eq=brightness=-0.3[bg];[b]scale=1080:-2[all];[bg][all]overlay=0:(H-h)/2[v]")
        write_ass(words, hook, f"KICK: {streamer}", dur, ass, cap_y=1330, hook_y=430, lang=lang)
    else:
        vf = ("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
              "boxblur=30:3,eq=brightness=-0.3[bg];[b]scale=1080:1300:force_original_aspect_ratio=increase,crop=1080:1300[game];[bg][game]overlay=0:300[v]")
        write_ass(words, hook, f"KICK: {streamer}", dur, ass, cap_y=1350, hook_y=150, lang=lang)
    vf += f";[v]ass={ass.name}:fontsdir=fonts[out]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src.resolve()), "-filter_complex", vf, "-map", "[out]",
                    "-map", "0:a", *([] if lang == "tr" else ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000"]),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac",
                    "-b:a", "160k", "-r", "30", out.name], check=True, cwd=out.parent)
    return out


def look(src: Path, n_frames: int = 4) -> dict:
    """What the picture of a clip looks like, before spending time on it: how much of it is black and how
    much is frozen (no motion), plus a few small JPEG frames for the vision check."""
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or int(duration(src) * fps)
    step = max(int(round(fps)), 1)
    picks = {int((k + 0.5) * total / n_frames) // step for k in range(n_frames)}
    smalls, keep = [], []
    for i, f in enumerate(range(0, total, step)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, f)
        ok, frame = cap.read()
        if not ok:
            break
        smalls.append(cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2GRAY).astype(np.float32))
        if i in picks:
            h, w = frame.shape[:2]
            img = cv2.resize(frame, (640, int(640 * h / w)))
            keep.append(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes())
    cap.release()
    if len(smalls) < 3:
        return {"black": 1.0, "frozen": 1.0, "frames": keep}
    black = sum(s.mean() < 18 for s in smalls) / len(smalls)
    moves = [float(np.abs(a - b).mean()) for a, b in zip(smalls, smalls[1:])]
    frozen = sum(m < 1.0 for m in moves) / len(moves)
    return {"black": round(float(black), 2), "frozen": round(frozen, 2), "frames": keep}
