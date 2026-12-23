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


for p in sorted(Path("clipper").glob("kamera_test_canli_*.jpg")):
    im = cv2.imread(str(p))
    show(p.stem[12:], [im[i * 720:(i + 1) * 720] for i in range(6)])