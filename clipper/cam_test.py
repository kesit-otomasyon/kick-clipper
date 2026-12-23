"""Temporary check of cam.layout with real pictures (branch only, not merged)."""
import time
from pathlib import Path

import cv2
import yaml

from . import cam, kick
from .llm import LLM

cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
llm = LLM(cfg)


def show(name, frs):
    try:
        t = time.time()
        r = cam.layout(llm, frs)
        msg = f"{name}: {r[0]} {cam.where(r[1])} {r[1] or ''} ({time.time() - t:.0f} sn)"
    except Exception as e:
        msg = f"{name}: HATA {type(e).__name__}: {e}"
    print(f"::notice title=kamera::{msg}", flush=True)


for n in ("02", "03", "01"):
    im = cv2.imread(f"clipper/kamera_test_{n}.jpg")
    show(f"video {n}", [im[i * 720:(i + 1) * 720] for i in range(6)])
for who in cfg["streamers"]:
    info = kick.live_info(who)
    if not info:
        print(f"::notice title=kamera::{who}: yayinda degil")
        continue
    cap, frs = cv2.VideoCapture(kick.best_variant(info["playback_url"])), []
    for k in range(6 * 60):
        ok, f = cap.read()
        if ok and k % 60 == 0:
            frs.append(f)
    show(f"canli {who}", frs)