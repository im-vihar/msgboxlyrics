import ctypes, math, os, shutil, subprocess, sys, threading, time

if sys.platform == "win32":
    from ctypes import wintypes
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32.GetParent.argtypes = [wintypes.HWND]
    _user32.GetParent.restype = wintypes.HWND
    _user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    _user32.FindWindowExW.restype = wintypes.HWND
    _user32.IsWindow.argtypes = [wintypes.HWND]
    _user32.IsWindow.restype = wintypes.BOOL
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostMessageW.restype = wintypes.BOOL
    _user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    _user32.MessageBoxW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetForegroundWindow.argtypes = []
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = [wintypes.HWND]
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _user32.AttachThreadInput.restype = wintypes.BOOL
    _user32.SetActiveWindow.argtypes = [wintypes.HWND]
    _user32.SetActiveWindow.restype = wintypes.HWND
    _user32.SetFocus.argtypes = [wintypes.HWND]
    _user32.SetFocus.restype = wintypes.HWND
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowRect.restype = wintypes.BOOL
    class _MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype = ctypes.c_void_p
    _user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL
    _user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    _user32.GetSystemMetrics.restype = ctypes.c_int
    _user32.SetWindowsHookExW.argtypes=[ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    _user32.SetWindowsHookExW.restype=ctypes.c_void_p
    _user32.UnhookWindowsHookEx.argtypes=[ctypes.c_void_p]
    _user32.UnhookWindowsHookEx.restype=wintypes.BOOL
    _user32.CallNextHookEx.argtypes=[ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    _user32.CallNextHookEx.restype=ctypes.c_ssize_t
    _WH_CBT=5; _HCBT_CREATEWND=3; _HCBT_ACTIVATE=5
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    _HWND_TOPMOST = ctypes.c_void_p(-1)
    _HWND_NOTOPMOST = ctypes.c_void_p(-2)
    _MB_TOPMOST = 0x00040000
    _MB_SETFOREGROUND = 0x00010000
    _WM_CLOSE = 0x0010
    _SW_SHOW = 5
    _SWP_NOSIZE = 0x0001
    _SWP_NOMOVE = 0x0002
    _SWP_NOZORDER = 0x0004
    _SWP_NOACTIVATE = 0x0010
    _SWP_SHOWWINDOW = 0x0040
    _MONITOR_DEFAULTTONEAREST = 2
    _SM_CXSCREEN = 0
    _SM_CYSCREEN = 1
else:
    _user32 = None
    _kernel32 = None

def _find_own_dialog(title, owner_tid):
    if not _user32:
        return None
    pid_me = os.getpid()
    hwnd = _user32.FindWindowW("#32770", title)
    while hwnd:
        pid = wintypes.DWORD(0)
        tid = _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if tid == owner_tid and pid.value == pid_me:
            return hwnd
        hwnd = _user32.FindWindowExW(None, hwnd, "#32770", title)
    return None

def _parse_position(position):
    if isinstance(position, dict):
        x, y = position.get("x"), position.get("y")
    elif isinstance(position, (list, tuple)) and len(position) == 2:
        x, y = position
    else:
        return None
    try:
        if isinstance(x, bool) or isinstance(y, bool):
            return None
        fx, fy = float(x), float(y)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return int(round(fx)), int(round(fy))

def _get_window_rect(hwnd):
    if not _user32 or not hwnd:
        return None
    try:
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        return None

def _get_work_area(x, y):
    if not _user32:
        return None
    try:
        point = wintypes.POINT(int(x), int(y))
        hmon = _user32.MonitorFromPoint(point, _MONITOR_DEFAULTTONEAREST)
        if hmon:
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if _user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                work = info.rcWork
                return work.left, work.top, work.right, work.bottom
    except Exception:
        pass
    try:
        return 0, 0, _user32.GetSystemMetrics(_SM_CXSCREEN), _user32.GetSystemMetrics(_SM_CYSCREEN)
    except Exception:
        return None

def _clamp_to_work_area(x, y, width, height):
    area = _get_work_area(x, y)
    if not area:
        return int(x), int(y)
    left, top, right, bottom = area
    width = max(0, int(width))
    height = max(0, int(height))
    max_x = max(left, right - width)
    max_y = max(top, bottom - height)
    return min(max(int(x), left), max_x), min(max(int(y), top), max_y)

def _place_msgbox(hwnd, x, y):
    if not _user32 or not hwnd:
        return
    rect = _get_window_rect(hwnd)
    if not rect:
        return
    cx, cy = _clamp_to_work_area(x, y, rect[2], rect[3])
    try:
        _user32.SetWindowPos(hwnd, None, cx, cy, 0, 0,
                             _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE)
    except Exception:
        pass

def _set_window_topmost(hwnd, topmost):
    if not _user32 or not hwnd:
        return
    try:
        insert_after = _HWND_TOPMOST if topmost else _HWND_NOTOPMOST
        _user32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0,
                             _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE)
    except Exception:
        pass

def set_tk_topmost(root, topmost):
    if _user32 is not None:
        try:
            hwnd = _user32.GetParent(root.winfo_id()) or root.winfo_id()
            insert_after = _HWND_TOPMOST if topmost else _HWND_NOTOPMOST
            _user32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0,
                                 _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE)
        except Exception:
            pass
    else:
        try:
            root.attributes("-topmost", bool(topmost))
        except Exception:
            pass

