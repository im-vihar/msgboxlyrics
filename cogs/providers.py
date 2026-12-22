import base64, difflib, json, re, unicodedata, urllib.request, urllib.parse
from .config import PROVIDER_IDS, PROVIDER_LABELS, _finite_float, _provider_signature, load_config
from .lyrics import _estimate_plain_lyrics, _parse_lrc_text, _parse_ttml

def _lrclib(path, params):
    req = urllib.request.Request(
        f"https://lrclib.net/api/{path}?{urllib.parse.urlencode(params)}",
        headers={"User-Agent": "msgboxlyrics (https://github.com/im-vihar/msgboxlyrics)"},
    )
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())

_HTTP_UA = "msgboxlyrics (https://github.com/im-vihar/msgboxlyrics)"

def _http_get(url, timeout=3.0, headers=None):
    h = {"User-Agent": _HTTP_UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def _http_json(url, timeout=3.0, headers=None):
    body = _http_get(url, timeout=timeout, headers=headers)
    return json.loads(body.decode("utf-8", "replace"))

def _norm_text(s):
    s = str(s or "")
    try:
        s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    except Exception:
        pass
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s).strip()
    return s

def _loose_match(a, b):
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return True
    if na == nb or na in nb or nb in na:
        return True
    ta, tb = set(na.split()), set(nb.split())
    if ta and tb:
        inter = ta & tb
        if inter and (inter == ta or inter == tb):
            return True
        if inter and len(inter) / max(1, min(len(ta), len(tb))) >= 0.6:
            return True
    try:
        return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.65
    except Exception:
        return False

def _duration_close(query_dur, cand_dur, tol=15.0):
    try:
        q = float(query_dur or 0)
        c = float(cand_dur or 0)
    except (TypeError, ValueError):
        return True
    if q <= 0 or c <= 0:
        return True
    return abs(q - c) <= tol

def _verify_candidate(title, artist, duration, cand_title, cand_artist, cand_duration=None, tol=15.0):
    if cand_title and not _loose_match(title, cand_title):
        return False
    if cand_artist and not _loose_match(artist, cand_artist):
        return False
    if cand_duration is not None and not _duration_close(duration, cand_duration, tol):
        return False
    return True

def _provider_lrcred(title, artist, album, duration):
    q = f"{title or ''} {artist or ''}".strip()
    url = "https://lrc.red/search.json?" + urllib.parse.urlencode({"q": q})
    data = _http_json(url)
    hits = data.get("hits") if isinstance(data, dict) else None
    if not isinstance(hits, list):
        return None
    cands = []
    for h in hits:
        if not isinstance(h, dict) or not h.get("isrc"):
            continue
        if not _verify_candidate(title, artist, duration, h.get("title"), h.get("artist"), h.get("duration")):
            continue
        cands.append(h)
    if not cands:
        return None
    def score(h):
        exact = 0 if _norm_text(h.get("title")) == _norm_text(title) else 1
        try:
            dd = abs(float(h.get("duration") or 0) - float(duration or 0))
        except (TypeError, ValueError):
            dd = 9999.0
        return (exact, dd)
    cands.sort(key=score)
    for h in cands[:3]:
        isrc = str(h.get("isrc") or "").strip()
        if not isrc:
            continue
        try:
            body = _http_get("https://lrc.red/s/" + urllib.parse.quote(isrc, safe="") + ".lrc").decode("utf-8", "replace")
        except Exception:
            continue
        parsed = _parse_lrc_text(body)
        if parsed and parsed[1]:
            return parsed[0], parsed[1], "lrc.red"
    return None

