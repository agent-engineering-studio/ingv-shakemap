from __future__ import annotations

import ast
from pathlib import Path

import ingv_shakemap

SRC = Path(ingv_shakemap.__file__).parent

#: Sister libraries, Limen and limen-core. limen-core pins all of them: if one
#: imported another, it would get a circular dependency and pins in conflict.
FORBIDDEN = {
    "copernicus_ems",
    "dpc_radar",
    "effis_client",
    "egms_client",
    "firms_client",
    "fwi_chain",
    "glofas_ewds",
    "ispra_idrogeo",
    "limen",
    "limen_core",
    "rainfall_thresholds",
}


def test_version_is_exposed() -> None:
    assert ingv_shakemap.__version__


def test_the_package_imports_no_sister_library() -> None:
    found = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            found += [f"{path.name}: {n}" for n in names if n.split(".")[0] in FORBIDDEN]
    assert found == []
