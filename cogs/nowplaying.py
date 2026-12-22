import asyncio, re, shutil, subprocess, sys, threading, time
import urllib.parse, urllib.request
from datetime import datetime, timezone

async def windows_now_playing():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    session = manager.get_current_session()
    if not session:
        return None
    props = await session.try_get_media_properties_async()
    if not props or not getattr(props, "title", None):
        return None
    title = props.title or ""
    artist = getattr(props, "artist", "") or ""
    album = getattr(props, "album_title", "") or ""
    timeline = session.get_timeline_properties()
    pos = 0.0
    end = 0.0
    if timeline is not None:
        try:
            if timeline.position is not None:
                pos = timeline.position.total_seconds()
        except Exception:
            pos = 0.0
        try:
            if timeline.end_time is not None:
                end = timeline.end_time.total_seconds()
        except Exception:
            end = 0.0
    # Windows only updates position occasionally; extrapolate from last_updated_time while playing.
    try:
        playback = session.get_playback_info()
        playing = False
        if playback is not None:
            pb = playback.playback_status
            try:
                playing = int(pb) == 4  # Playing
            except Exception:
                playing = "playing" in str(pb).lower()
        if playing and timeline is not None:
            last = getattr(timeline, "last_updated_time", None)
            if last is not None:
                now_utc = datetime.now(timezone.utc)
                elapsed = None
                if last.tzinfo is not None:
                    elapsed = (now_utc - last.astimezone(timezone.utc)).total_seconds()
                else:
                    # winrt normally returns UTC datetimes, but tolerate naive local values too
                    for tz in (timezone.utc, datetime.now().astimezone().tzinfo):
                        candidate = (now_utc - last.replace(tzinfo=tz)).total_seconds()
                        if -2.0 <= candidate < 3600.0:
                            elapsed = candidate
                            break
                if elapsed is not None and -2.0 <= elapsed < 3600.0:
                    pos += max(0.0, elapsed)
    except Exception:
        pass
    pos = max(0.0, pos)
    if end and end > 0:
        pos = min(pos, end)

    thumb = None
    _tk = (title, artist, album, int(end))
    if getattr(windows_now_playing, "_thumb_key", None) == _tk:
        return title, artist, album, pos, end, getattr(windows_now_playing, "_thumb", None)
    try:
        ref = getattr(props, "thumbnail", None)
        if ref:
            stream = await ref.open_read_async()
            if stream is not None and stream.size:
                from winrt.windows.storage.streams import DataReader
                reader = DataReader(stream)
                await reader.load_async(stream.size)
                buf = reader.read_buffer(stream.size)
                try:
                    thumb = bytes(buf)
                except Exception:
                    thumb = bytes(memoryview(buf))
                if not thumb:
                    thumb = None
    except Exception:
        thumb = None
    windows_now_playing._thumb_key = _tk
    windows_now_playing._thumb = thumb
    return title, artist, album, pos, end, thumb

def _parse_micros(value):
    try:
        v = float(str(value).strip() or 0)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, v / 1000000.0)

_LINUX_ART_CACHE = {}
_LINUX_ART_LOCK = threading.Lock()
_LINUX_ART_MAX_BYTES = 4 * 1024 * 1024
_LINUX_ART_CACHE_MAX = 16
_LINUX_ART_FAILURE_TTL = 30.0

def _fetch_linux_art(url):
    url = str(url or "").strip()
    if not url:
        return None
    now = time.time()
    with _LINUX_ART_LOCK:
        entry = _LINUX_ART_CACHE.get(url)
        if entry is not None:
            cached_at, cached = entry
            if cached is not None or now - cached_at < _LINUX_ART_FAILURE_TTL:
                return cached
    data = None
    try:
        scheme = urllib.parse.urlparse(url).scheme.lower()
        if scheme in ("http", "https", "file"):
            headers = {"User-Agent": "msgboxlyrics"} if scheme in ("http", "https") else None
            req = urllib.request.Request(url, headers=headers) if headers else url
            with urllib.request.urlopen(req, timeout=2.0) as response:
                data = response.read(_LINUX_ART_MAX_BYTES + 1)
            if not data or len(data) > _LINUX_ART_MAX_BYTES:
                data = None
            else:
                data = bytes(data)
    except Exception:
        data = None
    with _LINUX_ART_LOCK:
        if url not in _LINUX_ART_CACHE and len(_LINUX_ART_CACHE) >= _LINUX_ART_CACHE_MAX:
            _LINUX_ART_CACHE.pop(next(iter(_LINUX_ART_CACHE)))
        _LINUX_ART_CACHE[url] = (now, data)
    return data

_PLAYERCTL_SEP = "\x1f"
_PLAYERCTL_FORMAT = _PLAYERCTL_SEP.join([
    "{{status}}", "{{title}}", "{{artist}}",
    "{{album}}", "{{position}}", "{{mpris:length}}",
    "{{mpris:artUrl}}",
])

def _playerctl_now_playing():
    exe = shutil.which("playerctl")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "metadata", "--format", _PLAYERCTL_FORMAT],
            capture_output=True, text=True, timeout=2,
        )
    except Exception:
        return None
    if proc.returncode != 0:
        return None
    out = (proc.stdout or "").rstrip("\r\n")
    if not out:
        return None
    parts = out.split(_PLAYERCTL_SEP)
    if len(parts) < 6:
        return None
    status, title, artist, album, pos, length = parts[:6]
    art_url = parts[6] if len(parts) > 6 else ""
    if status.strip().lower() == "stopped":
        return None
    title = title.strip()
    if not title:
        return None
    end = _parse_micros(length)
    pos_s = _parse_micros(pos)
    if end > 0:
        pos_s = min(pos_s, end)
    thumb = _fetch_linux_art(art_url) if art_url.strip() else None
    return title, artist.strip(), album.strip(), pos_s, end, thumb

