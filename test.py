import ctypes, threading, time

def close_after(seconds):
    time.sleep(seconds)
    hwnd = ctypes.windll.user32.FindWindowW(None, "msgboxlyrics")
    if hwnd:
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE

threading.Thread(target=close_after, args=(3,), daemon=True).start()
ctypes.windll.user32.MessageBoxW(0, "hello world", "msgboxlyrics", 0)
