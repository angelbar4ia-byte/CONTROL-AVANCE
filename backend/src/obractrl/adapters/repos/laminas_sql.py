"""SQL de las láminas constructivas (0241): el cajetín de una hoja, sus ejes y su norte, y los muros trazados en ella. RLS por organización y obra.

No mide: las cantidades salen de los repos y casos de uso del Cuantificador."""

from __future__ import annotations

import json
from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioLaminasSQL"]


class RepositorioLaminasSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **valores: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), valores)).mappings().all()]

    async def cajetin(self, plano_id: UUID, usuario_id: UUID) -> dict[str, Any]:
        """Organización, proyecto, obra, prototipo, nivel de la hoja (con su cota y el espesor de su losa), el número de la hoja en la obra (en el
        orden en que se listan) y quién la pide."""
        filas = await self._filas(
            """
            with hoja as (select id, obra_id, nivel_de_obra_id from plano where id = :p)
            select org.nombre as organizacion, pr.nombre as proyecto, o.clave as obra, o.prototipo_id, proto.nombre as prototipo,
                   coalesce(n.descripcion, n.clave) as nivel, nh.cota_piso_m, nh.espesor_losa_m,
                   (select u.nombre from usuario u where u.id = :u) as generado_por,
                   h.numero as hoja_numero, h.total as hojas_total
              from hoja
              join obra o on o.id = hoja.obra_id
              join organizacion org on org.id = o.org_id
              join cluster c on c.id = o.cluster_id
              join proyecto pr on pr.id = c.proyecto_id
              left join prototipo proto on proto.id = o.prototipo_id
              left join nivel_de_obra nh on nh.id = hoja.nivel_de_obra_id
              left join nivel n on n.id = nh.nivel_id
              join lateral (
                select q.numero, q.total
                  from (select p.id, row_number() over (order by p.nombre, p.version desc, p.created_at, p.id) as numero, count(*) over () as total
                          from plano p where p.obra_id = hoja.obra_id) q
                 where q.id = hoja.id
              ) h on true
            """,
            p=str(plano_id), u=str(usuario_id),
        )
        return filas[0] if filas else {}

    async def trazos_de_la_hoja(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las líneas trazadas en la hoja (ni huecos ni propuestas), numeradas como en el rastro del Cuantificador, con sus puntos, su grosor y si son muro."""
        filas = await self._filas(
            """
            select t.id as trazo_id, t.rotulo, to_jsonb(t)->>'muro_plantilla_id' as muro_plantilla_id, t.grosor_m, t.alineacion,
                   to_jsonb(t)->>'muro_material' as muro_material, to_jsonb(t)->>'muro_ubicacion' as muro_ubicacion,
                   row_number() over (order by t.created_at, t.id) as numero,
                   (t.muro_tipo is not null or t.muro_material is not null or t.muro_plantilla_id is not null
                      or exists (select 1 from muro_tramo mt where mt.trazo_id = t.id)) as es_muro,
                   (t.version_plano < p.version) as por_revisar,
                   to_jsonb(t)->>'pendiente_pct' as pendiente_pct, (to_jsonb(t)->>'revestimiento_de') is not null as revestimiento,
                   ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson
              from trazo t join plano p on p.id = t.plano_id
             where t.plano_id = :p and t.hueco_de is null and not t.propuesta and ST_GeometryType(t.geometria) = 'ST_LineString'
             order by t.created_at, t.id
            """,
            p=str(plano_id),
        )
        return [{**f, "puntos": json.loads(f.pop("geojson"))["coordinates"]} for f in filas]

    async def trazos_por_revisar(self, plano_id: UUID) -> int:
        filas = await self._filas(
            "select count(*) as n from trazo t join plano p on p.id = t.plano_id "
            "where t.plano_id = :p and t.hueco_de is null and not t.propuesta and t.version_plano < p.version",
            p=str(plano_id),
        )
        return int(filas[0]["n"])

    async def elementos_colocados(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los trazos de la hoja que son un elemento de la biblioteca (un castillo en un punto, una cadena en una línea), con dónde están."""
        return await self._filas(
            """
            select t.id as trazo_id, ep.clave, ep.tipo, ST_X(ST_Centroid(t.geometria)) as x, ST_Y(ST_Centroid(t.geometria)) as y
              from trazo t join elemento_parametrico ep on ep.id = t.elemento_parametrico_id
             where t.plano_id = :p and t.hueco_de is null and not t.propuesta
             order by t.created_at, t.id
            """,
            p=str(plano_id),
        )

    async def ejes(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        return await self._filas(
            "select sentido, rotulo, posicion from eje_de_plano where plano_id = :p and version_plano = :v order by sentido, posicion, rotulo",
            p=str(plano_id), v=version_plano,
        )

    async def reemplazar_ejes(self, plano_id: UUID, version_plano: int, ejes: Collection[Any]) -> None:
        """Deja en la hoja exactamente estos ejes (sin ninguno, vuelven a ser los propuestos)."""
        await self._sesion.execute(text("delete from eje_de_plano where plano_id = :p and version_plano = :v"), {"p": str(plano_id), "v": version_plano})
        for e in ejes:
            await self._sesion.execute(
                text(
                    "insert into eje_de_plano (org_id, plano_id, version_plano, sentido, rotulo, posicion) "
                    "values (app.current_org_id(), :p, :v, :s, :r, :x)"
                ),
                {"p": str(plano_id), "v": version_plano, "s": e.sentido, "r": e.rotulo, "x": e.posicion},
            )

    async def norte(self, plano_id: UUID) -> Any:
        filas = await self._filas("select norte_grados from plano where id = :p", p=str(plano_id))
        return filas[0]["norte_grados"] if filas else None

    async def fijar_norte(self, plano_id: UUID, grados: Any) -> None:
        await self._sesion.execute(text("update plano set norte_grados = :n where id = :p"), {"n": grados, "p": str(plano_id)})

    async def descripciones_de_insumos(self, claves: Collection[str]) -> dict[str, str]:
        if not claves:
            return {}
        filas = await self._filas("select clave, descripcion from insumo where clave = any(cast(:c as text[]))", c=list(claves))
        return {str(f["clave"]): str(f["descripcion"]) for f in filas if f["descripcion"]}

    async def subzonas_de_la_hoja(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las subzonas de piso de los cuartos de la hoja, con su contorno (unidades de plano) y el concepto de su piso."""
        filas = await self._filas(
            """
            select s.id, s.espacio_id, s.nombre, s.concepto_id, ST_AsGeoJSON(s.geometria, 9, 0) as geojson,
                   ST_X(ST_PointOnSurface(s.geometria)) as x, ST_Y(ST_PointOnSurface(s.geometria)) as y
              from espacio_subzona s join espacio e on e.id = s.espacio_id
             where e.plano_id = :p order by s.created_at, s.id
            """,
            p=str(plano_id),
        )
        return [{**f, "contorno": [anillo[:-1] for anillo in json.loads(f.pop("geojson"))["coordinates"]]} for f in filas]

    async def descripciones_de_conceptos(self, ids: Collection[str]) -> dict[str, str]:
        filas = await self._filas(
            "select id, coalesce(nullif(btrim(descripcion), ''), clave) as nombre from concepto where id = any(cast(:i as uuid[]))", i=sorted(ids)
        )
        return {str(f["id"]): str(f["nombre"]) for f in filas}
