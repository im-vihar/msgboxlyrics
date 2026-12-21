import asyncio, sys

async def windows_now_playing():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    session = manager.get_current_session()
    if not session:
        return None
    props = await session.try_get_media_properties_async()
    return props.title, props.artist

def main():
    if sys.platform != "win32":
        print("windows only for now")
        return
    result = asyncio.run(windows_now_playing())
    if not result:
        print("nothing playing")
        return
    title, artist = result
    print(f"{title} - {artist}" if artist else title)

if __name__ == "__main__":
    main()
