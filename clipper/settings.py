"""Two channels, one system: `streamers` (Turkish clip channel) and the `abroad` section (English channel)."""


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
    return out


def groups(cfg: dict) -> list[dict]:
    """The full settings of each channel that is switched on; every one has its own streamers and `lang`."""
    out = [{**cfg, "lang": "tr"}]
    ab = cfg.get("abroad") or {}
    if ab.get("enabled"):
        out.append(_merge(cfg, ab))
    return out


def for_streamer(cfg: dict, who: str) -> dict:
    ab = cfg.get("abroad") or {}
    if who in ab.get("streamers", []):
        return _merge(cfg, ab)
    return {**cfg, "lang": "tr"}


def all_streamers(cfg: dict) -> list[str]:
    return [w for g in groups(cfg) for w in g["streamers"]]


def texts(who: str, category: str, lang: str) -> tuple[str, str]:
    """(fallback title, start of the description)."""
    if lang == "tr":
        return (f"{who} yayınından #shorts",
                f"{who} canlı yayınından bir an ({category}).\nYayıncı: https://kick.com/{who}\n\n#{who} #kick #shorts\n\n")
    return (f"{who} on stream #shorts",
            f"A moment from {who}'s live stream ({category}).\nWatch {who} live: https://kick.com/{who}\n\n"
            f"#{who} #kick #shorts\n\n")
