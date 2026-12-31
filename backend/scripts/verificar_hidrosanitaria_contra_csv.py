"""Verifica los conceptos de la instalación hidrosanitaria (SAL-HID, SAL-SAN, REC-HID, REC-SAN) contra los CSV de opus.

No es una prueba de CI (el cerebro no está en el repositorio): se corre a mano cuando cambia el catálogo.

    PYTHONPATH=src python scripts/verificar_hidrosanitaria_contra_csv.py /ruta/cerebro-erp-construccion/1-mundo/opus

Comprueba que (1) cada concepto de la tabla del módulo existe en CATALOGO_DE_MATRICES.csv con su unidad y el comienzo de su descripción, (2) el tubo que dice incluir es el de su
APU en ANALISIS_DE_BASICOS_CONCEPTOS.csv (CPVC en metros; el sanitario en TMO × 6 m), (3) ningún aparato usa una clave anómala que el usuario está revisando y (4) las claves
provisionales EJ-870…878 no existen en ningún CSV y (5) el insumo de cada concepto nuevo está en CATALOGO_DE_MATERIALES.csv, y el tubo de PVC HD de 3/4" (EJ-878, que va sin
insumo) sigue sin estar: el día que aparezca, avisa. Sale con código 1 si algo no coincide.
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from obractrl.domain.cuantificacion.instalacion_hidrosanitaria import (
    _CONCEPTOS,
    APARATOS,
    CONCEPTOS_NUEVOS,
)

TUBOS = {
    "HID-00024": ("cpvc", "1/2", 1.0), "HID-00023": ("cpvc", "3/4", 1.0), "HID-00022": ("cpvc", "1", 1.0),
    "SAN-00021": ("pvc", "2", 6.0), "SAN-00020": ("pvc", "3", 6.0), "SAN-00019": ("pvc", "4", 6.0), "SAN-00018": ("pvc", "6", 6.0), "HID-00061": ("pvc_hd", "1/2", 6.0),
}
ANOMALAS = {"IHD-02050", "ISN-02050", "ISN-02061", "ISN-02001", "ISN-02002", "ISN-02003", "ISN-02004", "ISN-02005", "IHD-02202", "IHD-02203"}


def _es_tubo_hd_de_tres_cuartos(descripcion: str) -> bool:
    """El de 1/2" es «TUBO HD 1/2 CED 40 NL»: el de 3/4" se reconoce igual (también como tubo hidráulico de PVC)."""
    return bool(re.search(r"\bTUBO\b", descripcion, re.IGNORECASE) and re.search(r"\b(HD|PVC HIDR\w*)\b", descripcion, re.IGNORECASE) and "3/4" in descripcion)


def _filas(carpeta: Path, nombre: str) -> list[dict[str, str]]:
    with (carpeta / f"{nombre}.csv").open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main(carpeta: Path) -> int:
    errores: list[str] = []
    matrices = {r["Clave"]: r for r in _filas(carpeta, "CATALOGO_DE_MATRICES")}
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
        tubo: dict[tuple[str, str], float] = {}
        for h in apu.get(clave, []):
            if h["Clave Hijo"] in TUBOS:
                material, diametro, factor = TUBOS[h["Clave Hijo"]]
                tubo[(material, diametro)] = tubo.get((material, diametro), 0.0) + round(float(h["Cantidad"]) * factor, 2)
        if {(a, b): round(x, 2) for a, b, x in c["tubo"]} != {k: round(v, 2) for k, v in tubo.items()}:
            errores.append(f"{clave}: el tubo del módulo {c['tubo']} no es el del APU {tubo}")
    usadas = {x for ap in APARATOS.values() for a in ap.values() for x in (a.get("salida"), a.get("ranura"), a.get("mueble"), *(v[0] for v in a.get("variantes", ())))} - {None}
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
    materiales = {r["Clave"]: " ".join(r["Descripción"].split()) for r in _filas(carpeta, "CATALOGO_DE_MATERIALES")}
    for c in CONCEPTOS_NUEVOS.values():
        if c["insumo"] is not None and c["insumo"][0] not in materiales:
            errores.append(f"{c['clave']}: su insumo {c['insumo'][0]} no está en CATALOGO_DE_MATERIALES.csv")
    if CONCEPTOS_NUEVOS[("sanitaria", "3/4")]["insumo"] is None:
        for clave, descripcion in materiales.items():
            if _es_tubo_hd_de_tres_cuartos(descripcion):
                errores.append(f"EJ-878 va sin insumo y el catálogo ya trae {clave} «{descripcion}»: revisa si es su tubo")
    for e in errores:
        print("ERROR", e)
    print(f"{len(_CONCEPTOS)} conceptos verificados; {len(errores)} errores.")
    return 1 if errores else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
