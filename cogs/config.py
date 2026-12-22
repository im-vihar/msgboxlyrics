import json, math, os

PROVIDER_IDS = ["lrc.red", "betterlyrics", "unison", "binimum", "lrclib", "megalobiz", "kugou", "lyrics.ovh"]
PROVIDER_LABELS = {
    "lrc.red": "lrc.red",
    "betterlyrics": "BetterLyrics",
    "unison": "Unison",
    "binimum": "Binimum",
    "lrclib": "LRCLIB",
    "megalobiz": "Megalobiz",
    "kugou": "KuGou",
    "lyrics.ovh": "lyrics.ovh",
}
DEFAULT_PROVIDER_ORDER = ["lrc.red", "betterlyrics", "unison", "binimum",
                          "lrclib", "megalobiz", "kugou", "lyrics.ovh"]

def _normalize_provider_order(order):
    if not isinstance(order, (list, tuple)):
        order = []
    out = []
    for name in order:
        if name in PROVIDER_IDS and name not in out:
            out.append(name)
    for name in PROVIDER_IDS:
        if name not in out:
            out.append(name)
    return out

def _normalize_provider_enabled(enabled):
    if not isinstance(enabled, dict):
        enabled = {}
    return {name: bool(enabled.get(name, True)) for name in PROVIDER_IDS}

def _provider_signature(cfg):
    cfg = cfg or {}
    order = _normalize_provider_order(cfg.get("provider_order"))
    enabled = _normalize_provider_enabled(cfg.get("provider_enabled"))
    return tuple(name for name in order if enabled.get(name, True))

def _finite_float(value, fallback):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return fallback
    return value if math.isfinite(value) else fallback

def _normalize_position(value):
    if isinstance(value, dict):
        x, y = value.get("x"), value.get("y")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        x, y = value
    else:
        return None
    if isinstance(x, bool) or isinstance(y, bool):
        return None
    try:
        fx, fy = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return {"x": int(round(fx)), "y": int(round(fy))}

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")
CONFIG_PATH = _CONFIG_PATH

def load_config():
    defaults = {"mode": "phrase", "display": "msgbox", "offset_seconds": 0.0,
                "skip_short_seconds": 0.35, "fallback_plain": True, "click_ok_stops": True,
                "always_on_top": True, "all_lowercase": False, "continuous": False, "song_in_title": False, "window_title": "msgboxlyrics",
                "msgbox_position": None,
                "provider_order": list(DEFAULT_PROVIDER_ORDER),
                "provider_enabled": {name: True for name in PROVIDER_IDS}}
    try:
        with open(_CONFIG_PATH, encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            for key in defaults:
                if key in loaded:
                    defaults[key] = loaded[key]
    except Exception:
        pass
    if defaults.get("mode") not in ("phrase", "line"):
        defaults["mode"] = "phrase"
    if defaults.get("display") not in ("msgbox", "print"):
        defaults["display"] = "msgbox"
    defaults["offset_seconds"] = _finite_float(defaults.get("offset_seconds"), 0.0)
    skip_short = _finite_float(defaults.get("skip_short_seconds"), 0.35)
    defaults["skip_short_seconds"] = skip_short if skip_short >= 0 else 0.35
    for key in ("fallback_plain", "click_ok_stops", "always_on_top", "all_lowercase", "continuous", "song_in_title"):
        defaults[key] = bool(defaults.get(key))
    defaults["window_title"] = str(defaults.get("window_title") or "msgboxlyrics").strip() or "msgboxlyrics"
    defaults["msgbox_position"] = _normalize_position(defaults.get("msgbox_position"))
    defaults["provider_order"] = _normalize_provider_order(defaults.get("provider_order"))
    defaults["provider_enabled"] = _normalize_provider_enabled(defaults.get("provider_enabled"))
    return defaults

def _save_config(cfg):
    try:
        with open(_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
            f.write("\n")
        return True
    except Exception:
        return False

save_config = _save_config
