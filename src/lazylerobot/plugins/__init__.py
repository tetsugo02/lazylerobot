from lazylerobot.plugins.base import KeptEpisode, SidecarPlugin
from lazylerobot.plugins.roboloom import RoboloomPlugin

PLUGINS: tuple[SidecarPlugin, ...] = (RoboloomPlugin(),)

__all__ = ["PLUGINS", "KeptEpisode", "SidecarPlugin"]
