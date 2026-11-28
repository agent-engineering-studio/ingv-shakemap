from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import FakeIngv
from starlette.testclient import TestClient

from app.api import create_app, settings
from ingv_shakemap import Facts, ShakeMapStore, check_text
from ingv_shakemap.facts import RULE_IT

CONFIG = {**settings({}), "since": "2009-01-01", "within_km": 60.0, "min_magnitude": 5.5}


def page(tmp_path: Path, **kw: Any) -> TestClient:
    facts = Facts(FakeIngv(**kw).client(), store=ShakeMapStore(tmp_path), keep=6)
    return TestClient(create_app(facts, {**CONFIG, "limit": kw.get("limit", 6)}))


def test_settings_have_defaults_and_read_the_environment() -> None:
    plain = settings({})
    assert plain["comune"] == "057002" and plain["ente"] == "Scuotimento sismico nel Comune"
    assert (plain["within_km"], plain["min_magnitude"], plain["radius_km"]) == (100.0, 5.0, 20.0)
    assert (plain["since"], plain["limit"], plain["data"]) == ("1985-01-01", 6, None)
    env = {
        "INGV_SHAKEMAP_ENTE": "Comune di Norcia",
        "INGV_SHAKEMAP_COMUNE": "54035",
        "INGV_SHAKEMAP_RADIUS_KM": "10",
        "INGV_SHAKEMAP_LIMIT": "3",
        "INGV_SHAKEMAP_WITHIN_KM": "far",
        "INGV_SHAKEMAP_DATA": "/data/x",
    }
    found = settings(env)
    assert found["ente"] == "Comune di Norcia" and found["comune"] == "054035"
    assert (found["radius_km"], found["limit"], found["within_km"]) == (10.0, 3, 100.0)
    assert found["data"] == "/data/x"
    assert settings({"INGV_SHAKEMAP_COMUNE": "999999"})["comune"] == "057002"


def test_health_config_and_the_page(tmp_path: Path) -> None:
    with page(tmp_path) as http:
        assert http.get("/api/health").json()["status"] == "ok"
        config = http.get("/api/config").json()
        assert config["rule"] == RULE_IT and config["radius_km"] == 20.0 and "data" not in config
        assert "INGV ShakeMap" in config["source"] and "GeoNames" in config["places"]
        home = http.get("/")
        assert home.status_code == 200 and "non è un'allerta" in home.text
        assert home.headers["cache-control"] == "no-cache"
        assert "Nessun testo di questa pagina è scritto da un modello" in home.text


def test_find_and_the_municipality(tmp_path: Path) -> None:
    with page(tmp_path) as http:
        assert http.get("/api/find", params={"q": "A"}).json() == []
        assert http.get("/api/find", params={"q": "Amatr"}).json()[0]["istat"] == "057002"
        assert http.get("/api/comune/057002").json()["name"] == "Amatrice"
        assert http.get("/api/comune/999999").status_code == 404
        assert http.get("/api/comune/Amatrice").status_code == 404


def test_the_earthquakes_around_strongest_first(tmp_path: Path) -> None:
    with page(tmp_path) as http:
        listed = http.get("/api/comune/057002/terremoti").json()
    assert [(e["id"], e["magnitude"]) for e in listed["events"]] == [
        ("8863681", 6.5),
        ("1895389", 6.1),
        ("7073641", 6.0),
    ]
    assert listed["count"] == 3 and listed["limit"] == 6 and listed["within_km"] == 60.0


def test_what_the_town_felt_with_its_sentence_and_stations(tmp_path: Path) -> None:
    with page(tmp_path) as http:
        s = http.get("/api/comune/057002/terremoti/7073641").json()
    assert s["pga_g"] == 0.4858 and s["stations_within"] == {"radius_km": 20.0, "count": 7}
    assert len(s["stations"]) == 7 and s["stations"][0]["id"] == "IT.AMT"
    assert s["text"].startswith("Amatrice, 1 km W Accumoli (RI) (M 6.0): accelerazione")
    facts = {k: v for k, v in s.items() if k not in ("text", "stations")}
    assert check_text(s["text"], facts) == []


def test_no_map_is_an_answer(tmp_path: Path) -> None:
    with page(tmp_path, without=("7073641",)) as http:
        s = http.get("/api/comune/057002/terremoti/7073641").json()
        assert s["shakemap"] is False and "text" not in s
        h = http.get("/api/comune/057002/storia", params={"events": "7073641,8863681"}).json()
    assert h["without_shakemap"] == ["7073641"] and h["count"] == 1


def test_the_history_is_ranked_by_the_library(tmp_path: Path) -> None:
    with page(tmp_path) as http:
        h = http.get(
            "/api/comune/057002/storia", params={"events": "8863681,1895389,7073641,../x"}
        ).json()
        empty = http.get("/api/comune/057002/storia").json()
    assert [(e["event"]["id"], e["rank"]) for e in h["events"]] == [
        ("8863681", 2),
        ("7073641", 1),
        ("1895389", 3),
    ]
    assert h["place"]["name"] == "Amatrice" and h["strongest"] == "7073641"
    assert empty["count"] == 0 and empty["place"]["istat"] == "057002"


def test_an_ingv_failure_is_a_502_the_page_can_show(tmp_path: Path) -> None:
    import httpx

    from ingv_shakemap import IngvClient

    async def no_sleep(_: float) -> None:
        return None

    broken = IngvClient(
        httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(500))),
        sleep=no_sleep,
    )
    with TestClient(create_app(Facts(broken, store=ShakeMapStore(tmp_path)), CONFIG)) as http:
        answer = http.get("/api/comune/057002/terremoti")
    assert answer.status_code == 502 and answer.json()["error"] == "INGV non ha risposto"


def test_without_facts_it_opens_and_closes_its_own_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.api as api

    made = []

    def make() -> Any:
        made.append(FakeIngv().client())
        return made[-1]

    monkeypatch.setattr(api, "IngvClient", make)
    with TestClient(create_app(config={**CONFIG, "data": str(tmp_path)})) as http:
        assert http.get("/api/comune/057002/terremoti/7073641").json()["pga_g"] == 0.4858
        assert http.get("/api/comune/057002/terremoti/8863681").json()["pga_g"] == 0.4517
    assert len(made) == 1 and (tmp_path / "7073641" / "v001" / "grid.xml").is_file()
