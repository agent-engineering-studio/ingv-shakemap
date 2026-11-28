from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import FakeIngv, as_version

from ingv_shakemap import cli
from ingv_shakemap.facts import RULE_IT


def run(
    capsys: pytest.CaptureFixture[str], *argv: str, ingv: FakeIngv | None = None
) -> tuple[int, Any, str]:
    client = (ingv or FakeIngv()).client()
    code = cli.main(list(argv), client=client)
    out = capsys.readouterr()
    try:
        found = json.loads(out.out)
    except ValueError:
        found = out.out
    return code, found, out.err


def test_places(capsys: pytest.CaptureFixture[str]) -> None:
    code, found, _ = run(capsys, "places", "Amatrice")
    assert code == 0 and found[0]["istat"] == "057002" and found[0]["province"] == "RI"
    code, found, _ = run(capsys, "places", "Castro", "--limit", "2")
    assert code == 0 and len(found) == 2


def test_shaking_as_json_and_as_a_sentence(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    data = ["--data", str(tmp_path)]
    code, found, _ = run(
        capsys, *data, "shaking", "7073641", "--place", "Amatrice", "--radius-km", "20"
    )
    assert code == 0 and found["shakemap"] is True and found["pga_g"] == 0.4858
    assert found["stations_within"] == {"radius_km": 20.0, "count": 7}
    code, text, _ = run(capsys, *data, "shaking", "7073641", "--place", "057002", "--text", "it")
    assert code == 0 and text.startswith("Amatrice, 1 km W Accumoli (RI) (M 6.0): accelerazione")
    assert RULE_IT in text
    code, found, _ = run(
        capsys, *data, "shaking", "7073641", "--lon", "13.2951", "--lat", "42.6266"
    )
    assert code == 0 and found["place"] is None and found["pga_g"] == 0.4858


def test_shaking_without_a_map_stays_json(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, found, _ = run(
        capsys,
        "--data",
        str(tmp_path),
        "shaking",
        "7073641",
        "--place",
        "Amatrice",
        "--text",
        "en",
        ingv=FakeIngv(without=("7073641",)),
    )
    assert code == 0 and found["shakemap"] is False


def test_a_place_must_be_one(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    data = ["--data", str(tmp_path)]
    code, _, err = run(capsys, *data, "shaking", "7073641", "--place", "Castro")
    assert code == 1 and "several municipalities" in err and "Castro (LE)" in err
    code, _, err = run(capsys, *data, "shaking", "7073641", "--place", "Zzyzx")
    assert code == 1 and "no municipality matches" in err
    code, _, err = run(capsys, *data, "shaking", "7073641", "--lon", "13.0")
    assert code == 1 and "--place, or --lon and --lat" in err
    # A name that is also the start of others is that one.
    code, found, _ = run(capsys, *data, "shaking", "8863681", "--place", "Norcia")
    assert code == 0 and found["place"]["istat"] == "054035"
    code, found, _ = run(capsys, *data, "shaking", "47606532", "--place", "Castro (LE)")
    assert code == 0 and found["in_map"] is False


def test_events(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    data = ["--data", str(tmp_path)]
    code, found, _ = run(
        capsys,
        *data,
        "events",
        "--start",
        "2009-01-01",
        "--end",
        "2026-12-01",
        "--min-magnitude",
        "6",
    )
    assert code == 0 and [e["id"] for e in found["events"]] == ["8863681", "7073641", "1895389"]
    code, found, _ = run(
        capsys,
        *data,
        "events",
        "--start",
        "2009-01-01",
        "--end",
        "2026-12-01",
        "--min-magnitude",
        "5",
        "--place",
        "Mirandola",
        "--within-km",
        "30",
    )
    assert code == 0 and [e["id"] for e in found["events"]] == ["772691"]
    code, found, _ = run(
        capsys,
        *data,
        "events",
        "--days",
        "3",
        "--min-magnitude",
        "5",
        "--lon",
        "14.0",
        "--lat",
        "38.5",
    )
    assert code == 0 and found["count"] == 0 and found["within_km"] is None
    code, _, err = run(
        capsys,
        *data,
        "events",
        "--start",
        "2026-12-01",
        "--end",
        "2009-01-01",
        "--min-magnitude",
        "5",
    )
    assert code == 1 and "end must come after start" in err


def test_history(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    code, found, _ = run(
        capsys,
        "--data",
        str(tmp_path),
        "history",
        "--place",
        "Amatrice",
        "--since",
        "2009-01-01",
        "--until",
        "2026-12-01",
        "--min-magnitude",
        "5.5",
        "--within-km",
        "60",
        "--limit",
        "2",
    )
    # The two strongest by magnitude are read (Mw 6.5 and 6.1), not the nearest.
    assert code == 0 and found["strongest"] == "8863681"
    assert [e["event"]["id"] for e in found["events"]] == ["8863681", "1895389"]
    code, found, _ = run(
        capsys,
        "--data",
        str(tmp_path),
        "history",
        "--lon",
        "9",
        "--lat",
        "45",
        "--since",
        "2020-01-01",
        "--min-magnitude",
        "5",
        "--within-km",
        "10",
    )
    assert code == 0 and found["count"] == 0


def test_fetch_versions_and_revision(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    data = ["--data", str(tmp_path)]
    ingv = FakeIngv(without=("1895389",))
    for name, content in as_version("47606532", 4, 0.5).items():
        ingv.replaced[("47606532", name)] = content
    code, found, _ = run(capsys, *data, "fetch", "47606532", "1895389", ingv=ingv)
    assert code == 0
    assert found["47606532"] == {
        "version": 4,
        "versions_held": [4],
        "folder": str(tmp_path / "47606532"),
    }
    assert found["1895389"] == {"version": None, "versions_held": [], "folder": None}
    code, found, _ = run(
        capsys, *data, "revision", "47606532", "--place", "Ustica", "--min-pga-g", "0.01", ingv=ingv
    )
    assert code == 0 and found["compared"] is None
    ingv.replaced.clear()
    code, found, _ = run(
        capsys,
        *data,
        "revision",
        "47606532",
        "--place",
        "Ustica",
        "--place",
        "Palermo",
        "--min-pga-g",
        "0.01",
        ingv=ingv,
    )
    assert code == 0 and found["entered"] == ["Ustica"] and found["versions_held"] == [4, 5]
    code, found, _ = run(capsys, *data, "versions")
    assert code == 0 and found == {"47606532": [4, 5]}
    code, found, _ = run(capsys, *data, "versions", "7073641")
    assert code == 0 and found == {"7073641": []}


def test_check(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    facts = tmp_path / "facts.json"
    facts.write_text(json.dumps({"pga_g": 0.4858, "mmi": 8.5}))
    good = tmp_path / "good.txt"
    good.write_text("Amatrice: 0.486 g, intensity 8.5.")
    code, found, _ = run(capsys, "check", str(good), "--facts", str(facts))
    assert code == 0 and found == {"misquotes": [], "faithful": True}
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO("Amatrice: 48.6 g out of 12."))
    code, found, _ = run(capsys, "check", "-", "--facts", str(facts), "--question", "the 12?")
    assert code == 2 and found["faithful"] is False
    assert [m["fault"] for m in found["misquotes"]] == ["unit"]
    code, _, err = run(capsys, "check", str(tmp_path / "none.txt"), "--facts", str(facts))
    assert code == 1 and "ingv-shakemap:" in err


def test_bad_arguments_are_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        cli.main(["events", "--start", "yesterday", "--min-magnitude", "4"])
    assert stop.value.code == 2 and "not a date" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert capsys.readouterr().out.startswith("ingv-shakemap 0.")


def test_without_a_client_it_opens_its_own(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ingv = FakeIngv()
    monkeypatch.setattr(cli, "IngvClient", ingv.client)
    assert cli.main(["--data", str(tmp_path), "fetch", "7073641"]) == 0
    assert json.loads(capsys.readouterr().out)["7073641"]["version"] == 1
