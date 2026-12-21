"""Repositorio de la entrega al ERP externo (migración 0210).

Solo **lee** lo autorizado (`solicitud_cambio_linea` con estatus `autorizada`) y
**agrega** su propia bitácora (`entrega_erp`, `entrega_erp_linea`). No escribe en
ninguna tabla de solicitudes, controles ni obras.

El alcance lo impone la base (`app.obra_visible` y el rol en la política): aquí
no se filtra por `org_id` para decidir qué es visible.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioEntregaErpSQL"]


class RepositorioEntregaErpSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def bloquear_obra(self, obra_id: UUID) -> None:
        """Serializa las entregas de una obra hasta el fin de la transacción.

        Sin esto, dos personas que piden «solo lo no exportado» a la vez recibirían
        las mismas líneas y las dos entregas saldrían como si fueran las primeras.
        """
        await self._sesion.execute(
            text("select pg_advisory_xact_lock(hashtextextended(:llave, 0))"),
            {"llave": f"entrega_erp:{obra_id}"},
        )

    async def lineas_autorizadas(
        self,
        obra_id: UUID,
        *,
        desde: date | None = None,
        hasta: date | None = None,
        tipos: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Las líneas autorizadas de la obra, con todo lo que pide el esquema y si ya salieron.

        Fechas en UTC, ambas inclusivas, sobre el momento en que Control autorizó
        **la línea**. El techo anterior de un «más cantidad» se deduce de la línea
        anterior ya autorizada de la misma partida (o de `cant_base`): no se guarda
        en otro lado y las líneas autorizadas no cambian.
        """
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with extras as (
                        select l.id,
                               lag(l.cantidad) over (
                                   partition by l.actividad_id
                                   order by l.resuelto_en, l.id) as techo_anterior
                          from solicitud_cambio_linea l
                          join solicitud_cambio s on s.id = l.solicitud_cambio_id
                         where s.obra_id = :obra_id
                           and l.estatus = 'autorizada'
                           and l.tipo = 'extra_catalogo'
                    )
                    select l.id, l.orden, l.tipo::text as tipo, l.cantidad,
                           l.cantidad_medida, l.origen, l.precio_unitario,
                           l.precio_autorizado, l.cantidad_adicional, l.justificacion,
                           l.resuelto_en as autorizado_en,
                           s.id as solicitud_id, s.folio,
                           s.estatus::text as estatus_solicitud, s.motivo,
                           s.causa, s.impacto, s.orden_cambio, s.solicitado_en,
                           o.clave as obra_clave,
                           n.clave as nivel_clave,
                           et.clave as etapa_clave,
                           con.clave as concepto_clave,
                           coalesce(nullif(btrim(l.descripcion), ''),
                                    act.descripcion, con.descripcion)
                               as concepto_descripcion,
                           coalesce(u.clave, uc.clave) as unidad_clave,
                           sus.descripcion as sustituye_descripcion,
                           act.cant_base,
                           ex.techo_anterior as cantidad_techo_anterior,
                           usol.nombre as solicitado_por_nombre,
                           uaut.nombre as autorizado_por_nombre,
                           cc.id as id_control_cambio,
                           ult.ultima_entrega,
                           (ult.ultima_entrega is not null) as ya_exportada
                      from solicitud_cambio_linea l
                      join solicitud_cambio s on s.id = l.solicitud_cambio_id
                      join obra o on o.id = s.obra_id
                      left join nivel n on n.id = s.nivel_id
                      left join etapa_constructiva et on et.id = s.etapa_id
                      left join actividad act on act.id = l.actividad_id
                      left join concepto con
                             on con.id = coalesce(l.concepto_id, act.concepto_id)
                      left join unidad u on u.id = l.unidad_id
                      left join unidad uc on uc.id = con.unidad_id
                      left join actividad sus on sus.id = l.sustituye_a
                      left join usuario usol on usol.id = s.solicitado_por
                      left join usuario uaut
                             on uaut.id = coalesce(l.autorizado_por, s.autorizado_por)
                      left join extras ex on ex.id = l.id
                      left join lateral (
                          select cc.id
                            from control_cambio cc
                           where cc.solicitud_cambio_id = s.id
                             and cc.tipo = l.tipo
                           order by cc.created_at, cc.id
                           limit 1
                      ) cc on true
                      left join lateral (
                          select max(e.numero) as ultima_entrega
                            from entrega_erp_linea x
                            join entrega_erp e on e.id = x.entrega_id
                           where x.solicitud_linea_id = l.id
                      ) ult on true
                     where s.obra_id = :obra_id
                       and l.estatus = 'autorizada'
                       and (cast(:desde as date) is null
                            or l.resuelto_en >= (cast(:desde as date)::timestamp at time zone 'UTC'))
                       and (cast(:hasta as date) is null
                            or l.resuelto_en < ((cast(:hasta as date) + 1)::timestamp at time zone 'UTC'))
                       and (cardinality(cast(:tipos as text[])) = 0
                            or l.tipo::text = any (cast(:tipos as text[])))
                     order by l.resuelto_en, s.folio, l.orden, l.id
                    """
                ),
                {
                    "obra_id": str(obra_id),
                    "desde": desde,
                    "hasta": hasta,
                    "tipos": list(tipos),
                },
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def insumos_de_lineas(self, linea_ids: list[UUID]) -> list[dict[str, Any]]:
        """Los insumos del delta autorizado de esas líneas (`solicitud_insumo`, S4)."""
        if not linea_ids:
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select si.linea_id, si.insumo_clave, si.descripcion, si.tipo, si.unidad,
                           si.proveedor, si.cantidad_adicional, si.cantidad_por_unidad,
                           si.cantidad, si.costo_unitario, si.importe,
                           l.orden, s.folio, s.orden_cambio, o.clave as obra_clave
                      from solicitud_insumo si
                      join solicitud_cambio_linea l on l.id = si.linea_id
                      join solicitud_cambio s on s.id = l.solicitud_cambio_id
                      join obra o on o.id = s.obra_id
                     where si.linea_id = any (cast(:ids as uuid[]))
                     order by s.folio, l.orden, si.tipo, si.insumo_clave
                    """
                ),
                {"ids": [str(i) for i in linea_ids]},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def requisiciones_de_solicitudes(
        self, solicitud_ids: list[UUID]
    ) -> list[dict[str, Any]]:
        """Los renglones de las requisiciones vigentes (no anuladas) de esas solicitudes (S4)."""
        if not solicitud_ids:
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select r.folio as folio_requisicion, r.proveedor, r.estatus,
                           r.orden_cambio, s.folio, o.clave as obra_clave,
                           rl.insumo_clave, rl.descripcion, rl.unidad, rl.cantidad,
                           rl.costo_unitario, rl.importe
                      from requisicion r
                      join requisicion_linea rl on rl.requisicion_id = r.id
                      join solicitud_cambio s on s.id = r.solicitud_cambio_id
                      join obra o on o.id = r.obra_id
                     where r.solicitud_cambio_id = any (cast(:ids as uuid[]))
                       and r.estatus <> 'anulada'
                     order by s.folio, (r.proveedor = ''), lower(r.proveedor),
                              r.folio, rl.insumo_clave
                    """
                ),
                {"ids": [str(i) for i in solicitud_ids]},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def registrar(self, datos: dict[str, Any]) -> dict[str, Any]:
        """Agrega la entrega y las líneas que viajaron en ella."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    insert into entrega_erp
                        (org_id, obra_id, esquema_version, formato, filtros, filas,
                         hash_contenido, filas_reexportadas, nota, contenido,
                         hojas_adicionales, generado_por)
                    values
                        (cast(current_setting('app.org_id') as uuid),
                         cast(:obra_id as uuid), :esquema_version, :formato,
                         cast(:filtros as jsonb), :filas, :hash,
                         :reexportadas, :nota, cast(:contenido as jsonb),
                         cast(:hojas as jsonb), cast(:generado_por as uuid))
                    returning id, numero, generado_en
                    """
                ),
                {
                    "obra_id": str(datos["obra_id"]),
                    "esquema_version": datos["esquema_version"],
                    "formato": datos["formato"],
                    "filtros": json.dumps(datos["filtros"], ensure_ascii=False),
                    "filas": len(datos["contenido"]),
                    "hash": datos["hash_contenido"],
                    "reexportadas": datos["filas_reexportadas"],
                    "nota": datos.get("nota"),
                    "contenido": json.dumps(datos["contenido"], ensure_ascii=False),
                    "hojas": json.dumps(datos.get("hojas_adicionales") or {}, ensure_ascii=False),
                    "generado_por": str(datos["generado_por"]),
                },
            )
        ).mappings().one()
        for linea_id in datos["linea_ids"]:
            await self._sesion.execute(
                text(
                    """
                    insert into entrega_erp_linea (entrega_id, solicitud_linea_id, org_id)
                    values (cast(:entrega as uuid), cast(:linea as uuid),
                            cast(current_setting('app.org_id') as uuid))
                    """
                ),
                {"entrega": str(fila["id"]), "linea": str(linea_id)},
            )
        return dict(fila)

    async def listar(self, obra_id: UUID, *, limite: int = 100) -> list[dict[str, Any]]:
        """La bitácora de la obra, la más reciente primero. Sin el contenido."""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_COLUMNAS_DE_ENTREGA}
                      from entrega_erp e
                      join obra o on o.id = e.obra_id
                      left join usuario u on u.id = e.generado_por
                     where e.obra_id = :obra_id
                     order by e.generado_en desc, e.numero desc
                     limit :limite
                    """
                ),
                {"obra_id": str(obra_id), "limite": limite},
            )
        ).mappings().all()
        return [dict(fila) for fila in filas]

    async def obtener(self, entrega_id: UUID) -> dict[str, Any] | None:
        """Una entrega con las filas tal como salieron."""
        fila = (
            await self._sesion.execute(
                text(
                    f"""
                    select {_COLUMNAS_DE_ENTREGA}, e.contenido, e.hojas_adicionales
                      from entrega_erp e
                      join obra o on o.id = e.obra_id
                      left join usuario u on u.id = e.generado_por
                     where e.id = :id
                    """
                ),
                {"id": str(entrega_id)},
            )
        ).mappings().first()
        return dict(fila) if fila is not None else None


_COLUMNAS_DE_ENTREGA = """
    e.id, e.numero, e.obra_id, o.clave as obra_clave, e.esquema_version,
    e.formato, e.filtros, e.filas, e.hash_contenido, e.filas_reexportadas,
    e.nota, e.generado_por, u.nombre as generado_por_nombre, e.generado_en,
    jsonb_build_object(
        'lineas', e.filas,
        'insumos_compras', coalesce(jsonb_array_length(e.hojas_adicionales -> 'insumos_compras'), 0),
        'requisiciones', coalesce(jsonb_array_length(e.hojas_adicionales -> 'requisiciones'), 0)
    ) as filas_por_hoja
"""
