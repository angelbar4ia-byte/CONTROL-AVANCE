"""SQL de lo que hace falta para medir los acabados de los espacios (migración 0188). Solo lee; las cantidades las escribe la función de aportes."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioAcabadosDeEspacioSQL"]

_ACABADOS = ("piso", "plafon", "muro", "azulejo")

# Cada acabado trae su concepto efectivo: el del ajuste de la obra si lo hay; si no, el del catálogo de la organización.
_CONCEPTOS = ", ".join(
    f"c_{a}.id as {a}_id, c_{a}.clave as {a}_clave, u_{a}.clave as {a}_unidad" for a in _ACABADOS
)
_UNIONES = " ".join(
    f"left join concepto c_{a} on c_{a}.id = coalesce(o.{a}_concepto_id, t.{a}_concepto_id) left join unidad u_{a} on u_{a}.id = c_{a}.unidad_id" for a in _ACABADOS
)


def _concepto(f: Any, a: str) -> dict[str, Any] | None:
    return {"id": f[f"{a}_id"], "clave": f[f"{a}_clave"], "unidad": f[f"{a}_unidad"]} if f[f"{a}_id"] is not None else None


class RepositorioAcabadosDeEspacioSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obra_visible(self, obra_id: UUID) -> bool:
        return (await self._sesion.execute(text("select 1 from obra where id = :o"), {"o": str(obra_id)})).first() is not None

    async def espacios(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select e.id, e.nombre, e.tipo, e.nivel_id, e.plano_id, e.version_plano, e.area_m2, e.contorno_origen, e.recinto_cerrado, ST_AsGeoJSON(e.geometria_pano) as pano,
                           coalesce(o.azulejo_altura_m, t.azulejo_altura_m) as azulejo_altura_m, {_CONCEPTOS}
                      from espacio e
                      join tipo_de_espacio t on t.org_id = e.org_id and t.clave = e.tipo
                      left join obra_tipo_de_espacio o on o.obra_id = e.obra_id and o.clave = e.tipo
                      {_UNIONES}
                     where e.obra_id = :o
                     order by e.orden, lower(e.nombre), e.id
                    """  # noqa: S608 (columnas y uniones fijas)
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        salida: list[dict[str, Any]] = []
        for f in filas:
            pano, huecos = None, []
            if f["pano"]:
                anillos = json.loads(f["pano"])["coordinates"]
                pano = [(float(x), float(y)) for x, y in anillos[0][:-1]]
                huecos = [[(float(x), float(y)) for x, y in h[:-1]] for h in anillos[1:]]
            salida.append(
                {
                    "id": f["id"], "nombre": f["nombre"], "tipo": f["tipo"], "nivel_id": f["nivel_id"], "plano_id": f["plano_id"], "version_plano": f["version_plano"], "area_m2": f["area_m2"], "contorno_origen": f["contorno_origen"], "recinto_cerrado": f["recinto_cerrado"],
                    "pano": pano, "huecos_pano": huecos,
                    "tipo_efectivo": {**{a: _concepto(f, a) for a in _ACABADOS}, "azulejo_altura_m": f["azulejo_altura_m"]},
                }
            )
        return salida

    async def subzonas(self, obra_id: UUID) -> dict[UUID, list[dict[str, Any]]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select s.id, s.espacio_id, s.nombre, s.area_m2, c.id as concepto_id, c.clave as concepto_clave, u.clave as concepto_unidad
                      from espacio_subzona s
                      left join concepto c on c.id = s.concepto_id left join unidad u on u.id = c.unidad_id
                     where s.obra_id = :o order by s.created_at, s.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        salida: dict[UUID, list[dict[str, Any]]] = {}
        for f in filas:
            concepto = {"id": f["concepto_id"], "clave": f["concepto_clave"], "unidad": f["concepto_unidad"]} if f["concepto_id"] is not None else None
            salida.setdefault(UUID(str(f["espacio_id"])), []).append({"id": f["id"], "nombre": f["nombre"], "area_m2": f["area_m2"], "concepto": concepto})
        return salida

    async def tramos_con_caras(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select mt.trazo_id, t.plano_id, t.version_plano, ST_X(a.geometria) as ax, ST_Y(a.geometria) as ay, ST_X(b.geometria) as bx, ST_Y(b.geometria) as by,
                           t.grosor_m, t.alineacion, p.escala_m_por_unidad as escala, mt.espacio_izq_id, mt.espacio_der_id
                      from muro_tramo mt
                      join trazo t on t.id = mt.trazo_id and t.hueco_de is null and not t.propuesta
                      join plano p on p.id = t.plano_id
                      join muro_nodo a on a.id = mt.nodo_ini_id
                      join muro_nodo b on b.id = mt.nodo_fin_id
                     where p.obra_id = :o
                       and exists (select 1 from espacio e where e.obra_id = :o and e.plano_id = t.plano_id and e.version_plano = t.version_plano and e.contorno_origen = 'red' and e.recinto_cerrado)
                     order by mt.orden, mt.trazo_id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obras_con_tipo(self, clave: str) -> list[UUID]:
        filas = (await self._sesion.execute(text("select distinct obra_id from espacio where tipo = :c order by obra_id"), {"c": clave})).all()
        return [UUID(str(f[0])) for f in filas]

    async def concepto(self, concepto_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select c.id, c.clave, c.descripcion, u.clave as unidad from concepto c left join unidad u on u.id = c.unidad_id where c.id = :c"), {"c": str(concepto_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None
