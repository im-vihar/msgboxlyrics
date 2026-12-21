import asyncio, sys, os, json, re, time, ctypes, threading, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

def load_config():
    defaults = {"mode":"phrase","display":"msgbox","offset_seconds":0.0,
                "skip_short_seconds":0.35,"fallback_plain":True,"click_ok_stops":True,
                "overlay_alpha":0.88,"overlay_font_size":20,"overlay_position":"bottom"}
    try:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
        with open(path, encoding="utf-8") as f:
            defaults.update(json.load(f))
    except Exception:
        pass
    return defaults

async def windows_now_playing():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    session = manager.get_current_session()
    if not session:
        return None
    props = await session.try_get_media_properties_async()
    timeline = session.get_timeline_properties()
    pos = timeline.position.total_seconds() if timeline else 0
    # Windows only updates position occasionally; extrapolate from last_updated_time while playing
    try:
        playback = session.get_playback_info()
        playing = playback and playback.playback_status == 4  # Playing
        if playing and timeline and timeline.last_updated_time:
            elapsed = (datetime.now(timezone.utc) - timeline.last_updated_time).total_seconds()
            if 0 <= elapsed < 3600:
                pos += elapsed
    except Exception:
        pass
    end = timeline.end_time.total_seconds() if timeline else 0
    if end:
        pos = min(pos, end)
    return props.title, props.artist, getattr(props, "album_title", "") or "", pos, end

def fmt(s):
    s = int(s)
    return f"{s//60}:{s%60:02d}"

def _lrclib(path, params):
    req = urllib.request.Request(
        f"https://lrclib.net/api/{path}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": "msgboxlyrics (https://github.com/im-vihar/msgboxlyrics)"},
    )
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())

_lyrics_cache = {}
def lyrics_status(title, artist, album, duration):
    key = (title.lower(), artist.lower())
    if key in _lyrics_cache:
        return _lyrics_cache[key]
    result = _lyrics_status_uncached(title, artist, album, duration)
    _lyrics_cache[key] = result
    return result

def _lyrics_status_uncached(title, artist, album, duration):
    try:
        results = _lrclib("search", {"track_name": title, "artist_name": artist})
    except Exception as e:
        results = []
    data = None
    if results:
        # prefer word sync, then synced, closest duration
        def score(r):
            return (0 if r.get("hasWordSync") else 1 if r.get("syncedLyrics") else 2,
                    abs((r.get("duration") or 0) - duration))
        data = min(results, key=score)
        if abs((data.get("duration") or 0) - duration) > 15 and not data.get("syncedLyrics"):
            data = None
    if not data:
        fallback = _plain_fallback(title, artist, duration)
        if fallback:
            return "lyrics: lyrics.ovh plain, timing estimated", fallback
        return "lyrics: not found", None
    if data.get("instrumental"):
        return "lyrics: instrumental", None
    if data.get("lyricsfile") and data.get("hasWordSync"):
        return "lyrics: word synced found", data["lyricsfile"]
    if data.get("syncedLyrics"):
        return "lyrics: synced found", data["syncedLyrics"]
    if data.get("plainLyrics"):
        lines = [l.strip() for l in data["plainLyrics"].splitlines() if l.strip()]
        if lines and duration:
            step = duration / len(lines)
            synced = "\n".join(f"[{int(i*step)//60:02d}:{i*step%60:05.2f}] {l}" for i, l in enumerate(lines))
            return "lyrics: plain only, timing estimated", synced
    fallback = _plain_fallback(title, artist, duration)
    if fallback:
        return "lyrics: lyrics.ovh plain, timing estimated", fallback
    return "lyrics: record found, no lyrics", None

