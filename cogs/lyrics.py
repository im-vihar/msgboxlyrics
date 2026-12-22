import re
import xml.etree.ElementTree as ET

def fmt(s):
    try:
        s = int(max(0.0, float(s or 0)))
    except (TypeError, ValueError):
        s = 0
    return f"{s//60}:{s%60:02d}"

def _estimate_plain_lyrics(text, duration):
    lines = [l.strip() for l in str(text or "").splitlines() if l.strip()]
    try:
        dur = float(duration or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if not lines or dur <= 0:
        return None
    step = dur / len(lines)
    return "\n".join(f"[{int(i*step)//60:02d}:{i*step%60:05.2f}] {l}" for i, l in enumerate(lines))

def _lrc_frac(frac):
    if not frac:
        return 0.0
    try:
        return float("0." + str(frac))
    except ValueError:
        return 0.0

_LRC_LINE_RE = re.compile(r"^\s*((?:\[\d{1,3}:\d{1,2}(?:[.:]\d{1,3})?\])+)\s*(.*)$")
_LRC_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?\]")
_ENH_TAG_RE = re.compile(r"<(\d{1,3}):(\d{1,2})(?:[.:](\d{1,3}))?>")

def _clock_seconds(value):
    if value is None:
        return None
    s = str(value).strip().replace(",", ".")
    if not s:
        return None
    try:
        total = 0.0
        for part in s.split(":"):
            total = total * 60.0 + float(part)
        return total
    except (TypeError, ValueError):
        return None

def _word_lines_to_lyricsfile(word_lines):
    out = ["words:"]
    for _line_t, words in word_lines:
        for t, text in words:
            if t is None:
                continue
            text = str(text or "").replace("\r", " ").replace("\n", " ")
            if not text.strip():
                continue
            esc = text.replace("'", "''")
            out.append(f"  - text: '{esc}'")
            out.append(f"    start_ms: {int(round(float(t) * 1000))}")
        out.append("  - break: true")
    if len(out) == 1:
        return None
    return "\n".join(out)

def _parse_lrc_text(text):
    text = str(text or "").lstrip("\ufeff")
    records = []
    has_word = False
    for raw in text.splitlines():
        m = _LRC_LINE_RE.match(raw)
        if not m:
            continue
        line_times = []
        for mm, ss, frac in _LRC_TAG_RE.findall(m.group(1)):
            line_times.append(int(mm) * 60 + int(ss) + _lrc_frac(frac))
        if not line_times:
            continue
        rest = m.group(2)
        inline = list(_ENH_TAG_RE.finditer(rest))
        if inline:
            words = []
            pre = rest[:inline[0].start()]
            if pre.strip():
                words.append((line_times[0], pre))
            for i, mt in enumerate(inline):
                t = int(mt.group(1)) * 60 + int(mt.group(2)) + _lrc_frac(mt.group(3))
                end = inline[i + 1].start() if i + 1 < len(inline) else len(rest)
                seg = rest[mt.end():end]
                if seg.strip():
                    words.append((t, seg))
            if words:
                has_word = True
                records.append(("word", line_times[0], words))
                continue
        clean = _ENH_TAG_RE.sub("", rest).strip()
        records.append(("line", line_times, clean))
    if not records:
        return None
    if has_word:
        word_lines = []
        for rec in records:
            if rec[0] == "word":
                word_lines.append((rec[1], rec[2]))
            else:
                for t, txt in zip(rec[1], [rec[2]] * len(rec[1])):
                    if txt.strip():
                        word_lines.append((t, [(t, txt)]))
        word_lines.sort(key=lambda x: x[0])
        data = _word_lines_to_lyricsfile(word_lines)
        if data:
            return "word", data
    entries = []
    for rec in records:
        if rec[0] == "word":
            text_line = "".join(txt for _t, txt in rec[2]).strip()
            entries.append((rec[1], text_line))
        else:
            for t in rec[1]:
                entries.append((t, rec[2]))
    if not entries:
        return None
    entries.sort(key=lambda x: x[0])
    canonical = "\n".join(f"[{int(t)//60:02d}:{t%60:05.2f}] {txt}" for t, txt in entries)
    return "line", canonical

def _ttml_local_name(tag):
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]

def _ttml_walk(el, fallback_t):
    pieces = []
    if el.text:
        pieces.append((fallback_t, el.text))
    for ch in list(el):
        tag = _ttml_local_name(ch.tag)
        if tag == "br":
            if pieces:
                pieces[-1] = (pieces[-1][0], pieces[-1][1] + "\n")
            else:
                pieces.append((fallback_t, "\n"))
        else:
            ch_t = _clock_seconds(ch.attrib.get("begin"))
            if ch_t is None:
                ch_t = fallback_t
            pieces.extend(_ttml_walk(ch, ch_t))
        if ch.tail:
            if pieces:
                pieces[-1] = (pieces[-1][0], pieces[-1][1] + ch.tail)
            else:
                pieces.append((fallback_t, ch.tail))
    return pieces

