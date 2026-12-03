"""SQL de las salidas y recorridos de la instalación hidrosanitaria de las zonas de losa (migración 0153). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioInstalacionesHidrosanitariasDeZonaSQL"]

_SELECCION = """
    select i.id, i.zona_id, i.elemento_clave, i.trazo_id, i.aparato, i.variante, i.con_ranura, i.con_mueble, i.diametro, i.servicio_de_agua, i.subida_m, i.espacio_id, i.created_at,
           ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson,
           coalesce((select array_agg(c.salida_id order by c.created_at, c.salida_id) from instalacion_hidrosanitaria_conexion c where c.recorrido_id = i.id), '{}') as conectadas
      from instalacion_hidrosanitaria_zona i
      join trazo t on t.id = i.trazo_id
"""


def _fila(f: Any) -> dict[str, Any]:
    d = dict(f)
    d["geojson"] = json.loads(d["geojson"]) if d.get("geojson") else None
    d["conectadas"] = [UUID(str(x)) for x in (d.get("conectadas") or [])]
    return d


class RepositorioInstalacionesHidrosanitariasDeZonaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_SELECCION + " where i.zona_id = :z order by i.created_at, i.id"), {"z": str(zona_id)})).mappings().all()
        return [_fila(f) for f in filas]

    async def uno(self, instalacion_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where i.id = :i"), {"i": str(instalacion_id)})).mappings().first()
        return _fila(fila) if fila else None

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        nuevo = (
            await self._sesion.execute(
                text(
                    """
                    insert into instalacion_hidrosanitaria_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, con_ranura, con_mueble, diametro, servicio_de_agua,
                                                                 subida_m, espacio_id, autor_id)
                    select app.current_org_id(), :z, :clave, cast(:trazo as uuid), :aparato, :variante, :ranura, :mueble, :diametro, :agua, :subida, cast(:espacio as uuid), :autor
                    returning id
                    """
                ),
                {**self._valores(datos), "z": str(zona_id), "autor": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def actualizar(self, instalacion_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                "update instalacion_hidrosanitaria_zona set elemento_clave = :clave, trazo_id = cast(:trazo as uuid), aparato = :aparato, variante = :variante, con_ranura = :ranura, "
                "con_mueble = :mueble, diametro = :diametro, servicio_de_agua = :agua, subida_m = :subida, espacio_id = cast(:espacio as uuid) where id = :i"
            ),
            {**self._valores(datos), "i": str(instalacion_id)},
        )

    async def eliminar(self, instalacion_id: UUID) -> None:
        await self._sesion.execute(text("delete from instalacion_hidrosanitaria_zona where id = :i"), {"i": str(instalacion_id)})

    async def con_el_trazo(self, trazo_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select id from instalacion_hidrosanitaria_zona where trazo_id = :t"), {"t": str(trazo_id)})).first()
        return UUID(str(fila[0])) if fila else None

    async def conectar(self, recorrido_id: UUID, salida_ids: list[UUID]) -> None:
        await self._sesion.execute(text("delete from instalacion_hidrosanitaria_conexion where recorrido_id = :r"), {"r": str(recorrido_id)})
        for salida in salida_ids:
            await self._sesion.execute(
                text("insert into instalacion_hidrosanitaria_conexion (org_id, recorrido_id, salida_id) select app.current_org_id(), :r, :s"),
                {"r": str(recorrido_id), "s": str(salida)},
            )

    async def recorrido_de(self, salida_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select recorrido_id from instalacion_hidrosanitaria_conexion where salida_id = :s"), {"s": str(salida_id)})).first()
        return UUID(str(fila[0])) if fila else None

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        fila = (await self._sesion.execute(text("select 1 from espacio where id = :e and obra_id = :o"), {"e": str(espacio_id), "o": str(obra_id)})).first()
        return fila is not None

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "clave": d["elemento_clave"], "trazo": str(d["trazo_id"]), "aparato": d.get("aparato"), "variante": d.get("variante"), "ranura": d.get("con_ranura", True),
            "mueble": d.get("con_mueble", False), "diametro": d.get("diametro"), "agua": d.get("servicio_de_agua"), "subida": d.get("subida_m", 0.0),
            "espacio": str(d["espacio_id"]) if d.get("espacio_id") else None,
        }
