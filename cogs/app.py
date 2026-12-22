import time
from .config import _provider_signature, load_config, save_config
from .display import show_msgbox
from .lyrics import fmt, _word_line_info, _phrase_info, _line_info
from .nowplaying import _NowPlayingPoller
from .providers import lyrics_status

def _remember_msgbox_position(cfg, pos):
    try:
        x, y = int(pos[0]), int(pos[1])
    except (TypeError, ValueError, IndexError):
        return
    position = {"x": x, "y": y}
    try:
        cfg["msgbox_position"] = position
    except Exception:
        pass
    try:
        current = load_config()
        current["msgbox_position"] = position
        save_config(current)
    except Exception:
        pass

def run_lyrics(cfg, stop_event, log=print, paused_event=None, on_pause=None, on_song=None):
    cached_key = None
    status = synced = None
    last_provider_sig = None
    last_shown = None
    prev_pos = None
    prev_ts = 0.0
    last_err_log = 0.0
    poller = _NowPlayingPoller(on_song=on_song, interval=0.2)
    poller.start()
    try:
        while not stop_event.is_set():
            try:
                snap = poller.get()
                if snap is None:
                    stop_event.wait(0.05)
                    continue
                result, err, ts = snap
                if err is not None:
                    now = time.time()
                    if now - last_err_log >= 2.0:
                        log(f"now playing error: {err}")
                        last_err_log = now
                    stop_event.wait(0.2)
                    continue
                if not result:
                    if cached_key is not None or last_shown is not None:
                        cached_key = None
                        status = synced = None
                        last_shown = None
                        prev_pos = None
                        prev_ts = 0.0
                        log("nothing playing")
                    stop_event.wait(2)
                    continue
                title, artist, album, raw_pos, end, thumb = result
                provider_sig = _provider_signature(cfg)
                if provider_sig != last_provider_sig:
                    last_provider_sig = provider_sig
                    if cached_key is not None:
                        cached_key = None
                offset = float(cfg.get("offset_seconds", 0) or 0)
                pos = max(0.0, raw_pos + offset)
                key = (title, artist, int(end))
                if key != cached_key:
                    cached_key = key
                    last_shown = None
                    prev_pos = raw_pos
                    prev_ts = ts
                    name = f"{title} - {artist}" if artist else title
                    log(f"{name} [{fmt(pos)} / {fmt(end)}]")
                    try:
                        status, synced = lyrics_status(title, artist, album, end, cfg.get("fallback_plain", True), cfg)
                    except Exception as e:
                        status, synced = f"lyrics error: {e}", None
                    log(status)
                    # re-read fresh position on next loop after network fetch
                    continue
                if prev_pos is not None and ts > prev_ts:
                    dt = max(0.0, ts - prev_ts)
                    jump = raw_pos - prev_pos
                    if jump < -1.5 or jump > dt + 2.0:
                        last_shown = None
                    prev_pos = raw_pos
                    prev_ts = ts
                elif prev_pos is None:
                    prev_pos = raw_pos
                    prev_ts = ts
                if paused_event is not None and paused_event.is_set():
                    last_shown = None
                    stop_event.wait(0.1)
                    continue
                if not synced:
                    stop_event.wait(0.5)
                    continue
                if "word" in status:
                    if cfg.get("mode") == "line":
                        lyric, left, lyric_t = _word_line_info(synced, pos)
                    else:
                        lyric, left, lyric_t = _phrase_info(synced, pos)
                else:
                    lyric, left, lyric_t = _line_info(synced, pos)
                if lyric and not cfg.get("continuous", True) and left < float(cfg.get("skip_short_seconds", 0.35)):
                    # already almost over / behind: skip, don't flash missed lyrics
                    stop_event.wait(max(left, 0.05))
                    continue
                shown_id = (key, lyric_t, lyric)
                if lyric and shown_id != last_shown:
                    last_shown = shown_id
                    log(lyric)
                    # no hanging old lyric in instrumental gaps: cap display time
                    if cfg.get("continuous", True):
                        left = left + 2.0
                    else:
                        words = max(1, len(lyric.split()))
                        cap = max(2.5, min(10.0, 0.7 * words + 1.5))
                        left = min(left, cap)
                    if cfg.get("display") == "print":
                        stop_event.wait(max(left, 0.05))
                    else:
                        box_key = key
                        baseline = {"pos": raw_pos, "ts": ts}
                        early = {"value": False}

                        def should_close():
                            if stop_event.is_set():
                                early["value"] = True
                                return True
                            if paused_event is not None and paused_event.is_set():
                                early["value"] = True
                                return True
                            snap2 = poller.get()
                            if snap2 is None:
                                return False
                            result2, err2, ts2 = snap2
                            if err2 is not None:
                                return False
                            if not result2:
                                early["value"] = True
                                return True
                            title2, artist2, _album2, pos2, end2, _thumb2 = result2
                            if (title2, artist2, int(end2)) != box_key:
                                early["value"] = True
                                return True
                            if ts2 > baseline["ts"]:
                                dt = max(0.0, ts2 - baseline["ts"])
                                jump = pos2 - baseline["pos"]
                                baseline["pos"] = pos2
                                baseline["ts"] = ts2
                                if jump < -1.5 or jump > dt + 2.0:
                                    early["value"] = True
                                    return True
                            return False

                        manual = show_msgbox(
                            lyric.lower() if cfg.get("all_lowercase") else lyric,
                            left,
                            should_close=should_close,
                            title=(f"{title} - {artist}" if cfg.get("song_in_title") and title else cfg.get("window_title") or "msgboxlyrics"),
                            always_on_top=lambda: bool(cfg.get("always_on_top", True)),
                            position=cfg.get("msgbox_position"),
                            on_position=lambda pos: _remember_msgbox_position(cfg, pos),
                        )
                        if early["value"]:
                            last_shown = None
                            continue
                        if manual and cfg.get("click_ok_stops", True) and not stop_event.is_set():
                            last_shown = None
                            if paused_event is not None:
                                if not paused_event.is_set():
                                    log("paused")
                                    paused_event.set()
                                    if on_pause:
                                        try:
                                            on_pause()
                                        except Exception:
                                            pass
                            else:
                                stop_event.set()
                                return
                elif not lyric:
                    last_shown = None
                    stop_event.wait(min(max(left, 0.2), 2))
                else:
                    stop_event.wait(0.15)
            except Exception as e:
                log(f"error: {e}")
                stop_event.wait(1)
    finally:
        poller.stop()
