from __future__ import annotations

from pathlib import Path

import pytest
from conftest import FakeIngv, as_version, product

from ingv_shakemap import IngvError, ShakeMapStore, fetch, is_newer, parse_info, version_key
from ingv_shakemap.store import PRODUCTS, default_root


def test_version_key_carries_the_version() -> None:
    assert version_key("47606532", 5, "grid.xml") == "47606532/v005/grid.xml"
    assert version_key(47606532, 0, "info.json") == "47606532/v000/info.json"
    assert version_key("1", 1234, "grid.xml") == "1/v1234/grid.xml"


@pytest.mark.parametrize(
    ("event", "version", "name"),
    [("1", -1, "grid.xml"), ("../x", 1, "grid.xml"), ("1", 1, "a/b"), ("1", 1, ".."), ("", 1, "g")],
)
def test_version_key_refuses_what_is_not_a_name(event: str, version: int, name: str) -> None:
    with pytest.raises(ValueError):
        version_key(event, version, name)


def test_is_newer_from_info_alone() -> None:
    import json

    info = parse_info(json.loads(product("47606532", "info.json")))
    assert info.version == 5
    assert is_newer(info, None) and is_newer(info, 4)
    assert not is_newer(info, 5) and not is_newer(info, 6)


def test_default_root_is_shared_with_the_other_libraries(tmp_path: Path) -> None:
    assert default_root({"DATA_ROOT": str(tmp_path)}) == tmp_path / "ingv-shakemap"
    assert default_root({}) == Path.home() / ".cache" / "ingv-shakemap"
    assert ShakeMapStore().root == default_root()


def test_store_reads_what_it_wrote_and_lists_whole_versions(tmp_path: Path) -> None:
    assert ShakeMapStore(tmp_path / "not-there").events() == []
    store = ShakeMapStore(tmp_path)
    assert store.events() == [] and store.versions("7073641") == []
    assert store.latest("7073641") is None and store.read("7073641", 1, "grid.xml") is None
    assert store.grid("7073641", 1) is None and store.stations("7073641", 1) is None
    assert store.info("7073641", 1) is None
    # Without its grid a version is not whole: not listed.
    store.write("7073641", 1, "info.json", product("7073641", "info.json"))
    assert store.versions("7073641") == [] and store.events() == []
    for name in PRODUCTS[1:]:
        path = store.write("7073641", 1, name, product("7073641", name))
        assert path == tmp_path / "7073641" / "v001" / name
    store.write("7073641", 3, "grid.xml", product("7073641", "grid.xml"))
    (tmp_path / "7073641" / "notes").mkdir()
    (tmp_path / "stray.txt").write_text("x")
    assert store.versions("7073641") == [1, 3] and store.latest("7073641") == 3
    assert store.events() == ["7073641"] and store.versions("../7073641") == []
    grid = store.grid("7073641", 1)
    assert grid is not None and grid.event.id == "7073641"
    sigma = store.grid("7073641", 1, "uncertainty.xml")
    assert sigma is not None and "STDPGA" in sigma.fields
    stations = store.stations("7073641", 1)
    assert stations is not None and len(stations) == 33
    info = store.info("7073641", 1)
    assert info is not None and info.version == 1
    assert not list(tmp_path.rglob("*.part"))


def test_a_file_that_is_not_json_is_an_ingv_error(tmp_path: Path) -> None:
    store = ShakeMapStore(tmp_path)
    store.write("1", 1, "info.json", b"<html>")
    store.write("1", 1, "stationlist.json", b"[1, 2]")
    with pytest.raises(IngvError, match=r"info.json: not JSON"):
        store.info("1", 1)
    with pytest.raises(IngvError, match="not a JSON object"):
        store.stations("1", 1)


async def test_fetch_downloads_a_version_once(tmp_path: Path) -> None:
    ingv = FakeIngv()
    store = ShakeMapStore(tmp_path)
    async with ingv.client() as client:
        assert await fetch(client, store, "47606532") == 5
        assert len(ingv.seen) == 4 and ingv.seen[-1].endswith("grid.xml")
        assert store.versions("47606532") == [5]
        # Held already: only info.json is asked again.
        assert await fetch(client, store, "47606532") == 5
        assert len(ingv.seen) == 5 and ingv.seen[-1].endswith("info.json")


async def test_fetch_keeps_the_earlier_version_when_ingv_revises(tmp_path: Path) -> None:
    ingv = FakeIngv()
    store = ShakeMapStore(tmp_path)
    async with ingv.client() as client:
        for name, content in as_version("47606532", 4, 0.8).items():
            ingv.replaced[("47606532", name)] = content
        assert await fetch(client, store, "47606532") == 4
        ingv.replaced.clear()
        assert await fetch(client, store, "47606532") == 5
    assert store.versions("47606532") == [4, 5]
    old, new = store.grid("47606532", 4), store.grid("47606532", 5)
    assert old is not None and new is not None
    assert (old.version, new.version) == ("4", "5")
    assert old.pga_g(13.2, 38.7) == pytest.approx(0.8 * (new.pga_g(13.2, 38.7) or 0))


async def test_fetch_without_a_shakemap_is_none(tmp_path: Path) -> None:
    ingv = FakeIngv(without=("7073641",))
    store = ShakeMapStore(tmp_path)
    async with ingv.client() as client:
        assert await fetch(client, store, "7073641") is None
        assert store.events() == []


async def test_fetch_with_an_info_but_no_grid_keeps_nothing(tmp_path: Path) -> None:
    import httpx

    from ingv_shakemap import IngvClient

    def handler(request: httpx.Request) -> httpx.Response:
        name = str(request.url).rsplit("/", 1)[-1]
        if name == "info.json":
            return httpx.Response(200, content=product("7073641", "info.json"))
        return httpx.Response(404)

    store = ShakeMapStore(tmp_path)
    async with IngvClient(httpx.AsyncClient(transport=httpx.MockTransport(handler))) as client:
        assert await fetch(client, store, "7073641") is None
    assert store.versions("7073641") == []


async def test_fetch_without_the_optional_products_keeps_the_grid(tmp_path: Path) -> None:
    import httpx

    from ingv_shakemap import IngvClient

    def handler(request: httpx.Request) -> httpx.Response:
        name = str(request.url).rsplit("/", 1)[-1]
        if name in ("info.json", "grid.xml"):
            return httpx.Response(200, content=product("7073641", name))
        return httpx.Response(404)

    store = ShakeMapStore(tmp_path)
    async with IngvClient(httpx.AsyncClient(transport=httpx.MockTransport(handler))) as client:
        assert await fetch(client, store, "7073641") == 1
    assert store.versions("7073641") == [1]
    assert store.stations("7073641", 1) is None
    assert store.grid("7073641", 1, "uncertainty.xml") is None


def test_a_folder_for_this_library_alone_comes_first(tmp_path: Path) -> None:
    own = tmp_path / "own"
    env = {"INGV_SHAKEMAP_DATA_DIR": str(own), "DATA_ROOT": str(tmp_path)}
    assert default_root(env) == own
