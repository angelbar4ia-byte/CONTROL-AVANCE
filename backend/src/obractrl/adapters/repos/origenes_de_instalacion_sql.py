"""SQL de los orígenes de instalación (migración 0175) y de las líneas que traza el sistema. RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.alineacion_de_hojas_sql import (
    RepositorioAlineacionDeHojasSQL,
)

__all__ = ["RepositorioOrigenesDeInstalacionSQL"]

_SELECCION = """
    select o.id, o.obra_id, o.plano_id, o.servicio, o.trazo_id, o.nombre,
           ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson
      from origen_de_instalacion o
      join trazo t on t.id = o.trazo_id
"""


def _fila(f: Any) -> dict[str, Any]:
    d = dict(f)
    d["geojson"] = json.loads(d["geojson"]) if d.get("geojson") else None
    return d


class RepositorioOrigenesDeInstalacionSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def de_la_hoja(self, plano_id: UUID, servicio: str | None = None) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_SELECCION + " where o.plano_id = :p and (cast(:s as text) is null or o.servicio = :s) order by o.created_at, o.id"),
                {"p": str(plano_id), "s": servicio},
            )
        ).mappings().all()
        return [_fila(f) for f in filas]

    async def uno(self, origen_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where o.id = :i"), {"i": str(origen_id)})).mappings().first()
        return _fila(fila) if fila else None

    async def de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where o.trazo_id = :t"), {"t": str(trazo_id)})).mappings().first()
        return _fila(fila) if fila else None

    async def agregar(self, *, plano_id: UUID, servicio: str, trazo_id: UUID, nombre: str, autor_id: UUID) -> UUID:
        nuevo = (
            await self._sesion.execute(
                text(
                    """
                    insert into origen_de_instalacion (org_id, obra_id, plano_id, servicio, trazo_id, nombre, autor_id)
                    select app.current_org_id(), p.obra_id, p.id, :s, cast(:t as uuid), :n, :a from plano p where p.id = :p
                    returning id
                    """
                ),
                {"p": str(plano_id), "s": servicio, "t": str(trazo_id), "n": nombre, "a": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def cambiar(self, origen_id: UUID, *, servicio: str | None, nombre: str | None) -> None:
        await self._sesion.execute(
            text("update origen_de_instalacion set servicio = coalesce(:s, servicio), nombre = coalesce(:n, nombre) where id = :i"),
            {"s": servicio, "n": nombre, "i": str(origen_id)},
        )

    async def eliminar(self, origen_id: UUID) -> None:
        await self._sesion.execute(text("delete from origen_de_instalacion where id = :i"), {"i": str(origen_id)})

    async def plano_del_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select t.plano_id, t.version_plano, t.fuente::text as fuente, p.obra_id, geometrytype(t.geometria) as tipo from trazo t join plano p on p.id = t.plano_id where t.id = :t"),
                {"t": str(trazo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def crear_linea(self, *, plano_id: UUID, version_plano: int, fuente: str, geometria_wkt: str, autor_id: UUID) -> UUID:
        nuevo = (
            await self._sesion.execute(
                text(
                    "insert into trazo (org_id, plano_id, version_plano, geometria, fuente, autor_id) "
                    "values (app.current_org_id(), :p, :v, ST_GeomFromText(:g, 0), cast(:f as fuente_trazo), :a) returning id"
                ),
                {"p": str(plano_id), "v": version_plano, "g": geometria_wkt, "f": fuente, "a": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def reemplazar_linea(self, trazo_id: UUID, geometria_wkt: str) -> None:
        await self._sesion.execute(text("update trazo set geometria = ST_GeomFromText(:g, 0) where id = :t"), {"g": geometria_wkt, "t": str(trazo_id)})

    async def trazos_con_instalacion(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        union = " union ".join(
            f"select trazo_id from instalacion_{i}_zona where trazo_id = any(cast(:t as uuid[]))"  # noqa: S608
            for i in ("electrica", "hidrosanitaria", "gas")
        )
        filas = await self._sesion.execute(text(union), {"t": [str(t) for t in trazo_ids]})
        return {UUID(str(f[0])) for f in filas}

    async def borrar_trazo(self, trazo_id: UUID) -> None:
        await self._sesion.execute(text("delete from trazo where id = :t"), {"t": str(trazo_id)})

    async def obra_del_plano(self, plano_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select obra_id from plano where id = :p"), {"p": str(plano_id)})).first()
        return UUID(str(fila[0])) if fila else None

    async def red_de_muros(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        nodos = (
            await self._sesion.execute(
                text("select id, ST_X(geometria) as x, ST_Y(geometria) as y from muro_nodo where plano_id = :p and version_plano = :v order by id"),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        tramos = (
            await self._sesion.execute(
                text(
                    "select mt.trazo_id, mt.nodo_ini_id, mt.nodo_fin_id from muro_tramo mt join trazo t on t.id = mt.trazo_id "
                    "where t.plano_id = :p and t.version_plano = :v order by mt.trazo_id"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return {
            "nodos": {str(n["id"]): (float(n["x"]), float(n["y"])) for n in nodos},
            "tramos": [(str(t["trazo_id"]), str(t["nodo_ini_id"]), str(t["nodo_fin_id"])) for t in tramos],
        }

    async def lineas_que_reciben(self, plano_id: UUID, servicio: str) -> list[list[tuple[float, float]]]:
        """Un tramo cuenta si lleva puesto el elemento que recibe recorridos, según la versión más nueva puesta en la hoja de su artefacto y tipo."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with hoja as materialized (
                      select t.id from trazo t
                       where t.plano_id = :p and not t.propuesta and t.hueco_de is null and geometrytype(t.geometria) = 'LINESTRING'
                    ), colocados as materialized (
                      -- Como arreglo: lo puesto se recorre una vez, aunque el planificador crea que las tablas están vacías.
                      select ac.tipo, ac.opciones, ac.artefacto_id, ac.trazo_id from artefacto_colocado ac where ac.trazo_id = any(array(select id from hoja))
                    ), puestos as materialized (
                      select c.tipo, c.opciones, c.artefacto_id, c.trazo_id, a.raiz_id, a.version
                        from colocados c join artefacto a on a.id = c.artefacto_id and a.forma = 'linea'
                    ), nuevas as materialized (
                      select distinct on (raiz_id, tipo) raiz_id, tipo, artefacto_id from puestos order by raiz_id, tipo, version desc
                    ), receptores as materialized (
                      select n.raiz_id, n.tipo, e.uid, e.tipos, e.va
                        from nuevas n join artefacto_elemento e on e.artefacto_id = n.artefacto_id
                       where e.recibe_recorridos and e.servicio = :s
                    ), reciben as materialized (
                      select distinct d.trazo_id
                        from puestos d join receptores e on e.raiz_id = d.raiz_id and e.tipo is not distinct from d.tipo
                       where (e.tipos is null or d.tipo = any(e.tipos)) and coalesce((d.opciones -> e.uid ->> 'va')::boolean, e.va)
                    )
                    select ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson
                      from reciben r join trazo t on t.id = r.trazo_id
                     order by r.trazo_id
                    """
                ),
                {"p": str(plano_id), "s": servicio},
            )
        ).mappings().all()
        return [[(float(x), float(y)) for x, y, *_ in json.loads(f["geojson"])["coordinates"]] for f in filas]

    async def hojas_con_linea(self, *, colocados: Sequence[Any] = (), trazos: Sequence[Any] = ()) -> list[tuple[UUID, str]]:
        if not colocados and not trazos:
            return []
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with puestos as materialized (
                      select ac.artefacto_id, ac.trazo_id from artefacto_colocado ac where ac.id = any(cast(:c as uuid[]))
                      union
                      select ac.artefacto_id, ac.trazo_id from artefacto_colocado ac where ac.trazo_id = any(cast(:t as uuid[]))
                    ), lineas as materialized (
                      select distinct a.raiz_id, t.plano_id
                        from puestos u
                        join artefacto a on a.id = u.artefacto_id and a.forma = 'linea'
                        join trazo t on t.id = u.trazo_id
                    )
                    select distinct l.plano_id, e.servicio
                      from lineas l
                      join artefacto v on v.raiz_id = l.raiz_id
                      join artefacto_elemento e on e.artefacto_id = v.id
                     where e.recibe_recorridos and e.servicio is not null
                     order by 1, 2
                    """
                ),
                {"c": [str(x) for x in colocados], "t": [str(x) for x in trazos]},
            )
        ).mappings().all()
        return [(f["plano_id"], f["servicio"]) for f in filas]

    async def alineacion_de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        return await RepositorioAlineacionDeHojasSQL(self._sesion).de_la_hoja(plano_id)
