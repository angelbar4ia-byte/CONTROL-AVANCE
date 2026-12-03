"""Verifica los conceptos de la instalación de gas (SAL-GAS, REC-GAS) contra los CSV de opus.

No es una prueba de CI (el cerebro no está en el repositorio): se corre a mano cuando cambia el catálogo.

    PYTHONPATH=src python scripts/verificar_gas_contra_csv.py /ruta/cerebro-erp-construccion/1-mundo/opus

Comprueba que (1) cada concepto de la tabla del módulo existe en CATALOGO_DE_MATRICES.csv con su unidad y el comienzo de su descripción, (2) el «desarrollo» de su descripción es el del
módulo, (3) el tubo que dice incluir es el de su APU en ANALISIS_DE_BASICOS_CONCEPTOS.csv (cantidad × metros del rollo: IGS-00014 100 m, HID-00025 25 m), (4) el costo de la matriz es la
suma de su APU (los destajos MOG incluidos), (5) ningún aparato usa una clave anómala que el usuario está revisando (IGAS-02131/02132), (6) la clave provisional EJ-880 no existe en ningún
CSV y (7) cada insumo del concepto nuevo está en CATALOGO_DE_MATERIALES.csv. Sale con código 1 si algo no coincide.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from obractrl.domain.cuantificacion.instalacion_gas import (
    _CONCEPTOS,
    APARATOS,
    CONCEPTOS_NUEVOS,
)

# Rollos del mismo tubo PE-AL-PE de 3/8": metros por unidad de insumo (RLL).
TUBOS = {"IGS-00014": ("pe_al_pe", "3/8", 100.0), "HID-00025": ("pe_al_pe", "3/8", 25.0)}
ANOMALAS = {"IGAS-02131", "IGAS-02132"}


def _filas(carpeta: Path, nombre: str) -> list[dict[str, str]]:
    with (carpeta / f"{nombre}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(carpeta: Path) -> int:
    errores: list[str] = []
    matrices = {r["Clave"]: r for r in _filas(carpeta, "CATALOGO_DE_MATRICES")}
    materiales = {r["Clave"] for r in _filas(carpeta, "CATALOGO_DE_MATERIALES")}
    apu: dict[str, list[dict[str, str]]] = {}
    for r in _filas(carpeta, "ANALISIS_DE_BASICOS_CONCEPTOS"):
        apu.setdefault(r["Clave Padre"], []).append(r)
    for clave, c in _CONCEPTOS.items():
        m = matrices.get(clave)
        if m is None:
            errores.append(f"{clave}: no está en CATALOGO_DE_MATRICES.csv")
            continue
        if m["Unidad"] != c["unidad"]:
            errores.append(f"{clave}: el módulo dice unidad {c['unidad']}, el CSV {m['Unidad']}")
        if not " ".join(m["Descripción"].split()).startswith(c["descripcion"]):
            errores.append(f"{clave}: la descripción del módulo no es el comienzo de la del CSV")
        if clave.startswith("IGAS-01") or clave == "IGAS-03010":
            dado = re.search(r"desarrollo ([\d.]+) mts", m["Descripción"])
            if dado is None or abs(float(dado.group(1)) - c["desarrollo_m"]) > 1e-9:
                errores.append(f"{clave}: el desarrollo del módulo ({c['desarrollo_m']}) no es el de la descripción ({dado.group(1) if dado else 'ninguno'})")
        tubo: dict[tuple[str, str], float] = {}
        for h in apu.get(clave, []):
            if h["Clave Hijo"] in TUBOS:
                material, diametro, factor = TUBOS[h["Clave Hijo"]]
                tubo[(material, diametro)] = tubo.get((material, diametro), 0.0) + round(float(h["Cantidad"]) * factor, 2)
        if {(a, b): round(x, 2) for a, b, x in c["tubo"]} != {k: round(v, 2) for k, v in tubo.items()}:
            errores.append(f"{clave}: el tubo del módulo {c['tubo']} no es el del APU {tubo}")
        # El costo de la matriz es la suma de su APU (cuando tiene APU).
        if apu.get(clave):
            suma = sum(float(h["Importe"].replace("$", "").replace(",", "")) for h in apu[clave])
            costo = float(m["Costo unitario"])
            if abs(suma - costo) > 0.02:
                errores.append(f"{clave}: el APU suma {suma:.2f} y la matriz dice {costo:.2f}")
    usadas = {x for a in APARATOS["gas"].values() for x in (a.get("ranura"), a.get("mueble"), *(v[0] for v in a.get("variantes", ()))) if x}
    if usadas & ANOMALAS:
        errores.append(f"un aparato usa claves en revisión: {sorted(usadas & ANOMALAS)}")
    if usadas - set(_CONCEPTOS):
        errores.append(f"claves de aparatos sin concepto en la tabla: {sorted(usadas - set(_CONCEPTOS))}")
    provisionales = {c["clave"] for c in CONCEPTOS_NUEVOS.values()}
    for csv_ in sorted(carpeta.glob("*.csv")):
        texto = csv_.read_text(encoding="utf-8-sig")
        for p in provisionales:
            if p in texto:
                errores.append(f"{p}: la clave provisional ya existe en {csv_.name}")
    for c in CONCEPTOS_NUEVOS.values():
        if c["insumo"][0] not in materiales:
            errores.append(f"{c['clave']}: su insumo {c['insumo'][0]} no está en CATALOGO_DE_MATERIALES.csv")
    for e in errores:
        print("ERROR", e)
    print(f"{len(_CONCEPTOS)} conceptos verificados; {len(errores)} errores.")
    return 1 if errores else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
