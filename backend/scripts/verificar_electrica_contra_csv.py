"""Verifica los conceptos de la instalación eléctrica (SAL-ELE, REC-DUC, REC-CAB) contra los CSV de opus.

No es una prueba de CI (el cerebro no está en el repositorio): se corre a mano cuando cambia el catálogo.

    PYTHONPATH=src python scripts/verificar_electrica_contra_csv.py /ruta/cerebro-erp-construccion/1-mundo/opus

Comprueba que (1) cada concepto de la tabla del módulo existe en CATALOGO_DE_MATRICES.csv con su unidad y el comienzo de su descripción, (2) el ducto y el cable que dice incluir son los
de su APU en ANALISIS_DE_BASICOS_CONCEPTOS.csv (ducto y cable en rollo de 100 m, poliflex en pieza de 50 m, por metro tal cual), (3) ningún aparato usa una clave anómala que el usuario
está revisando, (4) el insumo de cada concepto nuevo por ml existe en CATALOGO_DE_MATERIALES.csv con la unidad que dice el módulo y (5) las claves provisionales EJ-890…898 no existen en
ningún CSV. Sale con código 1 si algo no coincide. Aparte, lista las diferencias entre el «desarrollo» de la descripción y los metros del APU (anomalías para el usuario).
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from obractrl.domain.cuantificacion.instalacion_electrica import (
    _CONCEPTOS,
    APARATOS,
    CABLES,
    CONCEPTOS_NUEVOS,
    DUCTOS,
)

PROHIBIDAS = {"IEC-02020", "IEC-01070", "IEC-00110", "IEC-00120", "IEC-00410", "IEC-00710"}


def _filas(carpeta: Path, nombre: str) -> list[dict[str, str]]:
    with (carpeta / f"{nombre}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(carpeta: Path) -> int:
    errores: list[str] = []
    matrices = {r["Clave"]: r for r in _filas(carpeta, "CATALOGO_DE_MATRICES")}
    materiales = {r["Clave"]: r for r in _filas(carpeta, "CATALOGO_DE_MATERIALES")}
    apu: dict[str, list[dict[str, str]]] = {}
    for r in _filas(carpeta, "ANALISIS_DE_BASICOS_CONCEPTOS"):
        apu.setdefault(r["Clave Padre"], []).append(r)
    diferencias: list[str] = []
    for clave, c in _CONCEPTOS.items():
        m = matrices.get(clave)
        if m is None:
            errores.append(f"{clave}: no está en CATALOGO_DE_MATRICES.csv")
            continue
        if m["Unidad"] != c["unidad"]:
            errores.append(f"{clave}: el módulo dice unidad {c['unidad']}, el CSV {m['Unidad']}")
        if not " ".join(m["Descripción"].split()).startswith(c["descripcion"]):
            errores.append(f"{clave}: la descripción del módulo no es el comienzo de la del CSV")
        tubo: dict[tuple[str, str], float] = {}
        for h in apu.get(clave, []):
            for tabla in (DUCTOS, CABLES):
                if h["Clave Hijo"] in tabla:
                    material, diametro, factor = tabla[h["Clave Hijo"]]
                    tubo[(material, diametro)] = tubo.get((material, diametro), 0.0) + round(float(h["Cantidad"]) * factor, 2)
        if {(a, b): round(x, 2) for a, b, x in c["tubo"]} != {k: round(v, 2) for k, v in tubo.items()}:
            errores.append(f"{clave}: el ducto/cable del módulo {c['tubo']} no es el del APU {tubo}")
        dicho = re.search(r"desarrollo\s+de\s+([\d.]+)\s*m", m["Descripción"])
        ducto = sum(x for (mat, _), x in tubo.items() if mat != "cable")
        if dicho and abs(float(dicho.group(1)) - ducto) > 0.01:
            diferencias.append(f"{clave}: la descripción dice {dicho.group(1)} m y el APU trae {ducto:g} m de ducto")
    usadas = {x for ap in APARATOS.values() for x in (ap["ranura"], *(v[0] for v in ap["variantes"]), *(y for t in ap["tipos"] for y in (t[2], t[3]))) if x}
    if usadas & PROHIBIDAS:
        errores.append(f"un aparato usa claves en revisión: {sorted(usadas & PROHIBIDAS)}")
    if usadas - set(_CONCEPTOS):
        errores.append(f"claves de aparatos sin concepto en la tabla: {sorted(usadas - set(_CONCEPTOS))}")
    for (elemento, variante), c in CONCEPTOS_NUEVOS.items():
        clave, _, unidad, _ = c["insumo"]
        mat = materiales.get(clave)
        if mat is None:
            errores.append(f"{c['clave']} ({elemento} {variante}): el insumo {clave} no está en CATALOGO_DE_MATERIALES.csv")
        elif mat["Unidad"] != unidad:
            errores.append(f"{c['clave']}: el insumo {clave} es {mat['Unidad']} en el CSV y el módulo dice {unidad}")
    provisionales = {c["clave"] for c in CONCEPTOS_NUEVOS.values()}
    for csv_ in sorted(carpeta.glob("*.csv")):
        texto = csv_.read_text(encoding="utf-8-sig")
        for p in provisionales:
            if p in texto:
                errores.append(f"{p}: la clave provisional ya existe en {csv_.name}")
    for e in errores:
        print("ERROR", e)
    for d in diferencias:
        print("ANOMALÍA (para el usuario)", d)
    print(f"{len(_CONCEPTOS)} conceptos verificados; {len(errores)} errores; {len(diferencias)} diferencias descripción/APU.")
    return 1 if errores else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
