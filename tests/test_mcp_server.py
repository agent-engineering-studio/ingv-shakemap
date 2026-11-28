from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import FakeIngv

pytest.importorskip("mcp")

from mcp import Client

from ingv_shakemap import ShakeMapStore
from ingv_shakemap import mcp_server as m
from ingv_shakemap.facts import RULE


async def call(client: Client, tool: str, **args: Any) -> dict[str, Any]:
    result = await client.call_tool(tool, args)
    assert not result.is_error, result.content
    found: dict[str, Any] = result.structured_content
    return found


def server(tmp_path: Path, **kw: Any) -> Any:
    return m.create_server(FakeIngv(**kw).client(), store=ShakeMapStore(tmp_path))


async def test_the_tools_and_the_rules(tmp_path: Path) -> None:
    async with Client(server(tmp_path)) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert sorted(tools) == ["check", "events", "find_place", "history", "revision", "shaking"]
        assert all(t.description for t in tools.values())
        assert client.instructions == m.INSTRUCTIONS
    assert RULE in m.INSTRUCTIONS and "percent of g" in m.INSTRUCTIONS
    assert "never\n  zero shaking" in m.INSTRUCTIONS and "68 % of the" in m.INSTRUCTIONS


async def test_every_tool_answers_with_facts(tmp_path: Path) -> None:
    async with Client(server(tmp_path)) as client:
        places = await call(client, "find_place", name="Amatrice")
        amatrice = places["places"][0]
        assert amatrice["istat"] == "057002" and "GeoNames" in places["source"]
        lon, lat = amatrice["longitude"], amatrice["latitude"]

        near = await call(client, "events", start="2009-01-01", end="2026-12-01T00:00:00Z",
                          min_magnitude=5.5, longitude=lon, latitude=lat, within_km=60)  # fmt: skip
        assert [e["id"] for e in near["events"]] == ["8863681", "7073641", "1895389"]

        s = await call(client, "shaking", event_id="7073641", longitude=lon, latitude=lat,
                       radius_km=20)  # fmt: skip
        assert s["pga_g"] == 0.4858 and s["rule"] == RULE and s["map"]["status"] == "automatic"
        assert s["nearest_station"]["recorded_pga_g"] == 0.8678

        h = await call(client, "history", longitude=lon, latitude=lat, start="2009-01-01",
                       end="2026-12-01", min_magnitude=5.5, within_km=60, limit=3)  # fmt: skip
        assert h["strongest"] == "7073641" and h["count"] == 3

        r = await call(client, "revision", event_id="7073641", points=[["Amatrice", lon, lat]],
                       min_pga_g=0.1)  # fmt: skip
        assert r["compared"] is None and r["versions_held"] == [1]

        wrong = f"Amatrice felt {s['pga_g'] * 100:.1f} g"  # percent of g, written as g
        c = await call(client, "check", text=wrong, facts=s)
        assert c["faithful"] is False and c["misquotes"][0]["fault"] == "unit"
        right = await call(client, "check", text="Amatrice felt 0.486 g.", facts=s, question="")
        assert right == {"misquotes": [], "faithful": True}


async def test_what_the_library_refuses_is_an_error_the_agent_can_read(tmp_path: Path) -> None:
    async with Client(server(tmp_path)) as client:
        bad = await client.call_tool(
            "events", {"start": "yesterday", "end": "2026-12-01", "min_magnitude": 5}
        )
        assert bad.is_error and "ISO 8601" in str(bad.content)
        backwards = await client.call_tool(
            "events", {"start": "2026-12-01", "end": "2009-01-01", "min_magnitude": 5}
        )
        assert backwards.is_error and "end must come after start" in str(backwards.content)


async def test_no_shakemap_is_an_answer_not_an_error(tmp_path: Path) -> None:
    async with Client(server(tmp_path, without=("7073641",))) as client:
        s = await call(client, "shaking", event_id="7073641", longitude=13.3, latitude=42.6)
        assert s["shakemap"] is False


async def test_the_server_opens_and_closes_its_own_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[Any] = []
    closed: list[bool] = []

    def make() -> Any:
        made.append(FakeIngv().client())
        original = made[-1].aclose

        async def aclose() -> None:
            closed.append(True)
            await original()

        made[-1].aclose = aclose
        return made[-1]

    monkeypatch.setattr(m, "IngvClient", make)
    async with Client(m.create_server(store=ShakeMapStore(tmp_path))) as client:
        s = await call(client, "shaking", event_id="7073641", longitude=13.2951, latitude=42.6266)
        assert s["pga_g"] == 0.4858
    assert len(made) == 1 and closed == [True]


def test_health_over_http(tmp_path: Path) -> None:
    from starlette.testclient import TestClient

    app = server(tmp_path).streamable_http_app()
    with TestClient(app) as http:
        answer = http.get("/health")
    assert answer.status_code == 200
    assert answer.json()["status"] == "ok" and answer.json()["server"] == "ingv-shakemap"


def test_options_read_the_command_line_and_the_environment() -> None:
    plain = m.options([], environ={})
    assert (plain.transport, plain.host, plain.port, plain.allowed_host) == (
        "stdio", "127.0.0.1", 8774, [],
    )  # fmt: skip
    env = {
        "INGV_SHAKEMAP_MCP_TRANSPORT": "streamable-http",
        "INGV_SHAKEMAP_MCP_HOST": "0.0.0.0",
        "INGV_SHAKEMAP_MCP_PORT": "9000",
        "INGV_SHAKEMAP_MCP_ALLOWED_HOSTS": "localhost:*, ingv-shakemap-mcp:*",
    }
    args = m.options([], environ=env)
    assert (args.transport, args.host, args.port) == ("streamable-http", "0.0.0.0", 9000)
    assert args.allowed_host == ["localhost:*", "ingv-shakemap-mcp:*"]
    found = m.http_options(args)
    assert found["host"] == "0.0.0.0" and found["port"] == 9000
    assert found["streamable_http_path"] == "/mcp"
    assert found["transport_security"].allowed_hosts == ["localhost:*", "ingv-shakemap-mcp:*"]
    assert "transport_security" not in m.http_options(m.options(["--port", "1"], environ={}))
    assert m.options(["--transport", "streamable-http"], environ={}).transport != "stdio"
