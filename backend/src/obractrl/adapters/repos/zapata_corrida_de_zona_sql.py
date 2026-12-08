"""SQL de las zapatas corridas de las zonas de losa (migración 0152). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioZapatasCorridasDeZonaSQL"]

_SELECCION = """
    select c.id, c.zona_id, c.elemento_clave, c.trazo_id, c.ancho_cm, c.peralte_cm, c.cota_desplante_m, c.punto_nivel_id, c.cota_terreno_m, c.holgura_zanja_cm,
           c.ancho_de_lo_que_desplanta_cm, c.varilla_transversal, c.separacion_transversal_cm, c.varilla_longitudinal, c.separacion_longitudinal_cm,
           c.recubrimiento_cm, c.espacio_id, c.created_at, ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson,
           -- Un tramo de la red de cimentación (fase 2.5) mide el eje MENOS lo que recortan sus nodos (la esquina se cuenta una vez); un trazo suelto no recorta nada.
           case when ct.trazo_id is not null then coalesce(mt.recorte_ini_m, 0) + coalesce(mt.recorte_fin_m, 0) else 0 end as recorte_m
      from zapata_corrida_zona c
      join trazo t on t.id = c.trazo_id
      left join cimentacion_tramo ct on ct.trazo_id = c.trazo_id
      left join muro_tramo mt on mt.trazo_id = ct.trazo_id
"""


def _fila(f: Any) -> dict[str, Any]:
    d = dict(f)
    d["geojson"] = json.loads(d["geojson"]) if d.get("geojson") else None
    return d


class RepositorioZapatasCorridasDeZonaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_SELECCION + " where c.zona_id = :z order by c.created_at, c.id"), {"z": str(zona_id)})).mappings().all()
        return [_fila(f) for f in filas]

    async def uno(self, zapata_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where c.id = :c"), {"c": str(zapata_id)})).mappings().first()
        return _fila(fila) if fila else None

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        nuevo = (
            await self._sesion.execute(
                text(
                    """
                    insert into zapata_corrida_zona (org_id, zona_id, elemento_clave, trazo_id, ancho_cm, peralte_cm, cota_desplante_m, punto_nivel_id, cota_terreno_m,
                                                     holgura_zanja_cm, ancho_de_lo_que_desplanta_cm, varilla_transversal, separacion_transversal_cm,
                                                     varilla_longitudinal, separacion_longitudinal_cm, recubrimiento_cm, espacio_id, autor_id)
                    select app.current_org_id(), :z, :clave, cast(:trazo as uuid), :ancho, :peralte, :desplante, cast(:punto as uuid), :terreno, :holgura, :encima,
                           :vt, :st, :vl, :sl, :rec, cast(:espacio as uuid), :autor
                    returning id
                    """
                ),
                {**self._valores(datos), "z": str(zona_id), "autor": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def actualizar(self, zapata_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                "update zapata_corrida_zona set elemento_clave = :clave, trazo_id = cast(:trazo as uuid), ancho_cm = :ancho, peralte_cm = :peralte, "
                "cota_desplante_m = :desplante, punto_nivel_id = cast(:punto as uuid), cota_terreno_m = :terreno, holgura_zanja_cm = :holgura, "
                "ancho_de_lo_que_desplanta_cm = :encima, varilla_transversal = :vt, separacion_transversal_cm = :st, varilla_longitudinal = :vl, "
                "separacion_longitudinal_cm = :sl, recubrimiento_cm = :rec, espacio_id = cast(:espacio as uuid) where id = :c"
            ),
            {**self._valores(datos), "c": str(zapata_id)},
        )

    async def eliminar(self, zapata_id: UUID) -> None:
        await self._sesion.execute(text("delete from zapata_corrida_zona where id = :c"), {"c": str(zapata_id)})

    async def con_la_linea(self, trazo_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select id from zapata_corrida_zona where trazo_id = :t"), {"t": str(trazo_id)})).first()
        return UUID(str(fila[0])) if fila else None

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "clave": d["elemento_clave"], "trazo": str(d["trazo_id"]), "ancho": d["ancho_cm"], "peralte": d["peralte_cm"], "desplante": d.get("cota_desplante_m"),
            "punto": str(d["punto_nivel_id"]) if d.get("punto_nivel_id") else None, "terreno": d.get("cota_terreno_m"), "holgura": d["holgura_zanja_cm"],
            "encima": d["ancho_de_lo_que_desplanta_cm"], "vt": d["varilla_transversal"], "st": d["separacion_transversal_cm"], "vl": d["varilla_longitudinal"],
            "sl": d["separacion_longitudinal_cm"], "rec": d["recubrimiento_cm"], "espacio": str(d["espacio_id"]) if d.get("espacio_id") else None,
        }

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        fila = (await self._sesion.execute(text("select 1 from espacio where id = :e and obra_id = :o"), {"e": str(espacio_id), "o": str(obra_id)})).first()
        return fila is not None
