from pathlib import Path

from lazylerobot.plugins.base import KeptEpisode, LabelPlugin, SidecarPlugin
from lazylerobot.plugins.roboloom import RoboloomPlugin

PLUGINS: tuple[SidecarPlugin, ...] = (RoboloomPlugin(),)


def labels_of(root: Path) -> dict[int, str]:
    """How the episodes of a dataset have been judged, as far as the recorder has noted it."""
    labels: dict[int, str] = {}
    for plugin in PLUGINS:
        if isinstance(plugin, LabelPlugin) and plugin.detect(root):
            labels.update(plugin.labels(root))
    return labels


__all__ = ["PLUGINS", "KeptEpisode", "LabelPlugin", "SidecarPlugin", "labels_of"]
