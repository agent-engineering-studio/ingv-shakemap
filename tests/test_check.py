from __future__ import annotations

from typing import Any

import pytest

from ingv_shakemap import Misquote, check_text
from ingv_shakemap.check import facts_of, parse_number

FACTS: dict[str, Any] = {
    "event": {"description": "4 km NE Norcia (PG)", "magnitude": 6.5, "epicentre_km": 27.3},
    "in_map": True,
    "pga_g": 0.4858,
    "pga_low_g": 0.2811,
    "pga_high_g": 0.8397,
    "range_pct": 68,
    "pgv_cm_s": 29.88,
    "mmi": 8.5,
    "nearest_station": {"distance_km": 1.0, "recorded_pga_g": 0.8678},
    "stations_recording": 1362,
    "vs30_m_s": 523.9,
    "missing": None,
    "runs": [1, 2],
}


def faults(text: str, **kw: Any) -> list[tuple[str, str]]:
    return [(m.text, m.fault) for m in check_text(text, FACTS, **kw)]


def test_facts_carry_the_unit_their_key_names() -> None:
    found = {path: (value, unit) for path, value, unit in facts_of(FACTS)}
    assert found["pga_g"] == (0.4858, "g")
    assert found["pgv_cm_s"] == (29.88, "cm/s")
    assert found["event.epicentre_km"] == (27.3, "km")
    assert found["vs30_m_s"] == (523.9, "m/s")
    assert found["range_pct"] == (68.0, "%")
    assert found["mmi"] == (8.5, None) and found["runs.1"] == (2.0, None)
    assert "in_map" not in found and "missing" not in found


def test_a_faithful_text_has_no_fault() -> None:
    text = (
        "The map estimates 0.486 g (68 % of the cases between 0.28 g and 0.84 g), "
        "29.9 cm/s, intensity 8.5, 27.3 km from the epicentre of the M 6.5 earthquake. "
        "A station 1.0 km away recorded 0.868 g; 1,400 stations recorded."
    )
    assert check_text(text, FACTS) == []


def test_fewer_decimals_and_round_numbers_are_faithful() -> None:
    assert faults("0.5 g, 0.49 g, 30 cm/s, 27 km, 1,362 stations, about 1,400") == []


def test_percent_of_g_is_the_same_fact_a_hundred_times_the_number() -> None:
    assert faults("48.6 %g, that is 0.486 g; 48.58 %g; 49 %g") == []
    assert faults("48,6 per cento di g") == []


def test_the_unit_trap_is_a_unit_fault_either_way() -> None:
    assert faults("0.486 %g") == [("0.486 %g", "unit")]
    assert faults("48.6 g") == [("48.6 g", "unit")]
    found = check_text("48.6 g", FACTS)
    assert found == [Misquote("48.6 g", "g", "unit", "pga_g = 0.4858 g")]


def test_a_fact_of_another_unit_is_a_unit_fault() -> None:
    assert faults("29.88 km") == [("29.88 km", "unit")]
    assert faults("27.3 cm/s") == [("27.3 cm/s", "unit")]


def test_rounded_and_invented() -> None:
    assert faults("0.48 g") == [("0.48 g", "rounded")]
    assert faults("27.4 km") == [("27.4 km", "rounded")]
    assert faults("3.2 g and 77 km") == [("3.2 g", "invented"), ("77 km", "invented")]
    found = check_text("0.48 g", FACTS)
    assert found[0].nearest == "pga_g = 0.4858 g"


def test_dates_times_and_the_question_are_not_checked() -> None:
    assert faults("On 30 October 2016 at 06:40, 2016-10-30T06:40:17Z, 30/10/2016, in 2016.") == []
    assert faults("Of the 12 municipalities", question="our 12 municipalities") == []
    assert faults("Of the 12 municipalities") == [("12", "invented")]


def test_numbers_of_a_name_among_the_facts_are_not_invented() -> None:
    assert faults("4 km NE Norcia (PG)") == []
    assert faults("5 km NE Norcia") == [("5 km", "invented")]


def test_a_number_without_a_unit_matches_any_fact() -> None:
    # The stated limit: the check does not know what the number is said of.
    assert faults("intensity 8.5, magnitude 6.5, and 68") == []
    assert faults("intensity 7.9") == [("7.9", "invented")]


@pytest.mark.parametrize(
    ("token", "value", "decimals"),
    [
        ("1,603", 1603.0, 0),
        ("2,5", 2.5, 1),
        ("0.506", 0.506, 3),
        ("1.603,5", 1603.5, 1),
        ("1.234.567", 1234567.0, 0),
        ("−0.3", -0.3, 1),  # noqa: RUF001
        ("1,234.5", 1234.5, 1),
    ],
)
def test_numbers_as_people_write_them(token: str, value: float, decimals: int) -> None:
    assert parse_number(token) == (value, decimals)
