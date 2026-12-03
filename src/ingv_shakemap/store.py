"""ShakeMaps kept on disk, one folder per version.

INGV serves only the **current** version of a map: when it publishes version
5, version 4 is gone. A store that overwrites ``grid.xml`` loses what it
showed yesterday, and cannot say what changed. This one keeps every version
it has seen::

    <root>/<event id>/v005/grid.xml
    <root>/<event id>/v005/uncertainty.xml
    <root>/<event id>/v005/stationlist.json
    <root>/<event id>/v005/info.json

* :func:`version_key` is that relative name, for an object store of your own;
* :func:`is_newer` says whether the map INGV publishes now is newer than the
  one you hold, from ``info.json`` alone (a few kB, not 12 MB);
* :class:`ShakeMapStore` reads and writes the folders;
* :func:`fetch` downloads the current version of an event into a store,
  once.

The root follows the rule every Limen library shares
(:func:`limen_common.data_dir`): ``$INGV_SHAKEMAP_DATA_DIR`` for this library
alone, else ``$DATA_ROOT/ingv-shakemap`` (the root shared with Limen and the
other libraries), else, as before, ``~/.cache/ingv-shakemap``.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from limen_common.paths import atomic_write, data_dir, env_name

from ingv_shakemap.errors import IngvError
from ingv_shakemap.grid import ShakeGrid, parse_grid
from ingv_shakemap.products import ShakeMapInfo, Station, parse_info, parse_stations

if TYPE_CHECKING:
    from ingv_shakemap.client import IngvClient

#: The files of a version, in the order they are downloaded: the grid last,
#: so a version with a grid is a version that is whole.
PRODUCTS = ("info.json", "stationlist.json", "uncertainty.xml", "grid.xml")


def version_key(event_id: str | int, version: int, name: str) -> str:
    """``<event id>/v005/<name>``: where a file of one version of a map goes."""
    if version < 0:
        raise ValueError(f"version must be 0 or more, got {version}")
    if "/" in name or "\\" in name or name in ("", ".", ".."):
        raise ValueError(f"not a file name: {name!r}")
    event = str(event_id)
    if not event.isalnum():
        raise ValueError(f"not an event id: {event!r}")
    return f"{event}/v{version:03d}/{name}"


def is_newer(info: ShakeMapInfo, stored_version: int | None) -> bool:
    """Whether the map ``info`` describes is newer than the version you hold.

    ``stored_version`` ``None`` means you hold none. A map whose ``info.json``
    states no version counts as version 0.
    """
    return stored_version is None or (info.version or 0) > stored_version


#: The library's name in the shared data folder.
LIB = "ingv-shakemap"


def default_root(environ: Mapping[str, str] = os.environ) -> Path:
    """``$INGV_SHAKEMAP_DATA_DIR``, ``$DATA_ROOT/ingv-shakemap``, or ``~/.cache/ingv-shakemap``."""
    if environ.get(env_name(LIB)) or environ.get("DATA_ROOT"):
        return data_dir(LIB, environ=environ)
    return Path.home() / ".cache" / LIB


class ShakeMapStore:
    """Every version of every ShakeMap seen, as files under ``root``."""

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else default_root()

    def path(self, event_id: str | int, version: int, name: str) -> Path:
        """Where a file of one version is, or would be."""
        return self.root / version_key(event_id, version, name)

    def versions(self, event_id: str | int) -> list[int]:
        """The versions held whole (with their grid), the oldest first."""
        folder = self.root / str(event_id)
        if not str(event_id).isalnum() or not folder.is_dir():
            return []
        found = []
        for child in folder.iterdir():
            number = child.name[1:]
            if child.name.startswith("v") and number.isdigit() and (child / "grid.xml").is_file():
                found.append(int(number))
        return sorted(found)

    def latest(self, event_id: str | int) -> int | None:
        """The newest version held, or ``None``."""
        held = self.versions(event_id)
        return held[-1] if held else None

    def events(self) -> list[str]:
        """The events with at least one version held."""
        if not self.root.is_dir():
            return []
        return sorted(c.name for c in self.root.iterdir() if c.is_dir() and self.versions(c.name))

    def read(self, event_id: str | int, version: int, name: str) -> bytes | None:
        """A file of one version; ``None`` if it is not held."""
        path = self.path(event_id, version, name)
        return path.read_bytes() if path.is_file() else None

    def write(self, event_id: str | int, version: int, name: str, content: bytes) -> Path:
        """Keep a file of one version. Written whole or not at all."""
        return atomic_write(self.path(event_id, version, name), content)

    def grid(self, event_id: str | int, version: int, name: str = "grid.xml") -> ShakeGrid | None:
        """The grid (or, with ``name``, the uncertainty) of one version, parsed."""
        content = self.read(event_id, version, name)
        return None if content is None else parse_grid(content)

    def stations(self, event_id: str | int, version: int) -> list[Station] | None:
        """The stations of one version, parsed."""
        content = self.read(event_id, version, "stationlist.json")
        return None if content is None else parse_stations(_json(content, "stationlist.json"))

    def info(self, event_id: str | int, version: int) -> ShakeMapInfo | None:
        """The ``info.json`` of one version, parsed."""
        content = self.read(event_id, version, "info.json")
        return None if content is None else parse_info(_json(content, "info.json"))


def _json(content: bytes, name: str) -> dict[str, object]:
    try:
        payload = json.loads(content)
    except ValueError as exc:
        raise IngvError(f"{name}: not JSON") from exc
    if not isinstance(payload, dict):
        raise IngvError(f"{name}: not a JSON object")
    return payload


async def fetch(client: IngvClient, store: ShakeMapStore, event_id: str | int) -> int | None:
    """Download the current ShakeMap of an event into ``store``; its version.

    ``None`` if INGV published no ShakeMap. If the version INGV publishes is
    already held, nothing but ``info.json`` (a few kB) is downloaded. The
    grid is written last: a version is listed by :meth:`ShakeMapStore.versions`
    only when every file INGV has for it is on disk.
    """
    raw = await client.product(event_id, "info.json")
    if raw is None:
        return None
    version = parse_info(_json(raw, "info.json")).version or 0
    if version in store.versions(event_id):
        return version
    contents: dict[str, bytes] = {"info.json": raw}
    for name in PRODUCTS[1:]:
        content = await client.product(event_id, name)
        if content is None:
            if name == "grid.xml":
                return None
            continue
        contents[name] = content
    for name in PRODUCTS:
        if name in contents:
            await asyncio.to_thread(store.write, event_id, version, name, contents[name])
    return version


__all__ = ["PRODUCTS", "ShakeMapStore", "default_root", "fetch", "is_newer", "version_key"]
