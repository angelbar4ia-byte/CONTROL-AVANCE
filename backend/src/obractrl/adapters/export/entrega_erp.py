"""Archivos de la entrega al ERP externo (S6): CSV, JSON y Excel.

Dibuja lo que ya armó `domain.obras.entrega_erp`; **cero aritmética aquí**. Las
tres salidas escriben las mismas filas de texto, así que el contenido (y su hash)
no depende del formato.

* **CSV:** UTF-8 **con BOM** (Excel de Windows lo abre bien sin pedir
  codificación), separador **coma**, fin de línea CRLF y encabezados fijos: los
  nombres de campo del diccionario, en su orden. Un archivo por hoja.
* **JSON:** un solo documento con `esquema_version`, los datos de la entrega, las
  hojas y el diccionario.
* **Excel:** un libro con todas las hojas, `diccionario` y `entrega`.

Los textos que un programa de hojas de cálculo tomaría por fórmula (`=`, `+`, `@`
o tabulador al inicio) llevan un apóstrofo delante en CSV y Excel; en JSON van tal
cual. Los campos numéricos no se tocan (un delta negativo es un número, no una
fórmula).
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from obractrl.domain.obras.entrega_erp import ESQUEMA_VERSION, HOJAS, diccionario_de

__all__ = [
    "CONTENT_TYPE_CSV",
    "CONTENT_TYPE_JSON",
    "CONTENT_TYPE_XLSX",
    "HOJAS_DESCARGABLES",
    "a_csv",
    "a_json",
    "a_xlsx",
    "a_xlsx_de_filas",
    "escribir_hoja",
    "extension_de",
    "hojas_de",
    "nombre_de_archivo",
]

CONTENT_TYPE_CSV: Final = "text/csv; charset=utf-8"
CONTENT_TYPE_JSON: Final = "application/json"
CONTENT_TYPE_XLSX: Final = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

HOJAS_DESCARGABLES: Final = (*HOJAS, "diccionario")
"""Las hojas que se pueden bajar como CSV: las del paquete y su diccionario."""

_BOM: Final = "\ufeff"
_PELIGROSOS: Final = ("=", "+", "@", "\t", "\r")
_COLUMNAS_DEL_DICCIONARIO: Final = (
    "hoja", "campo", "tipo", "obligatorio", "valores", "ejemplo", "descripcion",
)
_TIPOS_NUMERICOS: Final = ("decimal", "entero")


def _proteger(valor: str) -> str:
    """Un apóstrofo delante de lo que una hoja de cálculo ejecutaría como fórmula."""
    return f"'{valor}" if valor.startswith(_PELIGROSOS) else valor


def hojas_de(entrega: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Las filas de cada hoja de la entrega, con las llaves en el orden del esquema.

    `contenido` y `hojas_adicionales` viajan como jsonb, que no conserva el orden de las
    llaves; aquí se reordenan por los campos de cada hoja. Una hoja que la entrega no trae
    (una entrega anterior a que existiera) sale vacía.
    """
    guardadas = {"lineas": entrega["contenido"], **(entrega.get("hojas_adicionales") or {})}
    return {
        nombre: [{c.nombre: f.get(c.nombre, "") for c in hoja.campos} for f in guardadas.get(nombre, [])]
        for nombre, hoja in HOJAS.items()
    }


def _tabla(hoja: str, filas: list[dict[str, str]]) -> tuple[list[str], list[list[str]]]:
    """Encabezados y filas de una hoja; `diccionario` es la descripción de los campos."""
    if hoja == "diccionario":
        # El diccionario describe todas las hojas del paquete.
        registros = [{"hoja": nombre, **r} for nombre in HOJAS for r in diccionario_de(nombre)]
        return list(_COLUMNAS_DEL_DICCIONARIO), [
            [_proteger(str(r[c])) for c in _COLUMNAS_DEL_DICCIONARIO] for r in registros
        ]
    campos = HOJAS[hoja].campos
    nombres = [c.nombre for c in campos]
    protegido = {c.nombre: c.tipo not in _TIPOS_NUMERICOS for c in campos}
    return nombres, [
        [_proteger(f.get(n, "")) if protegido[n] else f.get(n, "") for n in nombres]
        for f in filas
    ]


def a_csv(hoja: str, filas: list[dict[str, str]]) -> bytes:
    """Una hoja como CSV UTF-8 con BOM, coma y CRLF."""
    encabezados, cuerpo = _tabla(hoja, filas)
    salida = io.StringIO(newline="")
    escritor = csv.writer(salida, delimiter=",", quotechar='"', lineterminator="\r\n")
    escritor.writerow(encabezados)
    escritor.writerows(cuerpo)
    return (_BOM + salida.getvalue()).encode("utf-8")


