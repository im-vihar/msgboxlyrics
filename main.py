import asyncio, sys, json, urllib.request, urllib.parse, urllib.error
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
            return f"lyrics: error {e.code}"
        # exact signature missed (album/duration mismatch), fall back to search
        try:
            results = _lrclib("search", {"track_name": title, "artist_name": artist})
        except Exception as e2:
            return f"lyrics: error {e2}"
        if not results:
            return "lyrics: not found (404)"
        data = min(results, key=lambda r: abs((r.get("duration") or 0) - duration))
    except Exception as e:
        return f"lyrics: error {e}"
    if data.get("instrumental"):
        return "lyrics: instrumental"
    if data.get("syncedLyrics"):
        return "lyrics: synced found"
    if data.get("plainLyrics"):
        return "lyrics: plain found, no sync"
    return "lyrics: record found, no lyrics"

def main():
    if sys.platform != "win32":
        print("windows only for now")
        return
    result = asyncio.run(windows_now_playing())
    if not result:
        print("nothing playing")
        return
    title, artist, album, pos, end = result
    name = f"{title} - {artist}" if artist else title
    print(f"{name} [{fmt(pos)} / {fmt(end)}]")
    print(lyrics_status(title, artist, album, end))

if __name__ == "__main__":
    main()