def _plain_fallback(title, artist, duration):
    # lyrics.ovh: plain only, no timestamps. Spread lines evenly as last resort.
    url = "https://api.lyrics.ovh/v1/" + urllib.parse.quote(artist) + "/" + urllib.parse.quote(title)
    req = urllib.request.Request(url, headers={"User-Agent": "msgboxlyrics"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            text = json.loads(r.read()).get("lyrics", "")
    except Exception:
        return None
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if not lines or not duration:
        return None
    step = duration / len(lines)
    return "\n".join(f"[{int(i*step)//60:02d}:{i*step%60:05.2f}] {l}" for i, l in enumerate(lines))

_parse_cache = {}
def current_lyric(synced, pos):
    lines = _parse_cache.get(("line", synced))
    if lines is None:
        lines = []
        for m in re.finditer(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)", synced):
            t = int(m.group(1)) * 60 + float(m.group(2))
            lines.append((t, m.group(3).strip()))
        lines.sort()
        _parse_cache[("line", synced)] = lines
    for i, (t, text) in enumerate(lines):
        nxt = lines[i+1][0] if i+1 < len(lines) else None
        if t <= pos and (nxt is None or pos < nxt):
            return text, (nxt - pos if nxt else 3)
    return "", (lines[0][0] - pos if lines else 3)

def _yaml_words(lyricsfile):
    # minimal parse, no yaml dep: words are "- text: 'x '" + "start_ms: N"
    words = []
    pending = None
    in_words = False
    for line in lyricsfile.splitlines():
        stripped = line.strip()
        if stripped == "words:":
            in_words = True
            continue
        if in_words and line.startswith("  - text:"):
            raw = stripped[len("- text:"):].strip()
            if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
                raw = raw[1:-1].replace("''", "'")
            elif len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
                raw = raw[1:-1]
            pending = raw
        elif in_words and stripped.startswith("start_ms:") and pending is not None:
            try:
                words.append((int(stripped.split(":")[1]) / 1000, pending))
            except ValueError:
                pass
            pending = None
        elif line.startswith("- text:"):
            in_words = False
            pending = None
            if words:
                words.append((None, None))
    return words

def current_phrase(lyricsfile, pos):
    phrases = _parse_cache.get(("phrase", lyricsfile))
    if phrases is not None:
        for i, (t, phrase) in enumerate(phrases):
            nxt = phrases[i+1][0] if i+1 < len(phrases) else None
            if t <= pos and (nxt is None or pos < nxt):
                return phrase, (nxt - pos if nxt else 3)
        return "", (phrases[0][0] - pos if phrases else 3)
    words = _yaml_words(lyricsfile)
    if not words:
        return "", 3
    phrases = []
    start, text, prev_t = None, "", None
    for t, w in words:
        if t is None:
            if text.strip():
                phrases.append((start, text.strip()))
            start, text, prev_t = None, "", None
            continue
        if text and (t - prev_t > 0.9 or text.rstrip().endswith((",", ";"))):
            phrases.append((start, text.strip()))
            start, text = t, ""
        if start is None:
            start = t
        text += w
        prev_t = t
    if text.strip():
        phrases.append((start, text.strip()))
    _parse_cache[("phrase", lyricsfile)] = phrases
    for i, (t, phrase) in enumerate(phrases):
        nxt = phrases[i+1][0] if i+1 < len(phrases) else None
        if t <= pos and (nxt is None or pos < nxt):
            return phrase, (nxt - pos if nxt else 3)
    return "", (phrases[0][0] - pos if phrases else 3)

def show_msgbox(text, seconds):
    # returns True if user clicked OK manually before auto-close
    def close():
        time.sleep(max(0.1, seconds))
        hwnd = ctypes.windll.user32.FindWindowW(None, "msgboxlyrics")
        if hwnd:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    deadline = time.time() + max(0.1, seconds)
    threading.Thread(target=close, daemon=True).start()
    ctypes.windll.user32.MessageBoxW(0, text, "msgboxlyrics", 0)
    return time.time() < deadline - 0.15

def run_lyrics(cfg, stop_event, log=print):
    if sys.platform != "win32":
        log("windows only for now")
        return
    cached_key = None
    status = synced = None
    last_shown = None
    while not stop_event.is_set():
      try:
        try:
            result = asyncio.run(windows_now_playing())
        except Exception as e:
            log(f"now playing error: {e}")
            stop_event.wait(2)
            continue
        if not result:
            log("nothing playing")
            stop_event.wait(2)
            continue
        title, artist, album, pos, end = result
        pos = max(0, pos + float(cfg.get("offset_seconds", 0)))
        key = (title, artist, int(end))
        if key != cached_key:
            cached_key = key
            last_shown = None
            name = f"{title} - {artist}" if artist else title
            log(f"{name} [{fmt(pos)} / {fmt(end)}]")
            try:
                status, synced = lyrics_status(title, artist, album, end)
            except Exception as e:
                status, synced = f"lyrics error: {e}", None
            log(status)
        if not synced:
            stop_event.wait(2)
            continue
        use_phrase = "word" in status and cfg.get("mode") == "phrase"
        lyric, left = current_phrase(synced, pos) if use_phrase else current_lyric(synced, pos) if "word" not in status else current_phrase(synced, pos)
        if cfg.get("mode") == "line" and "word" in status:
            lyric, left = current_phrase(synced, pos)  # word data has no line fallback yet
        if lyric and left < float(cfg.get("skip_short_seconds", 0.35)):
            # already almost over / behind: skip, don't flash missed lyrics
            last_shown = lyric
            time.sleep(max(left, 0.05))
            continue
        if lyric and lyric != last_shown:
            last_shown = lyric
            log(lyric)
            # no hanging old lyric in instrumental gaps: cap display time
            words = max(1, len(lyric.split()))
            cap = max(1.2, min(6.0, 0.45 * words + 0.8))
            left = min(left, cap)
            if cfg.get("display") == "print":
                stop_event.wait(max(left, 0.05))
            elif show_msgbox(lyric, left) and cfg.get("click_ok_stops", True) and not stop_event.is_set():
                log("stopped")
                stop_event.set()
                return
        elif not lyric:
            last_shown = None
            stop_event.wait(min(max(left, 0.2), 2))
        else:
            # same lyric, gap after cap / already shown: wait, no box
            stop_event.wait(0.2)
        # song ended / changed handled by next loop key check
      except Exception as e:
        log(f"error: {e}")
        stop_event.wait(1)



import customtkinter as ctk

def ui_main():
    cfg = load_config()
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    root = ctk.CTk()
    root.title("msgboxlyrics")
    root.resizable(False, False)
    frame = ctk.CTkFrame(root, fg_color="transparent")
    frame.pack(padx=24, pady=20, fill="both", expand=True)
    ctk.CTkLabel(frame, text="msgboxlyrics", font=("Segoe UI", 22, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 16))
    vars_ = {}
    row = 1
    def section(text):
        nonlocal row
        ctk.CTkLabel(frame, text=text, font=("Segoe UI", 11, "bold"), text_color="#a8a29e").grid(row=row, column=0, columnspan=2, sticky="w", pady=(14, 6))
        row += 1
    def add(label, widget, hint=""):
        nonlocal row
        ctk.CTkLabel(frame, text=label).grid(row=row, column=0, sticky="w", pady=6, padx=(0, 16))
        widget.grid(row=row, column=1, sticky="ew", pady=6)
        row += 1
        if hint:
            ctk.CTkLabel(frame, text=hint, font=("Segoe UI", 9), text_color="#78716c").grid(row=row, column=1, sticky="w", pady=(0, 4))
            row += 1
    frame.columnconfigure(1, minsize=220)
    section("lyrics")
    vars_["mode"] = ctk.StringVar(value=cfg["mode"])
    add("lyric mode", ctk.CTkOptionMenu(frame, variable=vars_["mode"], values=["phrase", "line"]), "phrase splits at commas/pauses, word-sync only")
    section("display")
    vars_["display"] = ctk.StringVar(value=cfg["display"] if cfg["display"] in ("msgbox", "print") else "msgbox")
    add("display", ctk.CTkOptionMenu(frame, variable=vars_["display"], values=["msgbox", "print"]))
    for key, label, hint in [("offset_seconds", "offset seconds", "+ shows lyrics later, - earlier"),
                             ("skip_short_seconds", "skip if less than (s)", "avoids flashing missed lyrics")]:
        vars_[key] = ctk.StringVar(value=str(cfg[key]))
        add(label, ctk.CTkEntry(frame, textvariable=vars_[key]), hint)
    section("behaviour")
    for key, label in [("fallback_plain", "plain lyrics fallback (estimated)"),
                       ("click_ok_stops", "clicking OK stops")]:
        vars_[key] = ctk.BooleanVar(value=bool(cfg[key]))
        add(label, ctk.CTkSwitch(frame, text="", variable=vars_[key]))
    status = ctk.CTkLabel(frame, text="", text_color="#a8a29e")
    status.grid(row=row+1, column=0, columnspan=2, pady=(10, 0), sticky="w")
    def collect():
        out = dict(cfg)
        out["mode"] = vars_["mode"].get()
        out["display"] = vars_["display"].get()
        try:
            out["offset_seconds"] = float(vars_["offset_seconds"].get())
            out["skip_short_seconds"] = float(vars_["skip_short_seconds"].get())
        except ValueError:
            status.configure(text="numbers only in number fields")
            return None
        out["fallback_plain"] = bool(vars_["fallback_plain"].get())
        out["click_ok_stops"] = bool(vars_["click_ok_stops"].get())
        return out
    state = {"thread": None, "stop": None}
    def log(msg):
        root.after(0, lambda: status.configure(text=str(msg)[:80]))
    def on_start():
        if state["thread"] and state["thread"].is_alive():
            return
        out = collect()
        if out is None:
            return
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(out, f, indent=2)
        except Exception:
            pass
        state["stop"] = threading.Event()
        state["thread"] = threading.Thread(target=run_lyrics, args=(out, state["stop"], log), daemon=True)
        state["thread"].start()
        status.configure(text="running")
    def on_stop():
        if state["stop"]:
            state["stop"].set()
        try:
            hwnd = ctypes.windll.user32.FindWindowW(None, "msgboxlyrics")
            if hwnd:
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
        except Exception:
            pass
        status.configure(text="stopped")
    ctk.CTkButton(frame, text="start", command=on_start, height=38).grid(row=row, column=0, sticky="ew", pady=(16, 0), padx=(0, 6))
    ctk.CTkButton(frame, text="stop", command=on_stop, height=38, fg_color="#292524", hover_color="#44403c").grid(row=row, column=1, sticky="ew", pady=(16, 0))
    root.mainloop()

if __name__ == "__main__":
    ui_main()
