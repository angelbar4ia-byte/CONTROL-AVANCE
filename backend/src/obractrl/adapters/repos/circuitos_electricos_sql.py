"""SQL de los circuitos eléctricos (migración 0243). RLS por organización; los que se arman solos los escribe quien ve la obra y los hechos a mano, Control de obra."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioCircuitosElectricosSQL"]

_PUNTO_O_LINEA = "ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0)"
_COLUMNAS = ("numero", "clase", "polos", "amperes", "calibre", "tierra", "a_mano")


def _con_geojson(filas: Sequence[Any]) -> list[dict[str, Any]]:
    return [{**dict(f), "geojson": json.loads(f["geojson"]) if f["geojson"] else None} for f in filas]


class RepositorioCircuitosElectricosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **valores: Any) -> list[Any]:
        return list((await self._sesion.execute(text(sql), valores)).mappings().all())

    async def _escribir(self, sql: str, valores: Any) -> None:
        await self._sesion.execute(text(sql), valores)

    async def bloquear(self, obra_id: UUID) -> None:
        await self._sesion.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"circuitos:{obra_id}"})

    async def hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        filas = await self._filas("select obra_id, version, escala_m_por_unidad from plano where id = :p", p=str(plano_id))
        return dict(filas[0]) if filas else None

    async def salidas(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        return _con_geojson(
            await self._filas(
                "select i.id, i.zona_id, i.trazo_id, i.aparato, i.variante, i.tipo, i.con_cableado, i.con_mecanismo, i.espacio_id, t.fuente::text as fuente, "
                f"{_PUNTO_O_LINEA} as geojson from instalacion_electrica_zona i join trazo t on t.id = i.trazo_id "  # noqa: S608
                "where t.plano_id = :p and t.version_plano = :v and i.elemento_clave = 'SAL-ELE' order by i.created_at, i.id",
                p=str(plano_id), v=version,
            )
        )

    async def puestos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        return [
            dict(f)
            for f in await self._filas(
                "select ac.id, t.fuente::text as fuente from artefacto_colocado ac join trazo t on t.id = ac.trazo_id "
                "where t.plano_id = :p and t.version_plano = :v and geometrytype(t.geometria) = 'POINT' order by ac.created_at, ac.id",
                p=str(plano_id), v=version,
            )
        ]

    async def recorridos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        return _con_geojson(
            await self._filas(
                "select i.id, i.elemento_clave, i.trazo_id, i.trazado, i.calibre, i.tierra, i.espacio_id, i.tipo_de_ducto, i.diametro, i.conductores, i.subida_m, r.colocado_id, r.elemento_uid, "
                "coalesce((select array_agg(c.salida_id order by c.created_at, c.salida_id) from instalacion_electrica_conexion c where c.recorrido_id = i.id), '{}') as conectadas, "
                f"{_PUNTO_O_LINEA} as geojson from instalacion_electrica_zona i join trazo t on t.id = i.trazo_id "  # noqa: S608
                "left join recorrido_de_artefacto r on r.electrica_id = i.id "
                "where t.plano_id = :p and t.version_plano = :v and i.elemento_clave like 'REC-%' order by i.created_at, i.id",
                p=str(plano_id), v=version,
            )
        )

    async def circuitos(self, plano_id: UUID, version: int) -> list[dict[str, Any]]:
        filas = await self._filas(
            "select c.id, c.numero, c.clase, c.polos, c.amperes, c.calibre, c.tierra, c.a_mano, s.id as fila_id, "
            "coalesce(s.salida_id::text, s.colocado_id::text || ':' || s.elemento_uid) as salida "
            "from circuito_electrico c left join circuito_salida s on s.circuito_id = c.id "
            "where c.plano_id = :p and c.version_plano = :v order by c.numero, c.id, s.created_at, s.id",
            p=str(plano_id), v=version,
        )
        circuitos: dict[Any, dict[str, Any]] = {}
        for f in filas:
            c = circuitos.setdefault(f["id"], {"id": f["id"], **{k: f[k] for k in _COLUMNAS}, "miembros": []})
            if f["fila_id"] is not None:
                c["miembros"].append({"fila_id": f["fila_id"], "salida": f["salida"]})
        return list(circuitos.values())

    async def numeros_de_otras_hojas(self, obra_id: UUID, plano_id: UUID, version: int) -> list[int]:
        filas = await self._filas(
            "select numero from circuito_electrico where obra_id = :o and not (plano_id = :p and version_plano = :v)", o=str(obra_id), p=str(plano_id), v=version
        )
        return [int(f["numero"]) for f in filas]

    async def espacios(self, obra_id: UUID) -> dict[str, dict[str, Any]]:
        return {str(f["id"]): dict(f) for f in await self._filas("select id, nombre, tipo from espacio where obra_id = :o", o=str(obra_id))}

    async def circuito(self, circuito_id: UUID) -> dict[str, Any] | None:
        filas = await self._filas(
            "select id, obra_id, plano_id, version_plano, numero, clase, polos, amperes, calibre, tierra, a_mano from circuito_electrico where id = :i", i=str(circuito_id)
        )
        return dict(filas[0]) if filas else None

    async def de_los_trazos(self, plano_id: UUID) -> dict[UUID, tuple[int, str]]:
        """``trazo → (número, clase)`` de los puntos de salida y de las líneas de recorrido de la hoja que van en un circuito."""
        filas = await self._filas(
            "select x.trazo_id, c.numero, c.clase from ("
            "select i.trazo_id, s.circuito_id from circuito_salida s join instalacion_electrica_zona i on i.id = s.salida_id "
            "union select ac.trazo_id, s.circuito_id from circuito_salida s join artefacto_colocado ac on ac.id = s.colocado_id "
            "union select i.trazo_id, s.circuito_id from instalacion_electrica_conexion k join circuito_salida s on s.salida_id = k.salida_id "
            "join instalacion_electrica_zona i on i.id = k.recorrido_id "
            "union select i.trazo_id, s.circuito_id from recorrido_de_artefacto r join circuito_salida s on s.colocado_id = r.colocado_id and s.elemento_uid = r.elemento_uid "
            "join instalacion_electrica_zona i on i.id = r.electrica_id"
            ") x join circuito_electrico c on c.id = x.circuito_id where c.plano_id = :p order by c.numero desc",
            p=str(plano_id),
        )
        # Un mueble con salidas en dos circuitos lleva el de número menor.
        return {UUID(str(f["trazo_id"])): (int(f["numero"]), f["clase"]) for f in filas}

    async def arcos_de_circuito(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        """De esos trazos, las líneas de recorrido automático de una salida que va en un circuito."""
        if not trazo_ids:
            return set()
        filas = await self._filas(
            "select i.trazo_id from instalacion_electrica_zona i where i.trazo_id = any(cast(:t as uuid[])) and i.elemento_clave like 'REC-%' and i.trazado = 'auto' and ("
            "exists (select 1 from instalacion_electrica_conexion k join circuito_salida s on s.salida_id = k.salida_id where k.recorrido_id = i.id) "
            "or exists (select 1 from recorrido_de_artefacto r join circuito_salida s on s.colocado_id = r.colocado_id and s.elemento_uid = r.elemento_uid where r.electrica_id = i.id))",
            t=[str(i) for i in trazo_ids],
        )
        return {UUID(str(f["trazo_id"])) for f in filas}

    async def hay_puntos_electricos(self, trazo_ids: Sequence[UUID]) -> bool:
        """¿Entre esos trazos va el punto de una salida eléctrica, de un mueble que las trae o de un centro de carga?"""
        if not trazo_ids:
            return False
        filas = await self._filas(
            "select 1 as hay from trazo t where t.id = any(cast(:t as uuid[])) and ("
            "exists (select 1 from instalacion_electrica_zona i where i.trazo_id = t.id and i.elemento_clave = 'SAL-ELE') "
            "or exists (select 1 from artefacto_colocado ac join circuito_salida s on s.colocado_id = ac.id where ac.trazo_id = t.id) "
            "or exists (select 1 from origen_de_instalacion o where o.trazo_id = t.id and o.servicio = 'electrica')) limit 1",
            t=[str(i) for i in trazo_ids],
        )
        return bool(filas)

    async def hojas_de_trazos(self, trazo_ids: Sequence[UUID]) -> set[UUID]:
        if not trazo_ids:
            return set()
        filas = await self._filas(
            "select distinct t.plano_id from trazo t where t.id = any(cast(:t as uuid[])) and ("
            "exists (select 1 from instalacion_electrica_zona i where i.trazo_id = t.id and i.elemento_clave = 'SAL-ELE') "
            "or exists (select 1 from origen_de_instalacion o where o.trazo_id = t.id and o.servicio = 'electrica'))",
            t=[str(i) for i in trazo_ids],
        )
        return {UUID(str(f["plano_id"])) for f in filas}

    async def agregar_circuito(self, *, circuito_id: UUID, obra_id: UUID, plano_id: UUID, version: int, datos: dict[str, Any]) -> None:
        await self._escribir(
            "insert into circuito_electrico (id, org_id, obra_id, plano_id, version_plano, numero, clase, polos, amperes, calibre, tierra, a_mano) "
            "values (:id, app.current_org_id(), :obra, :plano, :version, :numero, :clase, :polos, :amperes, :calibre, :tierra, :a_mano)",
            {"id": str(circuito_id), "obra": str(obra_id), "plano": str(plano_id), "version": version, **{k: datos[k] for k in _COLUMNAS}},
        )

    async def cambiar_circuito(self, circuito_id: UUID, datos: dict[str, Any]) -> None:
        await self._escribir(
            "update circuito_electrico set numero = :numero, clase = :clase, polos = :polos, amperes = :amperes, calibre = :calibre, tierra = :tierra, a_mano = :a_mano where id = :id",
            {"id": str(circuito_id), **{k: datos[k] for k in _COLUMNAS}},
        )

    async def borrar_circuitos(self, circuito_ids: Sequence[UUID]) -> None:
        if circuito_ids:
            await self._escribir("delete from circuito_electrico where id = any(cast(:i as uuid[]))", {"i": [str(i) for i in circuito_ids]})

    async def quitar_miembros(self, fila_ids: Sequence[UUID]) -> None:
        if fila_ids:
            await self._escribir("delete from circuito_salida where id = any(cast(:i as uuid[]))", {"i": [str(i) for i in fila_ids]})

    async def agregar_miembros(self, miembros: Sequence[tuple[UUID, str]]) -> None:
        if not miembros:
            return
        filas = []
        for circuito, salida in miembros:
            colocado, _, uid = salida.partition(":")
            filas.append({"c": str(circuito), "s": None if uid else salida, "k": colocado if uid else None, "u": uid or None})
        await self._escribir(
            "insert into circuito_salida (org_id, circuito_id, salida_id, colocado_id, elemento_uid) values (app.current_org_id(), :c, cast(:s as uuid), cast(:k as uuid), :u)",
            filas,
        )

    async def cambiar_cableado(self, recorrido_id: UUID, *, calibre: str, tierra: str | None, espacio_id: UUID | None) -> None:
        await self._escribir(
            "update instalacion_electrica_zona set calibre = :c, tierra = :t, espacio_id = cast(:e as uuid) where id = :i",
            {"c": calibre, "t": tierra, "e": str(espacio_id) if espacio_id else None, "i": str(recorrido_id)},
        )
