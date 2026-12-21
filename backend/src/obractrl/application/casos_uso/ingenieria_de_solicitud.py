"""Casos de uso de la ingeniería para compras de una solicitud de cambio (S4, D-660).

Al autorizar, `CalcularIngenieriaDeSolicitud` calcula la ingeniería de **lo
adicional** (el delta autorizado) y guarda dos salidas: la lista de insumos y la
requisición por proveedor (borrador). Ninguna escribe en un ERP: eso es S6.

## Idempotente y recalculable

`recalcular` parte solo de lo ya guardado —las líneas autorizadas y su delta
congelado— y **reemplaza** el resultado: correrlo dos veces deja lo mismo, los
folios de las requisiciones no se queman, y si una línea dejó de estar autorizada
sus insumos salen de la lista y de la requisición.

## Lo que no inventa

Una línea fuera de catálogo no tiene composición: aparece con su concepto y su
importe, sin insumos. Un concepto sin APU cargado tampoco inventa insumos: se
reporta como `sin_composicion`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from obractrl.application.casos_uso.calcular_cpu import componentes_por_clave
from obractrl.application.casos_uso.gestionar_control_cambio import (
    ControlDeCambioNoResoluble,
)
from obractrl.domain.catalogos.apu import ErrorDeAPU, ExplosionCalculada, explotar
from obractrl.domain.obras.control_cambio import TipoControlCambio
from obractrl.domain.obras.ingenieria_de_solicitud import (
    InsumoCalculado,
    InsumoDelCatalogo,
    LineaAutorizada,
    agrupar_requisiciones,
    calcular_insumos_de_linea,
    cantidad_adicional,
    motivo_sin_insumos,
)
from obractrl.domain.shared.diccionario import TipoHijoExplosion

__all__ = [
    "CalcularIngenieriaDeSolicitud",
    "ConsultarIngenieriaDeSolicitud",
    "FijarProveedorDeInsumo",
    "IngenieriaDeSolicitud",
    "RecalcularIngenieriaDeSolicitud",
    "SolicitudSinIngenieria",
]

_CERO = Decimal(0)


class SolicitudSinIngenieria(ControlDeCambioNoResoluble):
    """La solicitud no existe, está fuera de tu alcance o aún no se resuelve."""


@dataclass(frozen=True, slots=True)
class IngenieriaDeSolicitud:
    """Lo que se lee: la lista, las requisiciones y lo que no produjo insumos."""

    solicitud_id: UUID
    obra_id: UUID
    obra_clave: str
    estatus: str
    orden_cambio: str | None
    insumos: list[dict[str, Any]]
    requisiciones: list[dict[str, Any]]
    lineas_sin_insumos: list[dict[str, Any]]


class CalcularIngenieriaDeSolicitud:
    """Calcula y guarda la ingeniería de lo autorizado. No abre unidad de trabajo:
    quien lo llama pone la transacción (autorizar la comparte)."""

    def __init__(self, *, solicitudes, ingenieria, conceptos) -> None:
        self._solicitudes = solicitudes
        self._ingenieria = ingenieria
        self._conceptos = conceptos

    async def congelar_deltas(self, lineas: list[dict[str, Any]]) -> None:
        """Guarda el delta de cada línea que se va a autorizar, **antes** de que el
        control de cambio suba el techo: después ya no se puede reconstruir.

        `lineas` son las filas de `lineas_de` con la `cantidad` que se va a firmar."""
        for ln in lineas:
            techo = ln.get("cant_autorizada")
            if techo is None:
                techo = ln.get("cant_base")
            delta = cantidad_adicional(
                tipo=TipoControlCambio(str(ln["tipo"])),
                cantidad=Decimal(str(ln["cantidad"])),
                techo_vigente=Decimal(str(techo)) if techo is not None else None,
            )
            await self._ingenieria.fijar_cantidad_adicional(ln["id"], delta)

    async def recalcular(self, solicitud_id: UUID) -> None:
        solicitud = await self._solicitudes.obtener(solicitud_id)
        if solicitud is None or str(solicitud["estatus"]) in ("borrador", "solicitada"):
            raise SolicitudSinIngenieria(
                f"La solicitud {solicitud_id} no existe, no es tuya, o aún no la "
                f"resuelve Control: no hay ingeniería que calcular."
            )
        obra_id = UUID(str(solicitud["obra_id"]))
        filas = await self._ingenieria.lineas_autorizadas(solicitud_id)
        lineas = [_linea_autorizada(f) for f in filas]

        explosiones = await self._explosiones(
            {str(f["concepto_id"]) for f in filas if f.get("concepto_id")}
        )
        insumos_por_linea: list[tuple[LineaAutorizada, ExplosionCalculada | None]] = [
            (ln, explosiones.get(ln.concepto_clave or "")) for ln in lineas
        ]
        claves = sorted(
            {
                r.referencia
                for _, e in insumos_por_linea
                if e is not None
                for r in e.lineas
                if r.tipo_hijo is TipoHijoExplosion.INSUMO
            }
        )
        catalogo = {
            str(f["clave"]): InsumoDelCatalogo(
                insumo_id=str(f["id"]),
                clave=str(f["clave"]),
                descripcion=str(f["descripcion"]),
                unidad=f.get("unidad"),
                tipo=str(f["tipo"]),
                costo=Decimal(str(f["costo"] or 0)),
                proveedor_sugerido=f.get("proveedor_sugerido"),
            )
            for f in await self._ingenieria.insumos_por_clave(claves)
        }

        todos: list[InsumoCalculado] = []
        for linea, explosion in insumos_por_linea:
            insumos, _ = calcular_insumos_de_linea(linea, explosion, catalogo)
            todos.extend(insumos)

        await self._ingenieria.reemplazar_insumos(solicitud_id, obra_id, todos)
        await self._ingenieria.sincronizar_requisiciones(
            solicitud_id,
            obra_id,
            solicitud.get("orden_cambio"),
            agrupar_requisiciones(todos),
        )

    async def _explosiones(self, concepto_ids: set[str]) -> dict[str, ExplosionCalculada]:
        """Explota de una pasada los conceptos de las líneas, igual que los insumos
        programados: composición viva o de la versión vigente (§10.8). Un concepto cuyo
        APU tiene un ciclo se omite y sale como `sin_composicion`; no tumba lo demás."""
        if not concepto_ids:
            return {}
        crudas = await self._conceptos.composicion_recursiva_de(
            sorted(UUID(c) for c in concepto_ids)
        )
        composiciones, costos = componentes_por_clave(crudas)
        salida: dict[str, ExplosionCalculada] = {}
        for clave in composiciones:
            try:
                salida[clave] = explotar(
                    clave, composiciones=composiciones, costos_insumo=costos
                )
            except ErrorDeAPU:
                continue
        return salida


def _linea_autorizada(fila: dict[str, Any]) -> LineaAutorizada:
    delta = fila.get("cantidad_adicional")
    precio = fila.get("precio_autorizado")
    return LineaAutorizada(
        linea_id=str(fila["id"]),
        tipo=TipoControlCambio(str(fila["tipo"])),
        cantidad_adicional=Decimal(str(delta)) if delta is not None else None,
        concepto_clave=fila.get("concepto_clave"),
        descripcion=fila.get("descripcion"),
        precio_autorizado=Decimal(str(precio)) if precio is not None else None,
    )


class RecalcularIngenieriaDeSolicitud:
    """`POST /solicitudes-cambio/{id}/ingenieria/recalcular`: vuelve a calcular con lo
    que el catálogo dice hoy (un APU o un proveedor que cambió). Reemplaza, no suma."""

    def __init__(self, *, calculo: CalcularIngenieriaDeSolicitud, uow) -> None:
        self._calculo = calculo
        self._uow = uow

    async def ejecutar(self, solicitud_id: UUID) -> None:
        async with self._uow:
            await self._calculo.recalcular(solicitud_id)
            await self._uow.commit()


class ConsultarIngenieriaDeSolicitud:
    """`GET /solicitudes-cambio/{id}/ingenieria`: solo lee lo ya guardado."""

    def __init__(self, *, solicitudes, ingenieria) -> None:
        self._solicitudes = solicitudes
        self._ingenieria = ingenieria

    async def ejecutar(self, solicitud_id: UUID) -> IngenieriaDeSolicitud:
        solicitud = await self._solicitudes.obtener(solicitud_id)
        if solicitud is None:
            raise SolicitudSinIngenieria(
                f"La solicitud {solicitud_id} no existe o está fuera de tu alcance."
            )
        insumos = await self._ingenieria.insumos_de(solicitud_id)
        lineas = await self._ingenieria.lineas_autorizadas(solicitud_id)
        con_insumos = {str(i["linea_id"]) for i in insumos}
        sin: list[dict[str, Any]] = []
        for fila in lineas:
            delta = fila.get("cantidad_adicional")
            delta_d = Decimal(str(delta)) if delta is not None else None
            motivo = motivo_sin_insumos(
                concepto_clave=fila.get("concepto_clave"),
                cantidad_adicional=delta_d,
                tiene_insumos=str(fila["id"]) in con_insumos,
            )
            if motivo is None:
                continue
            precio = fila.get("precio_autorizado")
            sin.append(
                {
                    "linea_id": fila["id"],
                    "motivo": motivo,
                    "descripcion": fila.get("descripcion"),
                    "concepto_clave": fila.get("concepto_clave"),
                    "unidad": fila.get("unidad_clave"),
                    "cantidad_adicional": delta_d or _CERO,
                    "importe": (
                        (delta_d * Decimal(str(precio))).quantize(Decimal("0.01"))
                        if motivo == "fuera_de_catalogo" and delta_d and precio
                        else _CERO
                    ),
                }
            )
        return IngenieriaDeSolicitud(
            solicitud_id=solicitud_id,
            obra_id=solicitud["obra_id"],
            obra_clave=await self._ingenieria.obra_clave(solicitud["obra_id"]),
            estatus=str(solicitud["estatus"]),
            orden_cambio=solicitud.get("orden_cambio"),
            insumos=insumos,
            requisiciones=await self._ingenieria.requisiciones_de(solicitud_id),
            lineas_sin_insumos=sin,
        )


class FijarProveedorDeInsumo:
    """`PUT /insumos/{id}/proveedor-sugerido`: el proveedor al que se pide un insumo.

    Sin catálogo de proveedores (D-175) es un texto; vacío lo quita. Lo que ya se pidió
    no cambia: el proveedor se recalcula con la solicitud, no por sí solo."""

    def __init__(self, *, ingenieria, uow) -> None:
        self._ingenieria = ingenieria
        self._uow = uow

    async def ejecutar(self, insumo_id: UUID, proveedor: str | None) -> bool:
        texto = " ".join(str(proveedor or "").split()) or None
        async with self._uow:
            hecho = await self._ingenieria.fijar_proveedor(insumo_id, texto)
            await self._uow.commit()
        return hecho

