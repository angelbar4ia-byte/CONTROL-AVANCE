"""Los archivos que sube un usuario, leídos con un tope de bytes antes de que nada los toque, y los que descarga."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import quote

from fastapi import HTTPException, Response, UploadFile, status

from obractrl.adapters.excel.lector import LIMITES
from obractrl.adapters.export.pdf import CONTENT_TYPE_PDF, MotorDePdfNoDisponible
from obractrl.adapters.export.xlsx_insumos import CONTENT_TYPE_XLSX

__all__ = [
    "CONTENT_TYPE_XLSM", "RESPUESTAS_DE_ARCHIVO", "Formato", "entregar_archivo", "entregar_su_excel", "leer_con_tope", "nombre_de",
]

Formato = Literal["pdf", "xlsx"]
RESPUESTAS_DE_ARCHIVO: dict[int | str, dict[str, Any]] = {
    200: {"content": {CONTENT_TYPE_PDF: {}, CONTENT_TYPE_XLSX: {}}, "description": "El archivo."},
    503: {"description": "El servidor no tiene con qué generar PDF."},
}
CONTENT_TYPE_XLSM = "application/vnd.ms-excel.sheet.macroEnabled.12"


async def entregar_archivo(armar: Callable[[], bytes], *, nombre: str, formato: Formato) -> Response:
    try:
        # Uno largo tarda segundos en maquetarse: fuera del bucle, para no detener a los demás.
        contenido = await asyncio.to_thread(armar)
    except MotorDePdfNoDisponible as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return Response(
        content=contenido,
        media_type=CONTENT_TYPE_PDF if formato == "pdf" else CONTENT_TYPE_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{_solo_ascii(nombre)}.{formato}"'},
    )


def _solo_ascii(nombre: str) -> str:
    """La cabecera no admite otra cosa, y el nombre puede traer la clave de un concepto o lo que escribió un cliente."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", nombre).strip("-") or "archivo"


def entregar_su_excel(nombre: str, contenido: bytes) -> Response:
    """El de un cliente, con el nombre que él le puso: los acentos y los espacios van codificados aparte."""
    return Response(
        content=contenido,
        media_type=CONTENT_TYPE_XLSM if nombre.endswith(".xlsm") else CONTENT_TYPE_XLSX,
        headers={"Content-Disposition": f"attachment; filename=\"{_solo_ascii(nombre)}\"; filename*=UTF-8''{quote(nombre, safe='')}"},
    )


def nombre_de(archivo: UploadFile) -> str:
    return (archivo.filename or "").strip()[:200] or "sin nombre.xlsx"


async def leer_con_tope(archivo: UploadFile) -> bytes:
    """Lee el archivo en trozos, cortando en cuanto pasa el tope.

    `await archivo.read()` sin argumento traería el cuerpo completo a memoria
    antes de poder medirlo: con un archivo de varios GB eso es el ataque, no
    la defensa. Aquí se corta en el trozo que cruza el límite.
    """
    tope = LIMITES.bytes_maximos
    trozos: list[bytes] = []
    leidos = 0
    while trozo := await archivo.read(1024 * 1024):
        leidos += len(trozo)
        if leidos > tope:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=(
                    f"El archivo excede el máximo de "
                    f"{tope // 1024 // 1024} MB por carga."
                ),
            )
        trozos.append(trozo)
    return b"".join(trozos)