def _provider_betterlyrics(title, artist, album, duration):
    try:
        dval = str(int(round(float(duration)))) if duration else ""
    except (TypeError, ValueError):
        dval = ""
    params = {"s": title or "", "a": artist or "", "al": album or "", "d": dval}
    qs = urllib.parse.urlencode(params)
    def parse_payload(payload, label):
        if not isinstance(payload, dict):
            return None
        if any(k in payload for k in ("title", "song", "artist", "duration")):
            if not _verify_candidate(title, artist, duration, payload.get("title") or payload.get("song"), payload.get("artist"), payload.get("duration")):
                return None
        for key in ("ttml", "xml"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                parsed = _parse_ttml(val)
                if parsed and parsed[1]:
                    return parsed[0], parsed[1], label
        for key in ("lyrics", "lrc", "syncedLyrics"):
            val = payload.get(key)
            if not isinstance(val, str) or not val.strip():
                continue
            if val.lstrip().startswith("<"):
                parsed = _parse_ttml(val)
            else:
                parsed = _parse_lrc_text(val)
            if parsed and parsed[1]:
                return parsed[0], parsed[1], label
        return None
    try:
        payload = _http_json("https://api.betterlyrics.org/getLyrics?" + qs)
        res = parse_payload(payload, "BetterLyrics")
        if res:
            return res
    except Exception:
        pass
    try:
        payload = _http_json("https://api.betterlyrics.org/kugou/getLyrics?" + qs)
        res = parse_payload(payload, "BetterLyrics (KuGou)")
        if res:
            return res
    except Exception:
        pass
    return None

def _provider_unison(title, artist, album, duration):
    params = {"song": title or "", "artist": artist or ""}
    if album:
        params["album"] = album
    if duration:
        try:
            params["duration"] = str(int(round(float(duration))))
        except (TypeError, ValueError):
            pass
    data = _http_json("https://unison.betterlyrics.org/lyrics?" + urllib.parse.urlencode(params))
    if not isinstance(data, dict) or not data.get("success"):
        return None
    item = data.get("data")
    if not isinstance(item, dict):
        return None
    if not _verify_candidate(title, artist, None, item.get("song") or item.get("title"), item.get("artist"), None):
        return None
    lyrics = item.get("lyrics")
    if not isinstance(lyrics, str) or not lyrics.strip():
        return None
    fmt = str(item.get("format") or "").strip().lower()
    sync = str(item.get("syncType") or "").strip().lower()
    parsed = None
    if fmt == "ttml" or lyrics.lstrip().startswith("<"):
        parsed = _parse_ttml(lyrics)
    elif fmt == "lrc":
        parsed = _parse_lrc_text(lyrics)
    elif fmt == "plain" or sync == "plain":
        est = _estimate_plain_lyrics(lyrics, duration)
        if est:
            return "plain", est, "Unison"
        return None
    else:
        parsed = _parse_ttml(lyrics) or _parse_lrc_text(lyrics)
    if parsed and parsed[1]:
        return parsed[0], parsed[1], "Unison"
    return None

def _provider_binimum(title, artist, album, duration):
    try:
        dval = str(int(round(float(duration)))) if duration else ""
    except (TypeError, ValueError):
        dval = ""
    params = {"track": title or "", "artist": artist or "", "album": album or "", "duration": dval}
    data = _http_json("https://lyrics-api.binimum.org/getLyrics?" + urllib.parse.urlencode(params))
    results = data.get("results") if isinstance(data, dict) else None
    if isinstance(results, dict):
        results = [results]
    if not isinstance(results, list):
        return None
    cands = []
    for r in results:
        if not isinstance(r, dict):
            continue
        if not _verify_candidate(title, artist, duration, r.get("track_name") or r.get("title") or r.get("track"), r.get("artist_name") or r.get("artist"), r.get("duration")):
            continue
        cands.append(r)
    if not cands:
        return None
    def score(r):
        exact = 0 if _norm_text(r.get("track_name") or r.get("title")) == _norm_text(title) else 1
        try:
            dd = abs(float(r.get("duration") or 0) - float(duration or 0))
        except (TypeError, ValueError):
            dd = 9999.0
        return (exact, dd)
    cands.sort(key=score)
    for r in cands[:3]:
        url = r.get("lyricsUrl") or r.get("lyrics_url") or r.get("url")
        if not isinstance(url, str) or not url.strip():
            continue
        try:
            body = _http_get(url).decode("utf-8", "replace")
        except Exception:
            continue
        if body.lstrip().startswith("<"):
            parsed = _parse_ttml(body)
        else:
            parsed = _parse_lrc_text(body)
        if parsed and parsed[1]:
            return parsed[0], parsed[1], "Binimum"
    return None

def _provider_lrclib(title, artist, album, duration):
    try:
        results = _lrclib("search", {"track_name": title, "artist_name": artist})
    except Exception:
        return None
    if not isinstance(results, list) or not results:
        return None
    results = [r for r in results if isinstance(r, dict)]
    filtered = []
    for r in results:
        if not _verify_candidate(title, artist, None, r.get("trackName") or r.get("track_name"), r.get("artistName") or r.get("artist_name"), None):
            continue
        filtered.append(r)
    if not filtered:
        return None
    dur = float(duration or 0)
    def score(r):
        return (0 if r.get("hasWordSync") else 1 if r.get("syncedLyrics") else 2,
                abs(float(r.get("duration") or 0) - dur))
    data = min(filtered, key=score) if filtered else None
    if data is not None and abs(float(data.get("duration") or 0) - dur) > 15 and not data.get("syncedLyrics"):
        data = None
    if not data:
        return None
    if data.get("instrumental"):
        return "instrumental", None, "LRCLIB"
    if data.get("lyricsfile") and data.get("hasWordSync"):
        return "word", data["lyricsfile"], "LRCLIB"
    if data.get("syncedLyrics"):
        return "line", data["syncedLyrics"], "LRCLIB"
    if data.get("plainLyrics"):
        est = _estimate_plain_lyrics(data["plainLyrics"], duration)
        if est:
            return "plain", est, "LRCLIB"
    return None

def _provider_megalobiz(title, artist, album, duration):
    try:
        dval = str(int(round(float(duration)))) if duration else ""
    except (TypeError, ValueError):
        dval = ""
    params = {"title": title or "", "artist": artist or "", "duration": dval}
    data = _http_json("https://api.megalobiz.com/api/public/v1/search?" + urllib.parse.urlencode(params))
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return None
    cands = []
    for r in results:
        if not isinstance(r, dict):
            continue
        if not _verify_candidate(title, artist, duration, r.get("title"), r.get("artist"), r.get("duration")):
            continue
        cands.append(r)
    if not cands:
        return None
    def score(r):
        exact = 0 if _norm_text(r.get("title")) == _norm_text(title) else 1
        try:
            dd = abs(float(r.get("duration") or 0) - float(duration or 0))
        except (TypeError, ValueError):
            dd = 9999.0
        return (exact, dd)
    cands.sort(key=score)
    for r in cands[:3]:
        url = r.get("lrc_url")
        if not url and r.get("id") is not None:
            url = f"https://api.megalobiz.com/api/public/v1/lrc/{r.get('id')}?format=lrc"
        if not isinstance(url, str) or not url.strip():
            continue
        try:
            body = _http_get(url).decode("utf-8", "replace")
        except Exception:
            continue
        parsed = _parse_lrc_text(body)
        if parsed and parsed[1]:
            return parsed[0], parsed[1], "Megalobiz"
    return None

def _provider_kugou(title, artist, album, duration):
    try:
        dms = str(int(round(float(duration) * 1000))) if duration else ""
    except (TypeError, ValueError):
        dms = ""
    params = {"ver": 1, "man": "yes", "client": "pc", "keyword": f"{title or ''} {artist or ''}".strip(), "duration": dms, "hash": ""}
    data = _http_json("https://lyrics.kugou.com/search?" + urllib.parse.urlencode(params))
    cands = data.get("candidates") if isinstance(data, dict) else None
    if not isinstance(cands, list):
        return None
    matched = []
    for c in cands:
        if not isinstance(c, dict):
            continue
        try:
            cdur = float(c.get("duration") or 0) / 1000.0
        except (TypeError, ValueError):
            cdur = 0.0
        if not _verify_candidate(title, artist, duration, c.get("song"), c.get("singer"), cdur):
            continue
        matched.append(c)
    if not matched:
        return None
    def score(c):
        exact = 0 if _norm_text(c.get("song")) == _norm_text(title) else 1
        try:
            dd = abs(float(c.get("duration") or 0) / 1000.0 - float(duration or 0))
        except (TypeError, ValueError):
            dd = 9999.0
        return (exact, dd)
    matched.sort(key=score)
    for c in matched[:3]:
        cid = c.get("id")
        accesskey = c.get("accesskey")
        if not cid or not accesskey:
            continue
        try:
            dparams = {"ver": 1, "client": "pc", "id": cid, "accesskey": accesskey, "fmt": "lrc", "charset": "utf8"}
            dl = _http_json("https://lyrics.kugou.com/download?" + urllib.parse.urlencode(dparams))
            content = dl.get("content") if isinstance(dl, dict) else None
            if not content:
                continue
            content = str(content).strip()
            content += "=" * (-len(content) % 4)
            raw = base64.b64decode(content)
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("gb18030", "replace")
            parsed = _parse_lrc_text(text)
            if parsed and parsed[1]:
                return parsed[0], parsed[1], "KuGou"
        except Exception:
            continue
    return None

def _provider_lyricsovh(title, artist, album, duration):
    if not title or not artist:
        return None
    url = "https://api.lyrics.ovh/v1/" + urllib.parse.quote(str(artist), safe="") + "/" + urllib.parse.quote(str(title), safe="")
    try:
        payload = _http_json(url)
    except Exception:
        return None
    text = payload.get("lyrics", "") if isinstance(payload, dict) else ""
    est = _estimate_plain_lyrics(text, duration)
    if not est:
        return None
    return "plain", est, "lyrics.ovh"

_PROVIDER_FUNCS = {
    "lrc.red": _provider_lrcred,
    "betterlyrics": _provider_betterlyrics,
    "unison": _provider_unison,
    "binimum": _provider_binimum,
    "lrclib": _provider_lrclib,
    "megalobiz": _provider_megalobiz,
    "kugou": _provider_kugou,
    "lyrics.ovh": _provider_lyricsovh,
}

_lyrics_cache = {}

def lyrics_status(title, artist, album, duration, allow_plain=True, cfg=None):
    if cfg is None:
        cfg = load_config()
    active = _provider_signature(cfg)
    dur_key = _finite_float(duration, 0.0)
    key = ((title or "").lower().strip(), (artist or "").lower().strip(),
           (album or "").lower().strip(), round(dur_key, 1), bool(allow_plain), active)
    if key in _lyrics_cache:
        return _lyrics_cache[key]
    result = _lyrics_status_uncached(title, artist, album, duration, allow_plain, active)
    if result and result[1]:
        _lyrics_cache[key] = result
    return result

def _lyrics_status_uncached(title, artist, album, duration, allow_plain=True, active=None):
    if active is None:
        active = tuple(PROVIDER_IDS)
    for pid in active:
        fn = _PROVIDER_FUNCS.get(pid)
        if not fn:
            continue
        try:
            res = fn(title, artist, album, duration)
        except Exception:
            continue
        if not res:
            continue
        kind = res[0]
        data = res[1] if len(res) > 1 else None
        label = res[2] if len(res) > 2 and res[2] else PROVIDER_LABELS.get(pid, pid)
        if kind == "plain" and not allow_plain:
            continue
        if kind == "instrumental":
            return f"lyrics: instrumental ({label})", None
        if not data:
            continue
        if kind == "word":
            return f"lyrics: word synced found ({label})", data
        if kind == "line":
            return f"lyrics: synced found ({label})", data
        if kind == "plain":
            if pid == "lyrics.ovh":
                return "lyrics: lyrics.ovh plain, timing estimated", data
            return f"lyrics: plain only, timing estimated ({label})", data
    return "lyrics: not found", None