def _focus_hwnd(hwnd, topmost=True):
    if not _user32 or not hwnd:
        return
    try:
        _user32.ShowWindow(hwnd, _SW_SHOW)
        insert_after = _HWND_TOPMOST if topmost else _HWND_NOTOPMOST
        _user32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0, _SWP_NOSIZE | _SWP_NOMOVE | _SWP_SHOWWINDOW)
        cur_tid = _kernel32.GetCurrentThreadId()
        fg = _user32.GetForegroundWindow()
        fg_pid = wintypes.DWORD(0)
        fg_tid = _user32.GetWindowThreadProcessId(fg, ctypes.byref(fg_pid)) if fg else 0
        tgt_pid = wintypes.DWORD(0)
        tgt_tid = _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(tgt_pid))
        attached = []
        for tid in (fg_tid, tgt_tid):
            if tid and tid != cur_tid and tid not in attached:
                if _user32.AttachThreadInput(cur_tid, tid, True):
                    attached.append(tid)
        try:
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetActiveWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            for tid in attached:
                _user32.AttachThreadInput(cur_tid, tid, False)
    except Exception:
        pass

def _show_msgbox_windows(text, seconds, should_close=None, title="msgboxlyrics", always_on_top=True,
                         position=None, on_position=None):
    # returns True only if the user closed the box manually (OK/X), not auto/scrub close
    if not _user32:
        return False
    title = str(title or "msgboxlyrics")
    seconds = max(0.1, float(seconds or 0))
    deadline = time.time() + seconds
    done_event = threading.Event()
    auto_closed = {"value": False}
    owner_tid = _kernel32.GetCurrentThreadId()
    saved_pos = None

    def want_topmost():
        try:
            value = always_on_top() if callable(always_on_top) else always_on_top
            return bool(value)
        except Exception:
            return True

    topmost = want_topmost()

    def watcher():
        hwnd = None
        find_until = time.time() + 2.0
        while not done_event.is_set():
            hwnd = _find_own_dialog(title, owner_tid)
            if hwnd:
                break
            if time.time() >= find_until:
                break
            done_event.wait(0.01)
        applied_topmost = topmost
        last_sent = saved_pos
        last_rect = None
        last_emit = 0.0

        def send_pos(pos, force=False):
            nonlocal last_sent, last_emit
            if on_position is None or pos is None or pos == last_sent:
                return
            now = time.time()
            if not force and now - last_emit < 0.15:
                return
            last_emit = now
            last_sent = pos
            try:
                on_position((pos[0], pos[1]))
            except Exception:
                pass

        def observe(force=False):
            nonlocal last_rect
            if not hwnd or not _user32.IsWindow(hwnd):
                return
            rect = _get_window_rect(hwnd)
            if not rect:
                return
            pos = (rect[0], rect[1])
            if pos != last_rect:
                last_rect = pos
                send_pos(pos, force=force)

        if hwnd and not done_event.is_set():
            if saved_pos is not None:
                _place_msgbox(hwnd, saved_pos[0], saved_pos[1])
            _focus_hwnd(hwnd, applied_topmost)
            observe(force=True)
        timed_out = False
        try:
            while not done_event.is_set():
                desired_topmost = want_topmost()
                if hwnd and desired_topmost != applied_topmost:
                    _set_window_topmost(hwnd, desired_topmost)
                    applied_topmost = desired_topmost
                observe()
                if should_close is not None:
                    try:
                        if should_close():
                            timed_out = True
                            break
                    except Exception:
                        pass
                if time.time() >= deadline:
                    timed_out = True
                    break
                remaining = deadline - time.time()
                done_event.wait(min(0.02, max(0.005, remaining)))
        finally:
            if last_rect is not None and on_position is not None:
                send_pos(last_rect, force=True)
        if done_event.is_set() or not timed_out:
            return
        if not hwnd or not _user32.IsWindow(hwnd):
            hwnd = _find_own_dialog(title, owner_tid)
        if not hwnd:
            return
        observe(force=True)
        for _ in range(20):
            if done_event.is_set() or not _user32.IsWindow(hwnd):
                break
            if _user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0):
                auto_closed["value"] = True
            done_event.wait(0.05)

    hook = None; hook_cb = None
    if saved_pos is not None:
        CBTPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        def _cbt(code, wparam, lparam):
            if code in (_HCBT_CREATEWND,_HCBT_ACTIVATE) and wparam:
                try: _place_msgbox(wparam, saved_pos[0], saved_pos[1])
                except Exception: pass
            return _user32.CallNextHookEx(hook, code, wparam, lparam)
        hook_cb = CBTPROC(_cbt)
        hook = _user32.SetWindowsHookExW(_WH_CBT, ctypes.cast(hook_cb, ctypes.c_void_p), None, owner_tid)
    thread = threading.Thread(target=watcher, daemon=True)
    thread.start()
    flags = _MB_SETFOREGROUND | (_MB_TOPMOST if topmost else 0)
    try:
        result = _user32.MessageBoxW(None, str(text or ""), title, flags)
    except Exception:
        result = 0
    finally:
        if hook: _user32.UnhookWindowsHookEx(hook)
        done_event.set()
    try:
        thread.join(timeout=1.0)
    except Exception:
        pass
    return bool(result) and not auto_closed["value"]

