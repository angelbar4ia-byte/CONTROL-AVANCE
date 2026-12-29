"""Lo que se lee para «cada salida cuenta una sola vez» (D1). Solo lee; la RLS decide qué se ve."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.cuantificacion_sql import _medida_valor_sql

__all__ = ["RepositorioSalidasQueCuentanSQL"]

# El trazo ya es un muro o un elemento: su cuenta es de ellos, no de la instalación que pasa por él.
_ES_DE_MURO_O_ELEMENTO = (
    "(t.elemento_parametrico_id is not null or t.muro_plantilla_id is not null or t.muro_tipo is not null or t.muro_material is not null or t.grosor_m is not null "
    "or exists (select 1 from muro_tramo mt where mt.trazo_id = t.id))"
)

_INSTALACIONES = " union all ".join(
    f"select id, trazo_id, elemento_clave, aparato, created_at from {tabla}"  # noqa: S608
    for tabla in ("instalacion_electrica_zona", "instalacion_hidrosanitaria_zona", "instalacion_gas_zona")
)


class RepositorioSalidasQueCuentanSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **parametros: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), parametros)).mappings().all()]

    async def es_de_muro_o_elemento(self, trazo_id: UUID) -> bool:
        filas = await self._filas(f"select {_ES_DE_MURO_O_ELEMENTO} as es from trazo t where t.id = :t", t=str(trazo_id))  # noqa: S608
        return bool(filas and filas[0]["es"])

    async def enlaces_vigentes(self, trazo_ids: Collection[UUID]) -> list[dict[str, Any]]:
        if not trazo_ids:
            return []
        return await self._filas(
            f"""
            select e.id as enlace_id, e.trazo_id, e.tipo_nodo::text as tipo_nodo, e.actividad_id, e.prototipo_nodo_id, e.matriz_concepto_id,
                   {await _medida_valor_sql(self._sesion)} * e.factor as cantidad,
                   c.clave, c.descripcion, coalesce(padre.nombre, n.descripcion, 'Sin partida') as partida
              from enlace_cuantificacion e
              join trazo t on t.id = e.trazo_id
              join plano p on p.id = t.plano_id
              left join actividad a on a.id = e.actividad_id
              left join prototipo_nodo pn on pn.id = coalesce(a.prototipo_nodo_id, e.prototipo_nodo_id)
              left join prototipo_nodo padre on padre.id = pn.parent_id
              left join nivel n on n.id = a.nivel_id
              left join concepto c on c.id = coalesce(e.matriz_concepto_id, a.concepto_id, pn.concepto_id)
             where e.vigente and e.trazo_id = any(cast(:i as uuid[]))
             order by e.created_at, e.id
            """,  # noqa: S608
            i=[str(i) for i in trazo_ids],
        )

    async def instalaciones(self, *, obra_id: UUID | None = None, plano_id: UUID | None = None) -> list[dict[str, Any]]:
        donde, parametros = ("p.obra_id = :o", {"o": str(obra_id)}) if plano_id is None else ("p.id = :p", {"p": str(plano_id)})
        return await self._filas(
            f"""
            select i.id, i.trazo_id, i.elemento_clave, i.aparato, p.id as plano_id, p.nombre as hoja, t.medicion_id
              from ({_INSTALACIONES}) i
              join trazo t on t.id = i.trazo_id
              join plano p on p.id = t.plano_id
             where {donde} and not {_ES_DE_MURO_O_ELEMENTO}
             order by p.nombre, p.id, i.created_at, i.id
            """,  # noqa: S608
            **parametros,
        )
