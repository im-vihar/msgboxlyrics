from cogs.ui import ui_main
from cogs.app import run_lyrics
from cogs.config import (PROVIDER_IDS, PROVIDER_LABELS, DEFAULT_PROVIDER_ORDER, _normalize_provider_order, _normalize_provider_enabled, _provider_signature, _finite_float, _normalize_position, load_config, _save_config, save_config)
from cogs.display import show_msgbox
from cogs.lyrics import fmt
from cogs.nowplaying import windows_now_playing, linux_now_playing, platform_now_playing, _NowPlayingPoller
from cogs.providers import lyrics_status
if __name__ == "__main__":
    try:
        ui_main()
    except KeyboardInterrupt:
        print("\nbye")
