# msgboxlyrics

<p align="center"><img src="demo.gif" height="240"></p>

<details><summary>config ui</summary>

<img src="screenshot.png" height="320">

</details>
shows synced lyrics for whatever is currently playing, in an aesthetic message box. honestly very overengineered.

## features

- reads the current track and position from the system media session
- phrase or line mode, optional lowercase, timing offset, skip short lines
- plain lyrics fallback with estimated timing
- reorderable and toggleable lyric providers
- album art in the controller when the player exposes it
- tiny config gui with live save to `config.json`
- linux support

## install

```bash
python -m venv .venv
# linux/macos:
source .venv/bin/activate
# windows:
.venv\Scripts\activate

pip install -r requirements.txt
```

`winrt` packages are Windows-only and skipped automatically on other systems
through environment markers in `requirements.txt`.

### linux

Install the optional desktop tools with your package manager:

- Debian/Ubuntu: `sudo apt install python3 python3-venv python3-tk playerctl libnotify-bin libglib2.0-bin`
- Fedora: `sudo dnf install python3 python3-devel python3-tkinter playerctl libnotify glib2`
- Arch: `sudo pacman -S python tk playerctl libnotify glib2`

Notes:

- now playing uses `playerctl` (MPRIS) when installed, and falls back to
  `gdbus` talking to MPRIS directly when `playerctl` is missing or fails.
- lyrics popups use `notify-send` (libnotify), replacing the previous
  notification so lyrics do not pile up. Without `notify-send` or a working
  notification daemon, lyrics are printed in the terminal instead.
- `python3-tk` / `python3-tkinter` is needed for the CustomTkinter config window.
- album art is loaded from the player's `mpris:artUrl` when available; if it is
  missing or unreadable, the controller shows a placeholder.
- clicking a notification cannot pause playback (notifications have no
  manual-close signal), unlike the Windows message box.

## run

```bash
python main.py
```

the config window opens; press start. settings save to `config.json` as you edit.

## config

`config.json` keys:

- `mode`: `phrase` or `line`
- `display`: `msgbox` (popup) or `print` (terminal)
- `offset_seconds`: positive shows lyrics later, negative earlier
- `skip_short_seconds`: skip lines with less time left than this
- `fallback_plain`: allow plain unsynced lyrics with estimated timing
- `click_ok_stops`: clicking ok/x in the lyric box pauses (Windows)
- `always_on_top`: keep lyric box and config window on top
- `all_lowercase`: lowercase lyric text
- `window_title`: title of the lyric box
- `provider_order`, `provider_enabled`: provider priority and toggles

## providers

lrc.red, betterlyrics, unison, binimum, lrclib, megalobiz, kugou, lyrics.ovh.
you can disable any of these and customize the order of fallback of providers.

## layout

```text
main.py              entry point (also re-exports the old module API)
config.json          saved settings
cogs/               app package (ui, app, nowplaying, display, lyrics, providers, config)
```


made for Hack Club Crossroads. this project is honestly useless, but cool.
