import asyncio, sys, json, re, time, ctypes, threading, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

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
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())

def lyrics_status(title, artist, album, duration):
    try:
        data = _lrclib("get", {"track_name": title, "artist_name": artist,
                               "album_name": album, "duration": int(duration)})
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return f"lyrics: error {e.code}", None
        # exact signature missed (album/duration mismatch), fall back to search
        try:
            results = _lrclib("search", {"track_name": title, "artist_name": artist})
        except Exception as e2:
            return f"lyrics: error {e2}", None
        if not results:
            return "lyrics: not found (404)", None
        data = min(results, key=lambda r: abs((r.get("duration") or 0) - duration))
    except Exception as e:
        return f"lyrics: error {e}", None
    if data.get("instrumental"):
        return "lyrics: instrumental", None
    if data.get("lyricsfile") and data.get("hasWordSync"):
        return "lyrics: word synced found", data["lyricsfile"]
    if data.get("syncedLyrics"):
        return "lyrics: synced found", data["syncedLyrics"]
    if data.get("plainLyrics"):
        return "lyrics: plain found, no sync", None
    return "lyrics: record found, no lyrics", None

def current_lyric(synced, pos):
    lines = []
    for m in re.finditer(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)", synced):
        t = int(m.group(1)) * 60 + float(m.group(2))
        lines.append((t, m.group(3).strip()))
    lines.sort()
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
    words = _yaml_words(lyricsfile)
    if not words:
        return ""
    # phrase = run of words until a pause >0.6s or comma/semicolon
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
    for i, (t, phrase) in enumerate(phrases):
        nxt = phrases[i+1][0] if i+1 < len(phrases) else None
        if t <= pos and (nxt is None or pos < nxt):
            return phrase, (nxt - pos if nxt else 3)
    return "", (phrases[0][0] - pos if phrases else 3)

def show_msgbox(text, seconds):
    def close():
        time.sleep(max(0.1, seconds))
        hwnd = ctypes.windll.user32.FindWindowW(None, "msgboxlyrics")
        if hwnd:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
    threading.Thread(target=close, daemon=True).start()
    ctypes.windll.user32.MessageBoxW(0, text, "msgboxlyrics", 0)

def main():
    if sys.platform != "win32":
        print("windows only for now")
        return
    cached_key = None
    status = synced = None
    last_shown = None
    while True:
        result = asyncio.run(windows_now_playing())
        if not result:
            print("nothing playing")
            time.sleep(2)
            continue
        title, artist, album, pos, end = result
        key = (title, artist, int(end))
        if key != cached_key:
            cached_key = key
            last_shown = None
            name = f"{title} - {artist}" if artist else title
            print(f"{name} [{fmt(pos)} / {fmt(end)}]")
            status, synced = lyrics_status(title, artist, album, end)
            print(status)
        if not synced:
            time.sleep(2)
            continue
        lyric, left = current_phrase(synced, pos) if "word" in status else current_lyric(synced, pos)
        if lyric and lyric != last_shown:
            last_shown = lyric
            print(lyric)
            show_msgbox(lyric, left)
        elif not lyric:
            time.sleep(min(max(left, 0.2), 2))
        # song ended / changed handled by next loop key check

if __name__ == "__main__":
    main()
