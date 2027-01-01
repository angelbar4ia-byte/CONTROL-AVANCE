"""SQL de la hoja de apoyo (migración 0244): qué hoja de otro nivel tiene las contratrabes o las trabes que sostienen a esta, y sus ejes."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text

from obractrl.adapters.repos.alineacion_de_hojas_sql import (
    RepositorioAlineacionDeHojasSQL,
)

__all__ = ["RepositorioApoyoDeHojasSQL"]

# Las líneas de una hoja que sostienen algo: las contratrabes de la red de cimentación y las trabes y contratrabes dibujadas en la losa (se filtran por su categoría en el dominio).
_LINEAS = """
    select t.id, ct.elemento_clave, true as de_la_red, t.plano_id, t.version_plano, t.geometria
      from cimentacion_tramo ct join trazo t on t.id = ct.trazo_id
     where ct.tipo = 'contratrabe'
    union all
    select t.id, e.elemento_clave, false as de_la_red, t.plano_id, t.version_plano, t.geometria
      from losa_elemento e join trazo t on t.id = e.trazo_id
"""


class RepositorioApoyoDeHojasSQL(RepositorioAlineacionDeHojasSQL):
    _TABLA = "plano_apoyo"
    _NIVELES = "(p.nivel_de_obra_id is not null and b.nivel_de_obra_id is not null and p.nivel_de_obra_id <> b.nivel_de_obra_id)"

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select p.id, p.obra_id, p.nombre, p.version, p.escala_m_por_unidad, p.nivel_de_obra_id, nd.tipo as nivel_tipo, n.orden as nivel_orden "
                    "from plano p left join nivel_de_obra nd on nd.id = p.nivel_de_obra_id left join nivel n on n.id = nd.nivel_id where p.id = :p"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def candidatas(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Las hojas de la misma obra y de OTRO nivel (sin la azotea), con cuántas líneas de apoyo trae cada una."""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    with lineas as ({_LINEAS})
                    select o.id, o.nombre, o.version, o.escala_m_por_unidad, nd.tipo as nivel_tipo, n.orden as nivel_orden,
                           (select count(distinct l.id) from lineas l where l.plano_id = o.id and l.version_plano = o.version) as apoyos
                      from plano p
                      join plano o on o.obra_id = p.obra_id and o.nivel_de_obra_id <> p.nivel_de_obra_id
                      join nivel_de_obra nd on nd.id = o.nivel_de_obra_id and nd.tipo <> 'azotea'
                      join nivel n on n.id = nd.nivel_id
                     where p.id = :p
                     order by o.nombre, o.id
                    """  # noqa: S608
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def lineas_de_apoyo(self, plano_id: UUID) -> list[dict[str, Any]]:
        """`{elemento_clave, de_la_red, puntos}` de las líneas de la versión vigente de la hoja que puede sostener a otra, en sus propias coordenadas."""
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select l.elemento_clave, l.de_la_red, ST_AsGeoJSON(app.geometria_efectiva(l.id, l.geometria), 9, 0) as geojson
                      from ({_LINEAS}) l join plano p on p.id = l.plano_id and p.version = l.version_plano
                     where l.plano_id = :p and geometrytype(l.geometria) = 'LINESTRING'
                     order by l.id
                    """  # noqa: S608
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [{"elemento_clave": f["elemento_clave"], "de_la_red": f["de_la_red"], "puntos": json.loads(f["geojson"])["coordinates"]} for f in filas]
