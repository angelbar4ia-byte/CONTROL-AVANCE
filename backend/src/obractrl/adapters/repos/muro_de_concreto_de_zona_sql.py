"""SQL de los muros de concreto de las zonas de losa (migración 0151). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioMurosDeConcretoDeZonaSQL"]

_SELECCION = """
    select m.id, m.zona_id, m.elemento_clave, m.trazo_id, m.espesor_cm, m.parrillas, m.varilla_vertical, m.separacion_vertical_cm,
           m.varilla_horizontal, m.separacion_horizontal_cm, m.espacio_id, m.created_at
      from muro_concreto_zona m
"""


class RepositorioMurosDeConcretoDeZonaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def de_la_zona(self, zona_id: UUID) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text(_SELECCION + " where m.zona_id = :z order by m.created_at, m.id"), {"z": str(zona_id)})).mappings().all()
        return [dict(f) for f in filas]

    async def uno(self, muro_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where m.id = :m"), {"m": str(muro_id)})).mappings().first()
        return dict(fila) if fila else None

    async def agregar(self, *, zona_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        nuevo = (
            await self._sesion.execute(
                text(
                    """
                    insert into muro_concreto_zona (org_id, zona_id, elemento_clave, trazo_id, espesor_cm, parrillas, varilla_vertical, separacion_vertical_cm,
                                                    varilla_horizontal, separacion_horizontal_cm, espacio_id, autor_id)
                    select app.current_org_id(), :z, :clave, cast(:trazo as uuid), :espesor, :parrillas, :vv, :sv, :vh, :sh, cast(:espacio as uuid), :autor
                    returning id
                    """
                ),
                {**self._valores(datos), "z": str(zona_id), "autor": str(autor_id)},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def actualizar(self, muro_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                "update muro_concreto_zona set elemento_clave = :clave, trazo_id = cast(:trazo as uuid), espesor_cm = :espesor, parrillas = :parrillas, "
                "varilla_vertical = :vv, separacion_vertical_cm = :sv, varilla_horizontal = :vh, separacion_horizontal_cm = :sh, "
                "espacio_id = cast(:espacio as uuid) where id = :m"
            ),
            {**self._valores(datos), "m": str(muro_id)},
        )

    async def eliminar(self, muro_id: UUID) -> None:
        await self._sesion.execute(text("delete from muro_concreto_zona where id = :m"), {"m": str(muro_id)})

    async def con_la_linea(self, trazo_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select id from muro_concreto_zona where trazo_id = :t"), {"t": str(trazo_id)})).first()
        return UUID(str(fila[0])) if fila else None

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "clave": d["elemento_clave"], "trazo": str(d["trazo_id"]), "espesor": d["espesor_cm"], "parrillas": d["parrillas"], "vv": d["varilla_vertical"],
            "sv": d["separacion_vertical_cm"], "vh": d["varilla_horizontal"], "sh": d["separacion_horizontal_cm"],
            "espacio": str(d["espacio_id"]) if d.get("espacio_id") else None,
        }

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        fila = (await self._sesion.execute(text("select 1 from espacio where id = :e and obra_id = :o"), {"e": str(espacio_id), "o": str(obra_id)})).first()
        return fila is not None
