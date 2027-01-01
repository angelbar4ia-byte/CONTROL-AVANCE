"""SQL de las salidas y recorridos de la instalación eléctrica de las zonas de losa (migración 0156). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioInstalacionesElectricasDeZonaSQL"]

_SELECCION = """
    select i.id, i.zona_id, i.elemento_clave, i.trazo_id, i.aparato, i.variante, i.tipo, i.con_ranura, i.con_cableado, i.con_mecanismo, i.tipo_de_ducto, i.diametro, i.calibre,
           i.conductores, i.tierra, i.subida_m, i.espacio_id, i.trazado, i.created_at,
           ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson,
           coalesce((select array_agg(c.salida_id order by c.created_at, c.salida_id) from instalacion_electrica_conexion c where c.recorrido_id = i.id), '{}') as conectadas
      from instalacion_electrica_zona i
      join trazo t on t.id = i.trazo_id
"""


def _fila(f: Any) -> dict[str, Any]:
    d = dict(f)
    d["geojson"] = json.loads(d["geojson"]) if d.get("geojson") else None
    d["conectadas"] = [UUID(str(x)) for x in (d.get("conectadas") or [])]
    return d


class RepositorioInstalacionesElectricasDeZonaSQL:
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
                    insert into instalacion_electrica_zona (org_id, zona_id, elemento_clave, trazo_id, aparato, variante, tipo, con_ranura, con_cableado, con_mecanismo, tipo_de_ducto,
                                                            diametro, calibre, conductores, subida_m, espacio_id, autor_id, trazado, tierra)
                    select app.current_org_id(), :z, :clave, cast(:trazo as uuid), :aparato, :variante, :tipo, :ranura, :cableado, :mecanismo, :ducto, :diametro, :calibre, :conductores,
                           :subida, cast(:espacio as uuid), :autor, :trazado, :tierra
                    returning id
                    """
                ),
                {**self._valores(datos), "z": str(zona_id), "autor": str(autor_id), "trazado": datos.get("trazado", "manual"), "tierra": datos.get("tierra")},
            )
        ).scalar_one()
        return UUID(str(nuevo))

    async def actualizar(self, instalacion_id: UUID, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                "update instalacion_electrica_zona set elemento_clave = :clave, trazo_id = cast(:trazo as uuid), aparato = :aparato, variante = :variante, tipo = :tipo, "
                "con_ranura = :ranura, con_cableado = :cableado, con_mecanismo = :mecanismo, tipo_de_ducto = :ducto, diametro = :diametro, calibre = :calibre, conductores = :conductores, "
                "subida_m = :subida, espacio_id = cast(:espacio as uuid), "
                # La tierra la pone el circuito; quien cambia el recorrido no la pierde.
                "tierra = case when :clave = 'REC-CAB' then tierra end where id = :i"
            ),
            {**self._valores(datos), "i": str(instalacion_id)},
        )

    async def eliminar(self, instalacion_id: UUID) -> None:
        await self._sesion.execute(text("delete from instalacion_electrica_zona where id = :i"), {"i": str(instalacion_id)})

    async def con_el_trazo(self, trazo_id: UUID) -> UUID | None:
        fila = (await self._sesion.execute(text("select id from instalacion_electrica_zona where trazo_id = :t"), {"t": str(trazo_id)})).first()
        return UUID(str(fila[0])) if fila else None

    async def conectar(self, recorrido_id: UUID, salida_ids: list[UUID]) -> None:
        await self._sesion.execute(text("delete from instalacion_electrica_conexion where recorrido_id = :r"), {"r": str(recorrido_id)})
        for salida in salida_ids:
            # La base pone la `familia` (ducto o cable) según el recorrido.
            await self._sesion.execute(
                text("insert into instalacion_electrica_conexion (org_id, recorrido_id, salida_id, familia) select app.current_org_id(), :r, :s, 'ducto'"),
                {"r": str(recorrido_id), "s": str(salida)},
            )

    async def recorrido_de(self, salida_id: UUID, familia: str) -> UUID | None:
        fila = (
            await self._sesion.execute(
                text("select recorrido_id from instalacion_electrica_conexion where salida_id = :s and familia = :f"), {"s": str(salida_id), "f": familia}
            )
        ).first()
        return UUID(str(fila[0])) if fila else None

    async def recorridos_de_la_salida(self, salida_id: UUID) -> list[dict[str, Any]]:
        """Los recorridos (ducto y cableado) conectados a la salida: `{id, elemento_clave, trazo_id, trazado}`."""
        filas = (
            await self._sesion.execute(
                text(
                    "select i.id, i.elemento_clave, i.trazo_id, i.trazado, i.espacio_id from instalacion_electrica_zona i join instalacion_electrica_conexion c on c.recorrido_id = i.id "
                    "where c.salida_id = :s order by i.created_at, i.id"
                ),
                {"s": str(salida_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def salidas_de_la_hoja(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(text(_SELECCION + " where t.plano_id = :p and i.elemento_clave like 'SAL-%' order by i.created_at, i.id"), {"p": str(plano_id)})
        ).mappings().all()
        return [_fila(f) for f in filas]

    async def fijar_trazado(self, instalacion_id: UUID, trazado: str) -> None:
        await self._sesion.execute(text("update instalacion_electrica_zona set trazado = :t where id = :i"), {"t": trazado, "i": str(instalacion_id)})

    async def fijar_espacio(self, instalacion_id: UUID, espacio_id: UUID | None) -> None:
        await self._sesion.execute(text("update instalacion_electrica_zona set espacio_id = :e where id = :i"), {"e": str(espacio_id) if espacio_id else None, "i": str(instalacion_id)})

    async def de_trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_SELECCION + " where i.trazo_id = :t"), {"t": str(trazo_id)})).mappings().first()
        return _fila(fila) if fila else None

    async def espacio_existe(self, obra_id: UUID, espacio_id: UUID) -> bool:
        fila = (await self._sesion.execute(text("select 1 from espacio where id = :e and obra_id = :o"), {"e": str(espacio_id), "o": str(obra_id)})).first()
        return fila is not None

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "clave": d["elemento_clave"], "trazo": str(d["trazo_id"]), "aparato": d.get("aparato"), "variante": d.get("variante"), "tipo": d.get("tipo"),
            "ranura": d.get("con_ranura", True), "cableado": d.get("con_cableado", True), "mecanismo": d.get("con_mecanismo", True), "ducto": d.get("tipo_de_ducto"),
            "diametro": d.get("diametro"), "calibre": d.get("calibre"), "conductores": d.get("conductores"), "subida": d.get("subida_m", 0.0),
            "espacio": str(d["espacio_id"]) if d.get("espacio_id") else None,
        }
