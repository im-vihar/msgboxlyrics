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
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read())

def lyrics_status(title, artist, album, duration):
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
        with urllib.request.urlopen(req, timeout=6) as r:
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
        if lyric and left < 0.35:
            # already almost over / behind: skip, don't flash missed lyrics
            last_shown = lyric
            time.sleep(max(left, 0.05))
            continue
        if lyric and lyric != last_shown:
            last_shown = lyric
            print(lyric)
            if show_msgbox(lyric, left):
                print("stopped")
                return
        elif not lyric:
            time.sleep(min(max(left, 0.2), 2))
        # song ended / changed handled by next loop key check

if __name__ == "__main__":
    main()
