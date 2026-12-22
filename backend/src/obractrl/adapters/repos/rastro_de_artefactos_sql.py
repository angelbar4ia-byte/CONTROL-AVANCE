"""Las lecturas del rastro por artefacto: nombres, precios y lo que la toma de cantidades no ve. Solo lee, y cada consulta es UNA para toda la obra (bajo RLS)."""

from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.cuantificacion_sql import _hay_columna, _medida_valor_sql

__all__ = ["RepositorioRastroDeArtefactosSQL"]

_ZONAS = (
    "losa_zona", "relleno_zona", "escalera_zona", "cimiento_zona", "muro_concreto_zona", "zapata_corrida_zona",
    "instalacion_hidrosanitaria_zona", "instalacion_gas_zona", "instalacion_electrica_zona",
)


class RepositorioRastroDeArtefactosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **parametros: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), parametros)).mappings().all()]

    async def lineas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las líneas trazadas (no huecos ni propuestas), numeradas por hoja en el orden en que se trazaron, y si son un muro (tramo de la red o con tipo o material)."""
        return await self._filas(
            """
            select t.id as trazo_id, p.id as plano_id, p.nombre as hoja, t.rotulo, t.muro_plantilla_id,
                   row_number() over (partition by p.id order by t.created_at, t.id) as numero,
                   (t.muro_tipo is not null or t.muro_material is not null or exists (select 1 from muro_tramo mt where mt.trazo_id = t.id)) as es_muro
              from trazo t join plano p on p.id = t.plano_id
             where p.obra_id = :o and t.hueco_de is null and not t.propuesta and ST_GeometryType(t.geometria) = 'ST_LineString'
            """,
            o=str(obra_id),
        )

    async def hojas_de_los_trazos(self, trazo_ids: Collection[UUID]) -> dict[UUID, tuple[UUID, str]]:
        if not trazo_ids:
            return {}
        filas = await self._filas(
            "select t.id, p.id as plano_id, p.nombre from trazo t join plano p on p.id = t.plano_id where t.id = any(cast(:i as uuid[]))",
            i=[str(i) for i in trazo_ids],
        )
        return {UUID(str(f["id"])): (UUID(str(f["plano_id"])), str(f["nombre"])) for f in filas}

    async def enlaces_de_mamposteria(self, obra_id: UUID, claves: Collection[str]) -> list[dict[str, Any]]:
        """Lo que suman hoy los enlaces vigentes de los muros con artefacto a un concepto de mampostería: `medida × factor`, la misma cuenta que rehace el nodo."""
        return await self._filas(
            f"""
            select e.trazo_id, e.actividad_id, c.id as concepto_id, c.clave, {await _medida_valor_sql(self._sesion)} * e.factor as cantidad
              from enlace_cuantificacion e
              join trazo t on t.id = e.trazo_id
              join plano p on p.id = t.plano_id
              left join actividad a on a.id = e.actividad_id
              left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
              join concepto c on c.id = coalesce(a.concepto_id, pn.concepto_id)
             where p.obra_id = :o and e.vigente and e.matriz_concepto_id is null and t.muro_plantilla_id is not null
               and t.elemento_parametrico_id is null and t.hueco_de is null and not t.propuesta and upper(c.clave) = any(cast(:k as text[]))
             order by e.created_at, e.id
            """,  # noqa: S608
            o=str(obra_id), k=[c.upper() for c in claves],
        )

    async def actividades(self, ids: Collection[UUID]) -> dict[UUID, dict[str, Any]]:
        """El nombre, el precio y la matriz que cuenta de cada actividad."""
        if not ids:
            return {}
        cuenta = "a.matriz_cuenta_id" if await _hay_columna(self._sesion, "actividad", "matriz_cuenta_id") else "null::uuid"
        filas = await self._filas(
            f"""
            select a.id, a.precio_unitario, {cuenta} as matriz_cuenta_id, c.clave, coalesce(a.descripcion, pn.nombre, c.descripcion, '') as descripcion,
                   n.descripcion as nivel
              from actividad a
              left join concepto c on c.id = a.concepto_id
              left join prototipo_nodo pn on pn.id = a.prototipo_nodo_id
              left join nivel n on n.id = a.nivel_id
             where a.id = any(cast(:i as uuid[]))
            """,  # noqa: S608
            i=[str(i) for i in ids],
        )
        return {UUID(str(f["id"])): f for f in filas}

    async def conceptos(self, ids: Collection[UUID]) -> dict[UUID, dict[str, Any]]:
        """Clave, descripción, unidad y precio vigente (el del CPU vigente, como la matriz interna) de cada concepto."""
        if not ids:
            return {}
        filas = await self._filas(
            """
            select c.id, c.clave, c.descripcion, u.clave as unidad,
                   coalesce((select k.precio_unitario from cpu k where k.concepto_id = c.id and k.vigente order by k.version desc limit 1), 0) as precio_unitario
              from concepto c left join unidad u on u.id = c.unidad_id
             where c.id = any(cast(:i as uuid[]))
            """,
            i=[str(i) for i in ids],
        )
        return {UUID(str(f["id"])): f for f in filas}

    async def castillos_sin_elemento(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los castillos de la red cargados a un tramo cuyo elemento ya no está en el catálogo (la toma no los ve)."""
        return await self._filas(
            """
            select c.cargo_tramo_id as trazo_id, c.elemento_ref as ref, count(*) as piezas
              from muro_castillo c
              join trazo t on t.id = c.cargo_tramo_id and t.hueco_de is null and not t.propuesta
              join plano p on p.id = t.plano_id
             where p.obra_id = :o and not c.suprimido
               and not exists (select 1 from elemento_parametrico ep where lower(btrim(ep.clave)) = lower(btrim(c.elemento_ref)) and ep.vigente)
             group by 1, 2
            """,
            o=str(obra_id),
        )

    async def nombres_de_origenes(self, ids: Collection[UUID]) -> dict[UUID, tuple[str, str, UUID | None]]:
        """`origen → (tipo, nombre, plano)` de lo que no es un trazo: las zonas de la obra y los vanos."""
        if not ids:
            return {}
        partes = [
            f"select id, 'zona' as tipo, nombre, plano_id from {tabla} where id = any(cast(:i as uuid[]))"  # noqa: S608
            for tabla in _ZONAS
            if await _hay_columna(self._sesion, tabla, "nombre") and await _hay_columna(self._sesion, tabla, "plano_id")
        ]
        partes.append(
            "select v.id, 'vano' as tipo, 'Vano ' || v.clave as nombre, t.plano_id from vano v join trazo t on t.id = v.trazo_id where v.id = any(cast(:i as uuid[]))"
        )
        filas = await self._filas(" union all ".join(partes), i=[str(i) for i in ids])
        return {UUID(str(f["id"])): (str(f["tipo"]), str(f["nombre"]), UUID(str(f["plano_id"])) if f["plano_id"] else None) for f in filas}
