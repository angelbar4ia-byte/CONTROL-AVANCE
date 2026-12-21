"""Repositorio de la ingeniería para compras de una solicitud de cambio (0208).

Guarda la lista de insumos de lo adicional (`solicitud_insumo`) y la requisición
por proveedor (`requisicion` + `requisicion_linea`). RLS impone el alcance
(`app.obra_visible`) y el rol (ver la 0208); aquí no se filtra por org u obra para
decidir qué es visible.

**Todo se recalcula completo.** `reemplazar_insumos` borra y vuelve a escribir la lista
de la solicitud; `sincronizar_requisiciones` conserva el folio de cada grupo y solo mueve
su contenido. Así recalcular es idempotente y los folios no se queman.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.obras.ingenieria_de_solicitud import (
    InsumoCalculado,
    RequisicionCalculada,
)

__all__ = ["RepositorioIngenieriaDeSolicitudSQL"]


class RepositorioIngenieriaDeSolicitudSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # --- Lo que se calcula ------------------------------------------------

    async def lineas_autorizadas(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Las líneas que Control autorizó, con su concepto efectivo (el de la
        línea o el de la actividad afectada) y el delta congelado."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select l.id, l.tipo, l.cantidad_adicional, l.precio_autorizado,
                           l.orden,
                           coalesce(l.concepto_id, act.concepto_id) as concepto_id,
                           con.clave as concepto_clave,
                           coalesce(l.descripcion, act.descripcion, con.descripcion)
                               as descripcion,
                           coalesce(u.clave, uc.clave) as unidad_clave
                      from solicitud_cambio_linea l
                      left join actividad act on act.id = l.actividad_id
                      left join concepto con
                             on con.id = coalesce(l.concepto_id, act.concepto_id)
                      left join unidad u  on u.id = l.unidad_id
                      left join unidad uc on uc.id = con.unidad_id
                     where l.solicitud_cambio_id = :id and l.estatus = 'autorizada'
                       and l.tipo::text <> 'ampliacion'  -- una ampliación no compra insumos: es obra nueva por cuantificar
                     order by l.orden, l.id
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_cantidad_adicional(self, linea_id: UUID, delta: Decimal) -> None:
        await self._sesion.execute(
            text(
                "update solicitud_cambio_linea set cantidad_adicional = :delta "
                "where id = :id"
            ),
            {"id": str(linea_id), "delta": delta},
        )

    async def insumos_por_clave(self, claves: Sequence[str]) -> list[dict[str, Any]]:
        """El catálogo de los insumos que aparecen, con su proveedor sugerido y
        el costo vigente."""
        if not claves:
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select i.id, i.clave, i.descripcion, i.tipo::text as tipo,
                           u.clave as unidad, i.proveedor_sugerido,
                           coalesce(i.costo_base_actualizado, i.costo_base) as costo
                      from insumo i
                      left join unidad u on u.id = i.unidad_id
                     where i.clave = any(cast(:claves as text[]))
                    """
                ),
                {"claves": list(claves)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    # --- Lo que se guarda -------------------------------------------------

    async def reemplazar_insumos(
        self, solicitud_id: UUID, obra_id: UUID, insumos: Sequence[InsumoCalculado]
    ) -> None:
        await self._sesion.execute(
            text("delete from solicitud_insumo where solicitud_cambio_id = :id"),
            {"id": str(solicitud_id)},
        )
        for i in insumos:
            await self._sesion.execute(
                text(
                    """
                    insert into solicitud_insumo
                        (org_id, obra_id, solicitud_cambio_id, linea_id, insumo_id,
                         insumo_clave, descripcion, unidad, tipo, proveedor,
                         cantidad_adicional, cantidad_por_unidad, cantidad,
                         costo_unitario, importe)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         cast(:obra_id as uuid), cast(:solicitud_id as uuid),
                         cast(:linea_id as uuid), cast(:insumo_id as uuid),
                         :clave, :descripcion, :unidad, :tipo, :proveedor,
                         :adicional, :por_unidad, :cantidad, :costo, :importe)
                    """
                ),
                {
                    "obra_id": str(obra_id),
                    "solicitud_id": str(solicitud_id),
                    "linea_id": i.linea_id,
                    "insumo_id": i.insumo_id,
                    "clave": i.insumo_clave,
                    "descripcion": i.descripcion,
                    "unidad": i.unidad,
                    "tipo": i.tipo,
                    "proveedor": i.proveedor,
                    "adicional": i.cantidad_adicional,
                    "por_unidad": i.cantidad_por_unidad,
                    "cantidad": i.cantidad,
                    "costo": i.costo_unitario,
                    "importe": i.importe,
                },
            )

    async def sincronizar_requisiciones(
        self,
        solicitud_id: UUID,
        obra_id: UUID,
        orden_cambio: str | None,
        grupos: Sequence[RequisicionCalculada],
    ) -> None:
        """Deja las requisiciones de la solicitud iguales a `grupos`.

        - Un proveedor que ya tenía requisición la conserva (mismo folio) y cambia
          su contenido; si estaba anulada, se reactiva con el mismo folio.
        - Un proveedor nuevo toma el siguiente folio **de la obra**.
        - Un proveedor que ya no está (una línea dejó de estar autorizada) queda
          `anulada` y sin renglones; su folio no se reutiliza.
        """
        existentes = {
            str(f["proveedor"]).casefold(): dict(f)
            for f in (
                await self._sesion.execute(
                    text(
                        "select id, proveedor, estatus, folio from requisicion "
                        "where solicitud_cambio_id = :id"
                    ),
                    {"id": str(solicitud_id)},
                )
            ).mappings().all()
        }
        vigentes: set[str] = set()
        for grupo in grupos:
            llave = grupo.proveedor.casefold()
            vigentes.add(llave)
            previa = existentes.get(llave)
            if previa is None:
                requisicion_id = await self._abrir(
                    solicitud_id, obra_id, grupo.proveedor, orden_cambio
                )
            else:
                requisicion_id = previa["id"]
                await self._sesion.execute(
                    text(
                        "update requisicion set estatus = 'borrador', "
                        "orden_cambio = :oc where id = :id"
                    ),
                    {"id": str(requisicion_id), "oc": orden_cambio},
                )
            await self._renglones(requisicion_id, obra_id, grupo)
        for llave, previa in existentes.items():
            if llave in vigentes:
                continue
            await self._sesion.execute(
                text("delete from requisicion_linea where requisicion_id = :id"),
                {"id": str(previa["id"])},
            )
            await self._sesion.execute(
                text("update requisicion set estatus = 'anulada' where id = :id"),
                {"id": str(previa["id"])},
            )

    async def _abrir(
        self,
        solicitud_id: UUID,
        obra_id: UUID,
        proveedor: str,
        orden_cambio: str | None,
    ) -> UUID:
        # Un candado por obra mientras dure la transacción: dos solicitudes que se
        # autorizan a la vez no toman el mismo folio. La llave única (obra, folio)
        # es la última frontera.
        await self._sesion.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:obra, 208))"),
            {"obra": str(obra_id)},
        )
        folio = (
            await self._sesion.execute(
                text(
                    "select coalesce(max(folio), 0) + 1 from requisicion "
                    "where obra_id = :obra"
                ),
                {"obra": str(obra_id)},
            )
        ).scalar_one()
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into requisicion
                        (org_id, obra_id, solicitud_cambio_id, folio, proveedor,
                         orden_cambio)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         cast(:obra as uuid), cast(:solicitud as uuid), :folio,
                         :proveedor, :oc)
                    returning id
                    """
                ),
                {
                    "obra": str(obra_id),
                    "solicitud": str(solicitud_id),
                    "folio": folio,
                    "proveedor": proveedor,
                    "oc": orden_cambio,
                },
            )
        ).scalar_one()

    async def _renglones(
        self, requisicion_id: UUID, obra_id: UUID, grupo: RequisicionCalculada
    ) -> None:
        await self._sesion.execute(
            text("delete from requisicion_linea where requisicion_id = :id"),
            {"id": str(requisicion_id)},
        )
        for r in grupo.renglones:
            await self._sesion.execute(
                text(
                    """
                    insert into requisicion_linea
                        (org_id, obra_id, requisicion_id, insumo_id, insumo_clave,
                         descripcion, unidad, cantidad, costo_unitario, importe)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         cast(:obra as uuid), cast(:req as uuid),
                         cast(:insumo as uuid), :clave, :descripcion, :unidad,
                         :cantidad, :costo, :importe)
                    """
                ),
                {
                    "obra": str(obra_id),
                    "req": str(requisicion_id),
                    "insumo": r.insumo_id,
                    "clave": r.insumo_clave,
                    "descripcion": r.descripcion,
                    "unidad": r.unidad,
                    "cantidad": r.cantidad,
                    "costo": r.costo_unitario,
                    "importe": r.importe,
                },
            )

    # --- Lo que se lee ----------------------------------------------------

    async def insumos_de(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select si.linea_id, si.insumo_id, si.insumo_clave, si.descripcion,
                           si.unidad, si.tipo, si.proveedor, si.cantidad_adicional,
                           si.cantidad_por_unidad, si.cantidad, si.costo_unitario,
                           si.importe, l.orden
                      from solicitud_insumo si
                      join solicitud_cambio_linea l on l.id = si.linea_id
                     where si.solicitud_cambio_id = :id
                     order by l.orden, si.tipo, si.insumo_clave
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def requisiciones_de(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        """Las requisiciones con sus renglones (`renglones` = lista de dicts)."""
        cabeceras = (
            await self._sesion.execute(
                text(
                    """
                    select id, obra_id, folio, proveedor, estatus, orden_cambio
                      from requisicion
                     where solicitud_cambio_id = :id
                     order by (proveedor = ''), lower(proveedor), folio
                    """
                ),
                {"id": str(solicitud_id)},
            )
        ).mappings().all()
        salida: list[dict[str, Any]] = []
        for cab in cabeceras:
            renglones = (
                await self._sesion.execute(
                    text(
                        """
                        select insumo_id, insumo_clave, descripcion, unidad,
                               cantidad, costo_unitario, importe
                          from requisicion_linea
                         where requisicion_id = :id
                         order by insumo_clave
                        """
                    ),
                    {"id": str(cab["id"])},
                )
            ).mappings().all()
            salida.append({**dict(cab), "renglones": [dict(r) for r in renglones]})
        return salida

    async def obra_clave(self, obra_id: UUID) -> str:
        clave = (
            await self._sesion.execute(
                text("select clave from obra where id = :id"), {"id": str(obra_id)}
            )
        ).scalar_one_or_none()
        return str(clave) if clave else str(obra_id)

    async def fijar_proveedor(self, insumo_id: UUID, proveedor: str | None) -> bool:
        """El proveedor sugerido de un insumo; `False` si no existe o no es tuyo."""
        return (
            await self._sesion.execute(
                text(
                    "update insumo set proveedor_sugerido = :p where id = :id"
                ),
                {"id": str(insumo_id), "p": proveedor},
            )
        ).rowcount > 0