def _encabezado(entrega: dict[str, Any]) -> dict[str, Any]:
    generado_en = entrega["generado_en"]
    return {
        "numero": entrega["numero"],
        "id": str(entrega["id"]),
        "obra": entrega["obra_clave"],
        "generado_en": generado_en.isoformat() if isinstance(generado_en, datetime) else str(generado_en),
        "generado_por": entrega.get("generado_por_nombre") or "",
        "filtros": entrega["filtros"],
        "filas": entrega["filas"],
        "filas_reexportadas": entrega["filas_reexportadas"],
        "hash_contenido": entrega["hash_contenido"],
        "algoritmo_hash": "sha256 del contenido canónico (esquema y, de cada hoja, campos y filas en orden)",
        "filas_por_hoja": {nombre: len(f) for nombre, f in hojas_de(entrega).items()},
        "nota": entrega.get("nota") or "",
    }


def a_json(entrega: dict[str, Any]) -> bytes:
    """El paquete completo: entrega, hojas y diccionario."""
    por_hoja = hojas_de(entrega)
    paquete = {
        "esquema_version": entrega["esquema_version"],
        "entrega": _encabezado(entrega),
        "hojas": {
            nombre: {
                "descripcion": hoja.descripcion,
                "campos": [c.nombre for c in hoja.campos],
                "filas": por_hoja[nombre],
            }
            for nombre, hoja in HOJAS.items()
        },
        "diccionario": {nombre: diccionario_de(nombre) for nombre in HOJAS},
    }
    return json.dumps(paquete, ensure_ascii=False, indent=2).encode("utf-8")


def escribir_hoja(hoja_xlsx: Any, encabezados: Sequence[str], cuerpo: Sequence[Sequence[str]]) -> None:
    """Encabezado en negrita, panel congelado y anchos de columna; el cuerpo ya viene como texto.

    Lo comparten la entrega al ERP (S6) y la ingeniería para compras (S4).
    """
    hoja_xlsx.append(list(encabezados))
    for celda in hoja_xlsx[1]:
        celda.font = Font(bold=True)
        celda.alignment = Alignment(vertical="top")
    for fila in cuerpo:
        hoja_xlsx.append(list(fila))
    hoja_xlsx.freeze_panes = "A2"
    for i, titulo in enumerate(encabezados, start=1):
        ancho = max(len(titulo), *(len(f[i - 1]) for f in cuerpo)) if cuerpo else len(titulo)
        hoja_xlsx.column_dimensions[hoja_xlsx.cell(row=1, column=i).column_letter].width = min(
            max(ancho + 2, 10), 60
        )


def a_xlsx_de_filas(hojas: Mapping[str, tuple[Sequence[str], Sequence[Sequence[str]]]]) -> bytes:
    """Un libro con una hoja por entrada: `{nombre: (encabezados, filas de texto)}`."""
    libro = Workbook()
    primera = libro.active
    assert primera is not None  # noqa: S101 — Workbook() siempre crea una hoja
    for i, (nombre, (encabezados, cuerpo)) in enumerate(hojas.items()):
        hoja_xlsx = primera if i == 0 else libro.create_sheet(nombre)
        hoja_xlsx.title = nombre
        escribir_hoja(hoja_xlsx, encabezados, cuerpo)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def a_xlsx(entrega: dict[str, Any]) -> bytes:
    """Libro con todas las hojas del paquete, el `diccionario` y los datos de la `entrega`."""
    libro = Workbook()
    primera = libro.active
    assert primera is not None  # noqa: S101 — Workbook() siempre crea una hoja
    negrita = Font(bold=True)

    por_hoja = hojas_de(entrega)
    for i, nombre in enumerate(HOJAS):
        hoja_xlsx = primera if i == 0 else libro.create_sheet(nombre)
        hoja_xlsx.title = nombre
        encabezados, cuerpo = _tabla(nombre, por_hoja[nombre])
        escribir_hoja(hoja_xlsx, encabezados, cuerpo)

    encabezados, cuerpo = _tabla("diccionario", [])
    escribir_hoja(libro.create_sheet("diccionario"), encabezados, cuerpo)

    datos = libro.create_sheet("entrega")
    for clave, valor in {"esquema_version": entrega["esquema_version"], **_encabezado(entrega)}.items():
        datos.append([clave, _proteger(json.dumps(valor, ensure_ascii=False) if isinstance(valor, dict) else str(valor))])
    datos.column_dimensions["A"].width = 22
    datos.column_dimensions["B"].width = 80
    for celda in datos["A"]:
        celda.font = negrita

    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def extension_de(formato: str) -> str:
    return {"csv": "csv", "json": "json", "xlsx": "xlsx"}[formato]


def nombre_de_archivo(entrega: dict[str, Any], formato: str, hoja: str = "lineas") -> str:
    """`entrega-erp-FRESNO-01-0012-v1.0-lineas.csv`: lleva obra, número, esquema y hoja."""
    obra = re.sub(r"[^A-Za-z0-9]+", "-", str(entrega["obra_clave"])).strip("-") or "obra"
    version = str(entrega.get("esquema_version") or ESQUEMA_VERSION)
    sufijo = f"-{hoja}" if formato == "csv" else ""
    return f"entrega-erp-{obra}-{int(entrega['numero']):04d}-v{version}{sufijo}.{extension_de(formato)}"
