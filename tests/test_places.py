from __future__ import annotations

from ingv_shakemap import Place, find_place, places


def test_the_list_is_every_italian_municipality() -> None:
    found = places()
    assert len(found) == 7896
    assert len({p.istat for p in found}) == 7896
    assert all(len(p.istat) == 6 and p.istat.isdigit() for p in found)
    assert all(6.0 < p.longitude < 19.0 and 35.0 < p.latitude < 47.5 for p in found)
    assert len({p.region for p in found}) == 20
    assert places() is found  # read once


def test_a_name_gives_the_town_of_the_municipality() -> None:
    (amatrice,) = find_place("Amatrice")
    assert amatrice == Place("057002", "Amatrice", "RI", "Lazio", 13.2951, 42.6266, 2484)
    assert find_place("057002") == [amatrice] == find_place("57002")


def test_exact_names_first_then_the_most_populous() -> None:
    assert find_place("Roma", limit=3)[0].name == "Roma"
    assert find_place("l aquila")[0].istat == "066049"
    assert find_place("CEFALU")[0].name == "Cefalù"
    names = [p.name for p in find_place("reggio", limit=3)]
    assert names[0].startswith("Reggio") and "Correggio" not in names[:2]


def test_the_province_tells_two_namesakes_apart() -> None:
    both = find_place("Castro")
    assert {p.province for p in both if p.name == "Castro"} == {"BG", "LE"}
    assert [p.province for p in find_place("Castro (LE)")] == ["LE"]
    assert [p.province for p in find_place("Castro BG")] == ["BG"]


def test_nothing_matches_nothing() -> None:
    assert find_place("") == [] and find_place("   ") == []
    assert find_place("Zzyzx") == [] and find_place("999999") == []
