"""Devolverle al cliente su propio Excel con los precios de una cotización (0235).

Los precios salen siempre de la cotización, que es lo que también se le manda en PDF, y nunca de la hoja como está hoy. Si el archivo es el
mismo con que empezó la hoja, cada precio vuelve a la fila de la que salió; si es otro, a la que dice lo mismo.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import PurePath
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.cotizaciones_de_hoja import (
    CotizacionesDeHoja,
    lineas_de,
)
from obractrl.application.puertos.excel_del_cliente import AbrirExcel, ExcelAbierto
from obractrl.application.puertos.hojas_de_presupuesto import RepositorioHojas
from obractrl.domain.presupuesto.catalogo_del_cliente import leer_catalogo
from obractrl.domain.presupuesto.excel_del_cliente import (
    NINGUNA,
    NUEVA,
    Columna,
    Cotizado,
    Dato,
    Llenado,
    Tabla,
    abrir_tabla,
    elegir_columnas,
    letra_de,
    llenar,
)
from obractrl.domain.presupuesto.hoja import ErrorDeHoja

__all__ = ["ComandoExcelDelCliente", "ExcelDelCliente"]


@dataclass(frozen=True, slots=True)
class ComandoExcelDelCliente:
    cotizacion_id: UUID
    otro: tuple[str, bytes] | None = None
    """El nombre y el contenido de un archivo que no es con el que empezó la hoja."""
    hoja: str | None = None
    columnas: Mapping[Dato, str] = field(default_factory=dict)
    """En qué columna va cada dato, si no es en la que dice su encabezado."""
    nuestras_cantidades: bool = False


@dataclass(frozen=True, slots=True)
class _Plan:
    excel: ExcelAbierto
    tabla: Tabla
    columnas: dict[Dato, Columna]
    llenado: Llenado


class ExcelDelCliente:
    def __init__(self, *, cotizaciones: CotizacionesDeHoja, hojas: RepositorioHojas, abrir: AbrirExcel) -> None:
        self._cotizaciones = cotizaciones
        self._hojas = hojas
        self._abrir = abrir

    async def revisar(self, cmd: ComandoExcelDelCliente) -> dict[str, Any]:
        """En qué columnas iría cada dato y qué no coincide con la cotización. No guarda nada."""
        nombre, cotizacion, plan = await self._planear(cmd)
        r = plan.llenado
        return {
            "archivo": nombre, "hojas": plan.excel.hojas, "hoja": plan.excel.hoja,
            "columnas": [{"letra": letra_de(i), "encabezado": texto or None} for i, texto in sorted(plan.tabla.encabezados.items())],
            **{str(d): NINGUNA if (c := plan.columnas.get(d)) is None else NUEVA if c.es_nueva else letra_de(c.indice) for d in Dato},
            "conceptos": len(plan.tabla.conceptos), "subtotal_cotizado": cotizacion["subtotal"],
            **{campo: getattr(r, campo) for campo in ("con_precio", "ya_traian", "sin_cantidad", "total", "distintas", "sin_precio", "por_completar")},
            "no_estan": [{**asdict(c), "partida": " › ".join(c.ruta) or None} for c in r.no_estan],
        }

    async def llenar(self, cmd: ComandoExcelDelCliente) -> tuple[str, bytes]:
        """Con qué nombre se le devuelve y su contenido."""
        nombre, cotizacion, plan = await self._planear(cmd)
        if not plan.llenado.con_precio:
            raise ErrorDeHoja("Ningún concepto de ese Excel está en la cotización: ¿es el de este cliente?")
        suyo = PurePath(nombre)
        extension = suyo.suffix.lower() if suyo.suffix.lower() in (".xlsx", ".xlsm") else ".xlsx"
        return f"{suyo.stem} - {cotizacion['folio']}{extension}", await asyncio.to_thread(plan.excel.llenar, plan.llenado.celdas)

    async def _planear(self, cmd: ComandoExcelDelCliente) -> tuple[str, dict[str, Any], _Plan]:
        cotizacion = await self._cotizaciones.ver(cmd.cotizacion_id)
        es_el_suyo = False
        if cmd.otro is not None:
            nombre, contenido, hoja = *cmd.otro, cmd.hoja
        else:
            guardado = await self._hojas.archivo_del_cliente(cotizacion["hoja_id"])
            if guardado is None:
                raise ErrorDeHoja("Este presupuesto no empezó con un Excel del cliente: sube el que quieres devolverle con precios.")
            nombre, contenido, hoja = guardado.nombre, guardado.contenido, cmd.hoja or guardado.hoja
            es_el_suyo = hoja == guardado.hoja
        filas = {r["id"]: r.get("fila_cliente") if es_el_suyo else None for r in cotizacion["renglones"]}
        cotizados = [
            Cotizado(x.partida, x.clave, x.descripcion, x.unidad, x.cantidad, x.precio, x.importe, filas[x.id])
            for x in lineas_de(cotizacion["renglones"])
        ]
        # Abrir y recorrer un catálogo grande son segundos: fuera del bucle, para no detener a los demás.
        return nombre, cotizacion, await asyncio.to_thread(self._armar, contenido, hoja, cotizados, cotizacion["iva_pct"], cmd)

    def _armar(
        self, contenido: bytes, hoja: str | None, cotizados: Sequence[Cotizado], iva_pct: Decimal | None, cmd: ComandoExcelDelCliente
    ) -> _Plan:
        excel = self._abrir(contenido, hoja)
        tabla = abrir_tabla(excel.filas, leer_catalogo(excel.filas), combinadas=excel.combinadas, formulas=excel.formulas)
        columnas = elegir_columnas(tabla, cmd.columnas)
        return _Plan(excel, tabla, columnas, llenar(tabla, columnas, cotizados, iva_pct=iva_pct, con_nuestras_cantidades=cmd.nuestras_cantidades))
