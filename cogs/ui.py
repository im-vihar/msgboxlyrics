import math, queue, sys, threading
import customtkinter as ctk

from .app import run_lyrics
from .config import (
    PROVIDER_IDS, PROVIDER_LABELS,
    _normalize_provider_enabled, _normalize_provider_order,
    _save_config, load_config,
)
from .display import set_tk_topmost
from .lyrics import fmt

# CustomTkinter's Windows titlebar coloring withdraws the window and calls
# update() during init. On Tk 9 that leaves a never-mapped window permanently
# withdrawn, so mainloop's deiconify() never makes the app visible. Disable
# that titlebar repaint; the normal OS titlebar still works.
if sys.platform == "win32" and hasattr(ctk, "CTk"):
    ctk.CTk._deactivate_windows_window_header_manipulation = True

def ui_main():
    cfg = load_config()
    ctk.set_appearance_mode("system")
    PAD = 16
    GAP = 10
    INNER = 8
    BG = ("gray92", "gray14")
    ART_BG = ("gray80", "gray25")
    BUTTON_BG = ("gray85", "gray25")
    BUTTON_HOVER = ("gray75", "gray35")
    TEXT = ("gray10", "gray90")
    MUTED = ("gray40", "gray60")

    root = ctk.CTk()
    # Don't call root.withdraw() here: CustomTkinter >= 6 marks the window as
    # intentionally withdrawn before mainloop and then skips its own
    # deiconify, leaving the app invisible after launch.
    root.title("msgboxlyrics config")
    root.configure(fg_color=BG)
    root.columnconfigure(0, weight=1)
    root.rowconfigure(1, weight=1)
    min_w, min_h = 420, 500
    screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
    win_w = min(680, max(min_w, screen_w - 120))
    win_h = min(820, max(min_h, screen_h - 160))
    x = max(0, (screen_w - win_w) // 2)
    y = max(0, (screen_h - win_h) // 2)
    root.geometry(f"{win_w}x{win_h}+{x}+{y}")
    root.minsize(min_w, min_h)
    root.resizable(True, True)

    header = ctk.CTkFrame(root, fg_color="transparent", corner_radius=0)
    header.grid(row=0, column=0, sticky="ew", padx=PAD, pady=(PAD, GAP))
    header.columnconfigure(1, weight=1)
    ctk.CTkLabel(header, text="msgboxlyrics", font=("Segoe UI", 18, "bold"),
                 text_color=TEXT, anchor="w").grid(
        row=0, column=0, columnspan=2, sticky="w", padx=INNER, pady=(0, 8))
    art_label = ctk.CTkLabel(header, text="♪", width=84, height=84, corner_radius=4,
                             fg_color=ART_BG, text_color=MUTED, font=("Segoe UI", 28))
    art_label.grid(row=1, column=0, rowspan=3, sticky="nw", padx=(INNER, 14), pady=(0, INNER))
    song_label = ctk.CTkLabel(header, text="nothing playing", font=("Segoe UI", 14, "bold"),
                              text_color=TEXT, anchor="w", justify="left", wraplength=360)
    song_label.grid(row=1, column=1, sticky="ew", padx=(0, INNER))
    artist_label = ctk.CTkLabel(header, text="", font=("Segoe UI", 11), text_color=MUTED,
                                anchor="w", justify="left", wraplength=360)
    artist_label.grid(row=2, column=1, sticky="ew", padx=(0, INNER), pady=(2, 8))
    progress_row = ctk.CTkFrame(header, fg_color="transparent", corner_radius=0)
    progress_row.grid(row=3, column=1, sticky="ew", padx=(0, INNER), pady=(0, INNER))
    progress_row.columnconfigure(0, weight=1)
    progress = ctk.CTkProgressBar(progress_row, height=4, corner_radius=0, fg_color=ART_BG)
    progress.set(0)
    progress.grid(row=0, column=0, sticky="ew")
    time_label = ctk.CTkLabel(progress_row, text="0:00 / 0:00", font=("Segoe UI", 10),
                              text_color=MUTED, anchor="e")
    time_label.grid(row=0, column=1, sticky="e", padx=(10, 0))

    header_state = {"art": 84, "wrap": 360}
    _art = {"key": None, "src": None, "img": None}
    def _render_art():
        size = header_state["art"]
        try:
            src = _art.get("src")
            if src is not None:
                img = ctk.CTkImage(light_image=src, dark_image=src, size=(size, size))
                _art["img"] = img
                art_label.configure(image=img, text="", width=size, height=size)
            else:
                _art["img"] = None
                art_label.configure(image=None, text="♪", width=size, height=size,
                                    font=("Segoe UI", max(18, size // 2)))
        except Exception:
            pass
    def _resize_header(width):
        width = int(width)
        if width < 80:
            return
        art = int(max(56, min(124, width * 0.20)))
        wrap = max(140, width - art - 2 * INNER - 14)
        if art != header_state["art"]:
            header_state["art"] = art
            _render_art()
        if wrap != header_state["wrap"]:
            header_state["wrap"] = wrap
            song_label.configure(wraplength=wrap)
            artist_label.configure(wraplength=wrap)
    header.bind("<Configure>", lambda e: _resize_header(e.width))

    settings = ctk.CTkScrollableFrame(root, fg_color="transparent", corner_radius=0)
    settings.grid(row=1, column=0, sticky="nsew", padx=PAD, pady=(0, GAP))
    settings.columnconfigure(0, weight=0)
    settings.columnconfigure(1, weight=1, minsize=190)
    vars_ = {}
    provider_state = {
        "order": _normalize_provider_order(cfg.get("provider_order")),
        "enabled": _normalize_provider_enabled(cfg.get("provider_enabled")),
        "row_frames": {}, "check_vars": {}, "dragging": None, "providers_box": None,
    }
    row = 0
    form_labels, hint_labels, full_labels = [], [], []
    section_count = {"n": 0}
    def section(text):
        nonlocal row
        top = 4 if section_count["n"] == 0 else 18
        section_count["n"] += 1
        ctk.CTkLabel(settings, text=text, font=("Segoe UI", 11, "bold"), text_color=TEXT,
                     anchor="w").grid(row=row, column=0, columnspan=2, sticky="w",
                                      padx=(4, 4), pady=(top, 4))
        row += 1
    def add(label, widget, hint=""):
        nonlocal row
        lbl = ctk.CTkLabel(settings, text=label, text_color=TEXT, anchor="w",
                           justify="left", wraplength=180)
        lbl.grid(row=row, column=0, sticky="w", pady=(5, 5 if not hint else 1), padx=(4, 14))
        form_labels.append(lbl)
        widget.grid(row=row, column=1, sticky="ew", pady=(5, 5 if not hint else 1), padx=(0, 4))
        row += 1
        if hint:
            h = ctk.CTkLabel(settings, text=hint, font=("Segoe UI", 9), text_color=MUTED,
                             anchor="w", justify="left", wraplength=300)
            h.grid(row=row, column=1, sticky="ew", pady=(0, 5), padx=(0, 4))
            hint_labels.append(h)
            row += 1
    def option_menu(var, values):
        return ctk.CTkOptionMenu(settings, variable=var, values=values)

    def entry(var):
        return ctk.CTkEntry(settings, textvariable=var)

    def switch(var):
        return ctk.CTkSwitch(settings, text="", variable=var)

    section("lyrics")
    vars_["mode"] = ctk.StringVar(value=cfg["mode"])
    add("lyric mode", option_menu(vars_["mode"], ["phrase", "line"]),
        "phrase splits words into short chunks")
    section("display")
    vars_["display"] = ctk.StringVar(value=cfg["display"] if cfg["display"] in ("msgbox", "print") else "msgbox")
    add("display", option_menu(vars_["display"], ["msgbox", "print"]))
    vars_["always_on_top"] = ctk.BooleanVar(value=bool(cfg.get("always_on_top", True)))
    add("always on top", switch(vars_["always_on_top"]),
        "keep lyric box and this window on top")
    for key, label, hint in [("offset_seconds", "offset seconds", "+ shows lyrics later, - earlier"),
                             ("skip_short_seconds", "skip if less than (s)", "skip lines with less time left")]:
        vars_[key] = ctk.StringVar(value=str(cfg[key]))
        add(label, entry(vars_[key]), hint)
    section("other")
    vars_["window_title"] = ctk.StringVar(value=cfg.get("window_title") or "msgboxlyrics")
    add("window title", entry(vars_["window_title"]))
    for key, label in [("fallback_plain", "plain lyrics fallback"),
                       ("click_ok_stops", "click ok to pause"),
                       ("all_lowercase", "all lowercase lyrics"), ("continuous", "continuous"), ("song_in_title", "song name in title")]:
        vars_[key] = ctk.BooleanVar(value=bool(cfg[key]))
        add(label, switch(vars_[key]))
    section("providers")
    provider_hint = ctk.CTkLabel(settings, text="drag or use arrows to reorder, tick to enable",
                                 font=("Segoe UI", 9), text_color=MUTED, anchor="w", justify="left",
                                 wraplength=400)
    provider_hint.grid(row=row, column=0, columnspan=2, sticky="w", padx=(4, 4), pady=(0, 4))
    full_labels.append(provider_hint)
    row += 1
    providers_box = ctk.CTkFrame(settings, fg_color="transparent", corner_radius=0)
    providers_box.grid(row=row, column=0, columnspan=2, sticky="ew", padx=(4, 4), pady=(0, 4))
    providers_box.columnconfigure(0, weight=1)
    row += 1
    provider_state["providers_box"] = providers_box
    def _on_provider_toggle(pid):
        var = provider_state["check_vars"].get(pid)
        if var is not None:
            provider_state["enabled"][pid] = bool(var.get())
        _provider_changed()
    def _move_provider(pid, delta):
        order = provider_state["order"]
        if pid not in order:
            return
        i = order.index(pid)
        j = i + delta
        if j < 0 or j >= len(order):
            return
        order[i], order[j] = order[j], order[i]
        _render_provider_rows()
        _provider_changed()
    def _drag_start(event, pid):
        provider_state["dragging"] = pid
    def _drag_end(event):
        provider_state["dragging"] = None
        _provider_changed()
    def _drag_motion(event):
        pid = provider_state.get("dragging")
        box = provider_state.get("providers_box")
        if not pid or box is None:
            return
        try:
            y = event.y_root - box.winfo_rooty()
            rows = provider_state["order"]
            if pid not in rows:
                return
            idx = rows.index(pid)
            target = idx
            best = None
            for i, p in enumerate(rows):
                rf = provider_state["row_frames"].get(p)
                if rf is None:
                    continue
                top = rf.winfo_rooty() - box.winfo_rooty()
                center = top + max(1, rf.winfo_height()) / 2.0
                dist = abs(y - center)
                if best is None or dist < best:
                    best = dist
                    target = i
            if target != idx:
                rows.pop(idx)
                rows.insert(target, pid)
                _render_provider_rows()
                _provider_changed(save=False)
        except Exception:
            pass
    def _render_provider_rows():
        box = provider_state["providers_box"]
        if box is None:
            return
        for i, pid in enumerate(provider_state["order"]):
            rf = provider_state["row_frames"].get(pid)
            if rf is None:
                rf = ctk.CTkFrame(box, fg_color="transparent")
                rf.columnconfigure(1, weight=1)
                provider_state["row_frames"][pid] = rf
                drag = ctk.CTkLabel(rf, text="≡", width=22, text_color=MUTED)
                drag.grid(row=0, column=0, padx=(8, 2), pady=4)
                var = provider_state["check_vars"].get(pid)
                if var is None:
                    var = ctk.BooleanVar(value=bool(provider_state["enabled"].get(pid, True)))
                    provider_state["check_vars"][pid] = var
                cb = ctk.CTkCheckBox(rf, text=PROVIDER_LABELS.get(pid, pid), variable=var,
                                     command=lambda p=pid: _on_provider_toggle(p),
                                     text_color=TEXT)
                cb.grid(row=0, column=1, sticky="w", padx=(4, 8), pady=4)
                up = ctk.CTkButton(rf, text="↑", width=28, height=24,
                                   fg_color=BUTTON_BG, hover_color=BUTTON_HOVER, text_color=TEXT,
                                   command=lambda p=pid: _move_provider(p, -1))
                up.grid(row=0, column=2, padx=(0, 2), pady=4)
                down = ctk.CTkButton(rf, text="↓", width=28, height=24,
                                     fg_color=BUTTON_BG, hover_color=BUTTON_HOVER, text_color=TEXT,
                                     command=lambda p=pid: _move_provider(p, 1))
                down.grid(row=0, column=3, padx=(4, 8), pady=4)
                for w in (rf, drag):
                    try:
                        w.bind("<ButtonPress-1>", lambda e, p=pid: _drag_start(e, p))
                        w.bind("<B1-Motion>", _drag_motion)
                        w.bind("<ButtonRelease-1>", _drag_end)
                    except Exception:
                        pass
            rf.grid(row=i, column=0, sticky="ew")
    _render_provider_rows()
    layout_state = {"form_wrap": None, "status_wrap": None}
    def _resize_settings(event):
        width = int(event.width)
        if width < 140:
            return
        label_wrap = max(96, min(210, int(width * 0.32)))
        if label_wrap != layout_state["form_wrap"]:
            layout_state["form_wrap"] = label_wrap
            for lbl in form_labels:
                lbl.configure(wraplength=label_wrap)
            hint_wrap = max(140, width - label_wrap - 44)
            for h in hint_labels:
                h.configure(wraplength=hint_wrap)
            full_wrap = max(180, width - 24)
            for lbl in full_labels:
                lbl.configure(wraplength=full_wrap)
    settings.bind("<Configure>", _resize_settings, add="+")

    footer = ctk.CTkFrame(root, fg_color="transparent", corner_radius=0)
    footer.grid(row=2, column=0, sticky="ew", padx=PAD, pady=(0, PAD))
    footer.columnconfigure(0, weight=1)
    status = ctk.CTkLabel(footer, text="", text_color=MUTED, anchor="w", justify="left", wraplength=520)
    status.grid(row=0, column=0, sticky="ew", pady=(0, 6))
    def _resize_footer(event):
        width = int(event.width)
        if width >= 160 and width != layout_state["status_wrap"]:
            layout_state["status_wrap"] = width
            status.configure(wraplength=width - 4)
    footer.bind("<Configure>", _resize_footer)
    def collect():
        out = dict(cfg)
        out["mode"] = vars_["mode"].get()
        out["display"] = vars_["display"].get()
        try:
            offset = float(vars_["offset_seconds"].get())
            skip_short = float(vars_["skip_short_seconds"].get())
        except ValueError:
            status.configure(text="numbers only")
            return None
        if not (math.isfinite(offset) and math.isfinite(skip_short)) or skip_short < 0:
            status.configure(text="skip must be >= 0")
            return None
        out["offset_seconds"] = offset
        out["skip_short_seconds"] = skip_short
        out["fallback_plain"] = bool(vars_["fallback_plain"].get())
        out["click_ok_stops"] = bool(vars_["click_ok_stops"].get())
        out["always_on_top"] = bool(vars_["always_on_top"].get())
        out["all_lowercase"] = bool(vars_["all_lowercase"].get())
        out["continuous"] = bool(vars_["continuous"].get())
        out["song_in_title"] = bool(vars_["song_in_title"].get())
        out["window_title"] = vars_["window_title"].get().strip() or "msgboxlyrics"
        enabled = {}
        for pid in PROVIDER_IDS:
            var = provider_state["check_vars"].get(pid)
            enabled[pid] = bool(var.get()) if var is not None else bool(provider_state["enabled"].get(pid, True))
        out["provider_order"] = _normalize_provider_order(provider_state["order"])
        out["provider_enabled"] = _normalize_provider_enabled(enabled)
        if state["cfg"] is not None:
            out["msgbox_position"] = state["cfg"].get("msgbox_position", out.get("msgbox_position"))
        return out
    state = {"thread": None, "stop": None, "paused": None, "cfg": None}
    ui_queue = queue.Queue()
    def _pump_ui():
        try:
            while True:
                fn = ui_queue.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        try:
            root.after(50, _pump_ui)
        except Exception:
            pass
    def log(msg):
        text = str(msg)[:80]
        def apply():
            status.configure(text=text)
        ui_queue.put(apply)
    def on_song(title, artist, pos, end, thumb):
        def apply():
            try:
                song_label.configure(text=title or "nothing playing")
                artist_label.configure(text=artist or "")
                time_label.configure(text=f"{fmt(pos)} / {fmt(end)}")
                progress.set(min(1, max(0, pos / end)) if end else 0)
                key = (title, artist, int(end or 0))
                if not thumb:
                    if _art["key"] is not None or _art["src"] is not None:
                        _art["key"] = None
                        _art["src"] = None
                        _art["img"] = None
                        _render_art()
                elif _art["key"] != key:
                    _art["key"] = key
                    try:
                        import io
                        from PIL import Image
                        with Image.open(io.BytesIO(thumb)) as raw:
                            _art["src"] = raw.convert("RGB")
                    except Exception:
                        _art["src"] = None
                    _render_art()
            except Exception:
                pass
        ui_queue.put(apply)
    toggle_btn = None
    def set_running(running):
        try:
            paused = bool(state["paused"] and state["paused"].is_set())
            alive = bool(state["thread"] and state["thread"].is_alive())
            if running:
                label, text = "pause", "running"
            elif alive and paused:
                label, text = "resume", "paused"
            else:
                label, text = "start", "stopped"
            if toggle_btn:
                toggle_btn.configure(text=label)
            status.configure(text=text)
        except Exception:
            pass
    def on_toggle():
        th = state["thread"]
        # pause/resume if running, otherwise start
        if th and th.is_alive():
            if state["paused"] and state["paused"].is_set():
                state["paused"].clear()
                set_running(True)
            else:
                state["paused"].set()
                set_running(False)
            return
        out = collect()
        if out is None:
            return
        state["cfg"] = out
        _save_config(out)
        if state["stop"]:
            state["stop"].set()
        if state["paused"]:
            state["paused"].set()
        stop_event = threading.Event()
        paused_event = threading.Event()
        state["stop"] = stop_event
        state["paused"] = paused_event
        cfg_live = state["cfg"]
        def pause_from_worker():
            ui_queue.put(lambda: set_running(False))
        def worker():
            while not stop_event.is_set():
                try:
                    run_lyrics(cfg_live, stop_event, log, paused_event, on_pause=pause_from_worker, on_song=on_song)
                except Exception as e:
                    log(f"error: {e}, restarting")
                if stop_event.is_set():
                    break
                stop_event.wait(1)
        state["thread"] = threading.Thread(target=worker, daemon=True)
        state["thread"].start()
        set_running(True)
    def _apply_window_topmost(*_):
        try:
            set_tk_topmost(root, bool(vars_["always_on_top"].get()))
        except Exception:
            pass
    def _live(*_):
        _apply_window_topmost()
        out = collect()
        if out is None:
            return
        if state["cfg"] is not None:
            state["cfg"].update(out)
        _save_config(out)
    def _provider_changed(save=True):
        enabled = {}
        for pid in PROVIDER_IDS:
            var = provider_state["check_vars"].get(pid)
            enabled[pid] = bool(var.get()) if var is not None else bool(provider_state["enabled"].get(pid, True))
        order = _normalize_provider_order(provider_state["order"])
        enabled = _normalize_provider_enabled(enabled)
        provider_state["order"] = order
        provider_state["enabled"] = enabled
        if state["cfg"] is not None:
            state["cfg"]["provider_order"] = list(order)
            state["cfg"]["provider_enabled"] = dict(enabled)
        if save:
            current = load_config()
            current["provider_order"] = list(order)
            current["provider_enabled"] = dict(enabled)
            _save_config(current)
    for _v in vars_.values():
        try:
            _v.trace_add("write", _live)
        except Exception:
            pass
    toggle_btn = ctk.CTkButton(footer, text="start", command=on_toggle, height=36)
    toggle_btn.grid(row=1, column=0, sticky="ew")
    root.after(50, _pump_ui)
    closed = {"value": False}
    def on_close():
        closed["value"] = True
        try:
            if state["stop"]:
                state["stop"].set()
            if state["paused"]:
                state["paused"].set()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass
    root.protocol("WM_DELETE_WINDOW", on_close)
    # Window is already in normal state because titlebar manipulation is off;
    # tell CTk.mainloop not to call deiconify() on an unmapped window (Tk 9
    # can turn that into a withdrawn window instead of showing it).
    root._window_exists = True
    shown = {"value": False}
    def _on_window_shown(event=None):
        if shown["value"] or closed["value"]:
            return
        if event is not None and event.widget is not root:
            return
        shown["value"] = True
        try:
            _apply_window_topmost()
            root.lift()
            root.focus_force()
        except Exception:
            pass
    root.bind("<Map>", _on_window_shown, add="+")
    if not closed["value"]:
        root.mainloop()