def _parse_ttml(text):
    xml_text = str(text or "").lstrip("\ufeff").strip()
    if not xml_text:
        return None
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return None
    ps = [el for el in root.iter() if _ttml_local_name(el.tag) == "p"]
    if not ps:
        return None
    records = []
    any_word = False
    for p in ps:
        p_begin = _clock_seconds(p.attrib.get("begin"))
        if p_begin is None:
            p_begin = 0.0
        timed_span = False
        for el in p.iter():
            if el is p:
                continue
            if _ttml_local_name(el.tag) == "span" and _clock_seconds(el.attrib.get("begin")) is not None:
                timed_span = True
                break
        pieces = [(t, txt) for t, txt in _ttml_walk(p, p_begin) if txt and txt.strip()]
        if not pieces:
            continue
        if timed_span:
            any_word = True
            words = []
            for t, txt in pieces:
                txt = re.sub(r"[ \t\r\n]+", " ", txt)
                if txt.strip():
                    words.append((t, txt))
            if words:
                records.append(("word", p_begin, words))
        else:
            line_text = "".join(txt for _t, txt in pieces)
            line_text = re.sub(r"[ \t\r\n]+", " ", line_text).strip()
            if line_text:
                records.append(("line", p_begin, line_text))
    if not records:
        return None
    if any_word:
        word_lines = []
        for rec in records:
            if rec[0] == "word":
                word_lines.append((rec[1], rec[2]))
            elif rec[2].strip():
                word_lines.append((rec[1], [(rec[1], rec[2])]))
        data = _word_lines_to_lyricsfile(word_lines)
        if data:
            return "word", data
    lines = []
    for rec in records:
        if rec[0] == "word":
            lines.append((rec[1], "".join(txt for _t, txt in rec[2]).strip()))
        else:
            lines.append((rec[1], rec[2]))
    lines = [(t, txt) for t, txt in lines if txt]
    if not lines:
        return None
    lines.sort(key=lambda x: x[0])
    canonical = "\n".join(f"[{int(t)//60:02d}:{t%60:05.2f}] {txt}" for t, txt in lines)
    return "line", canonical

_parse_cache = {}

def _line_entries(synced):
    key = ("line", synced)
    lines = _parse_cache.get(key)
    if lines is None:
        lines = []
        for m in re.finditer(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)", synced):
            t = int(m.group(1)) * 60 + float(m.group(2))
            lines.append((t, m.group(3).strip()))
        lines.sort(key=lambda x: x[0])
        _parse_cache[key] = lines
    return lines

def _line_info(synced, pos):
    if not synced:
        return "", 3, None
    pos = float(pos or 0)
    lines = _line_entries(synced)
    if not lines:
        return "", 3, None
    for i, (t, text) in enumerate(lines):
        nxt = lines[i+1][0] if i+1 < len(lines) else None
        if t <= pos and (nxt is None or pos < nxt):
            return text, (nxt - pos if nxt is not None else 3), t
    return "", (lines[0][0] - pos if lines else 3), None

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
        if in_words:
            indented = bool(line[:1].isspace())
            if stripped.startswith("- break"):
                pending = None
                words.append((None, None))
                continue
            if indented and stripped.startswith("- text:"):
                raw = stripped[len("- text:"):].strip()
                if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
                    raw = raw[1:-1].replace("''", "'")
                elif len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
                    raw = raw[1:-1]
                pending = raw
                continue
            if stripped.startswith("start_ms:") and pending is not None:
                try:
                    words.append((float(stripped.split(":", 1)[1]) / 1000, pending))
                except ValueError:
                    pass
                pending = None
                continue
            if not indented and stripped.startswith("- text:"):
                in_words = False
                pending = None
                if words:
                    words.append((None, None))
                continue
    return words

def _phrase_entries(lyricsfile):
    key = ("phrase", lyricsfile)
    phrases = _parse_cache.get(key)
    if phrases is not None:
        return phrases
    words = _yaml_words(lyricsfile)
    phrases = []
    start, text, prev_t = None, "", None
    for t, w in words:
        if t is None:
            if text.strip() and start is not None:
                phrases.append((start, text.strip()))
            start, text, prev_t = None, "", None
            continue
        if text and prev_t is not None and (t - prev_t > 0.9 or text.rstrip().endswith((",", ";"))):
            if start is not None:
                phrases.append((start, text.strip()))
            start, text = t, ""
        if start is None:
            start = t
        text += w
        prev_t = t
    if text.strip() and start is not None:
        phrases.append((start, text.strip()))
    phrases = [(t, x) for t, x in phrases if t is not None]
    _parse_cache[key] = phrases
    return phrases

def _phrase_info(lyricsfile, pos):
    if not lyricsfile:
        return "", 3, None
    pos = float(pos or 0)
    phrases = _phrase_entries(lyricsfile)
    if not phrases:
        return "", 3, None
    for i, (t, phrase) in enumerate(phrases):
        nxt = phrases[i+1][0] if i+1 < len(phrases) else None
        if t <= pos and (nxt is None or pos < nxt):
            return phrase, (nxt - pos if nxt is not None else 3), t
    return "", (phrases[0][0] - pos if phrases else 3), None

def _word_line_entries(lyricsfile):
    key = ("wordline", lyricsfile)
    lines = _parse_cache.get(key)
    if lines is not None:
        return lines
    words = _yaml_words(lyricsfile)
    lines = []
    start, parts = None, []
    for t, w in words:
        if t is None:
            text = "".join(parts).strip()
            if text and start is not None:
                lines.append((start, text))
            start, parts = None, []
            continue
        if start is None:
            start = t
        parts.append(w)
    text = "".join(parts).strip()
    if text and start is not None:
        lines.append((start, text))
    _parse_cache[key] = lines
    return lines

def _word_line_info(lyricsfile, pos):
    if not lyricsfile:
        return "", 3, None
    pos = float(pos or 0)
    lines = _word_line_entries(lyricsfile)
    if not lines:
        return "", 3, None
    for i, (t, text) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else None
        if t <= pos and (nxt is None or pos < nxt):
            return text, (nxt - pos if nxt is not None else 3), t
    return "", (lines[0][0] - pos if lines else 3), None