_GV_STRING = r"'((?:[^'\\]|\\.)*)'"

def _gv_unescape(s):
    def repl(m):
        ch = m.group(1)
        return {"n": "\n", "t": "\t", "r": "\r"}.get(ch, ch)
    return re.sub(r"\\(.)", repl, s)

def _gv_number(inner):
    nums = re.findall(r"-?[0-9]+(?:\.[0-9]+)?", inner or "")
    if not nums:
        return 0.0
    try:
        return float(nums[-1])
    except ValueError:
        return 0.0

def _gv_string_prop(text, key):
    pattern = r"'" + re.escape(key) + r"':\s*<\s*" + _GV_STRING + r"\s*>"
    m = re.search(pattern, text, re.S)
    if not m:
        return None
    return _gv_unescape(m.group(1))

def _gv_number_prop(text, key):
    pattern = r"'" + re.escape(key) + r"':\s*<([^>]*)>"
    m = re.search(pattern, text, re.S)
    if not m:
        return 0.0
    return _gv_number(m.group(1))

def _gdbus_playback_status(text):
    return (_gv_string_prop(text, "PlaybackStatus") or "").strip().lower()

def _mpris_from_gdbus(text):
    title = (_gv_string_prop(text, "xesam:title") or "").strip()
    if not title:
        return None
    artist = ""
    arr_m = re.search(r"'xesam:artist':\s*<\s*\[(.*?)\]\s*>", text, re.S)
    if arr_m:
        artists = [_gv_unescape(x) for x in re.findall(_GV_STRING, arr_m.group(1), re.S)]
        artist = ", ".join(a for a in artists if a)
    else:
        artist = _gv_string_prop(text, "xesam:artist") or ""
    album = _gv_string_prop(text, "xesam:album") or ""
    end = max(0.0, _gv_number_prop(text, "mpris:length") / 1000000.0)
    pos = max(0.0, _gv_number_prop(text, "Position") / 1000000.0)
    if end > 0:
        pos = min(pos, end)
    art_url = (_gv_string_prop(text, "mpris:artUrl") or "").strip()
    thumb = _fetch_linux_art(art_url) if art_url else None
    return title, artist.strip(), album.strip(), pos, end, thumb

def _gdbus_mpris_now_playing():
    exe = shutil.which("gdbus")
    if not exe:
        return None
    try:
        names_proc = subprocess.run(
            [exe, "call", "--session", "--dest", "org.freedesktop.DBus",
             "--object-path", "/org/freedesktop/DBus",
             "--method", "org.freedesktop.DBus.ListNames"],
            capture_output=True, text=True, timeout=2,
        )
    except Exception:
        return None
    if names_proc.returncode != 0:
        return None
    names = []
    for n in re.findall(_GV_STRING, names_proc.stdout or ""):
        name = _gv_unescape(n)
        if name.startswith("org.mpris.MediaPlayer2.") and name != "org.mpris.MediaPlayer2.playerctld":
            if name not in names:
                names.append(name)
    fallback = None
    for name in names[:6]:
        try:
            proc = subprocess.run(
                [exe, "call", "--session", "--dest", name,
                 "--object-path", "/org/mpris/MediaPlayer2",
                 "--method", "org.freedesktop.DBus.Properties.GetAll",
                 "org.mpris.MediaPlayer2.Player"],
                capture_output=True, text=True, timeout=2,
            )
        except Exception:
            continue
        if proc.returncode != 0 or not proc.stdout:
            continue
        status = _gdbus_playback_status(proc.stdout)
        if status == "stopped":
            continue
        parsed = _mpris_from_gdbus(proc.stdout)
        if not parsed:
            continue
        if status == "playing":
            return parsed
        if fallback is None:
            fallback = parsed
    return fallback

def linux_now_playing():
    result = _playerctl_now_playing()
    if result:
        return result
    return _gdbus_mpris_now_playing()

async def platform_now_playing():
    if sys.platform == "win32":
        return await windows_now_playing()
    if sys.platform.startswith("linux"):
        return await asyncio.to_thread(linux_now_playing)
    return None

class _NowPlayingPoller:
    def __init__(self, on_song=None, interval=0.2):
        self.interval = interval
        self.on_song = on_song
        self._lock = threading.Lock()
        self._latest = None
        self._error = None
        self._ts = 0.0
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="nowplaying", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            try:
                self._thread.join(timeout=0.5)
            except Exception:
                pass

    def get(self):
        with self._lock:
            if self._ts == 0.0:
                return None
            return self._latest, self._error, self._ts

    def _run(self):
        loop = None
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        except Exception:
            loop = None
        try:
            while not self._stop.is_set():
                started = time.time()
                result = None
                err = None
                try:
                    if loop is not None:
                        result = loop.run_until_complete(platform_now_playing())
                    else:
                        result = asyncio.run(platform_now_playing())
                except Exception as e:
                    err = e
                ts = time.time()
                with self._lock:
                    self._latest = result
                    self._error = err
                    self._ts = ts
                if self.on_song:
                    try:
                        if result:
                            title, artist, _album, pos, end, thumb = result
                            self.on_song(title, artist, pos, end, thumb)
                        elif err is None:
                            self.on_song("", "", 0, 0, None)
                    except Exception:
                        pass
                spent = time.time() - started
                self._stop.wait(max(0.05, self.interval - spent))
        finally:
            if loop is not None:
                try:
                    loop.close()
                except Exception:
                    pass

NowPlayingPoller = _NowPlayingPoller