def _wait_until(seconds, should_close=None):
    deadline = time.time() + max(0.1, float(seconds or 0))
    while True:
        if should_close is not None:
            try:
                if should_close():
                    return True
            except Exception:
                pass
        remaining = deadline - time.time()
        if remaining <= 0:
            return False
        time.sleep(min(0.03, max(0.005, remaining)))

_NOTIFY_APP_NAME = "msgboxlyrics"
_NOTIFY_REPLACE_HINT = "string:x-canonical-private-synchronous:msgboxlyrics"

def _notify_send_command(notify, title, body, timeout_ms):
    return [
        notify,
        "-a", _NOTIFY_APP_NAME,
        "-u", "normal",
        "-t", str(int(timeout_ms)),
        "-h", _NOTIFY_REPLACE_HINT,
        "--",
        str(title),
        str(body),
    ]

def _show_msgbox_linux(text, seconds, should_close=None, title="msgboxlyrics", always_on_top=True,
                       position=None, on_position=None):
    title = str(title or "msgboxlyrics")
    body = str(text or "")
    try:
        seconds = max(0.1, float(seconds or 0))
    except (TypeError, ValueError):
        seconds = 0.1
    notify = shutil.which("notify-send")
    if notify:
        proc = None
        try:
            timeout_ms = max(100, int(round(seconds * 1000)))
            proc = subprocess.Popen(
                _notify_send_command(notify, title, body, timeout_ms),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception:
            proc = None
        if proc is not None:
            deadline = time.time() + seconds
            failed = False
            early = False
            while True:
                if should_close is not None:
                    try:
                        if should_close():
                            early = True
                            break
                    except Exception:
                        pass
                rc = proc.poll()
                if rc is not None and rc != 0:
                    failed = True
                    break
                remaining = deadline - time.time()
                if remaining <= 0:
                    break
                time.sleep(min(0.03, max(0.005, remaining)))
            if proc.poll() is None:
                # reap notify-send so long-running sessions don't collect zombies
                try:
                    proc.wait(timeout=0.2)
                except Exception:
                    try:
                        proc.terminate()
                        proc.wait(timeout=0.2)
                    except Exception:
                        pass
            if not failed:
                return False
            if early:
                return False
            # notification failed (for example no notification daemon): print fallback
            print(body, flush=True)
            remaining = deadline - time.time()
            if remaining > 0:
                _wait_until(remaining, should_close)
            return False
    # fallback: print and hold for the lyric's duration
    print(body, flush=True)
    _wait_until(seconds, should_close)
    return False

def show_msgbox(text, seconds, should_close=None, title="msgboxlyrics", always_on_top=True,
                position=None, on_position=None):
    if sys.platform == "win32":
        return _show_msgbox_windows(text, seconds, should_close=should_close,
                                    title=title, always_on_top=always_on_top,
                                    position=position, on_position=on_position)
    return _show_msgbox_linux(text, seconds, should_close=should_close,
                              title=title, always_on_top=always_on_top,
                              position=position, on_position=on_position)
