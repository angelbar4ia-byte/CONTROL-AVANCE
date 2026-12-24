"""SQL de los muebles de instalación (0232): qué recorrido salió de qué elemento de qué mueble puesto, los juegos y lo que hace falta para acomodarlos."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.artefacto_general import ErrorDeArtefactoGeneral

__all__ = ["RepositorioMueblesSQL"]

# La columna de `recorrido_de_artefacto` que apunta a cada instalación y la tabla donde vive el recorrido.
_TABLAS = {
    "SAL-ELE": ("electrica_id", "instalacion_electrica_zona"),
    "SAL-HID": ("hidrosanitaria_id", "instalacion_hidrosanitaria_zona"),
    "SAL-SAN": ("hidrosanitaria_id", "instalacion_hidrosanitaria_zona"),
    "SAL-GAS": ("gas_id", "instalacion_gas_zona"),
}
_RECORRIDOS = " union all ".join(
    f"select r.colocado_id, r.elemento_uid, r.familia, i.id as recorrido_id, i.elemento_clave, i.trazado, i.trazo_id, i.espacio_id, i.zona_id "  # noqa: S608
    f"from recorrido_de_artefacto r join {tabla} i on i.id = r.{columna}"
    for columna, tabla in dict(_TABLAS.values()).items()
)


def _ids(ids: Sequence[Any]) -> list[str]:
    return [str(i) for i in ids]


class RepositorioMueblesSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **valores: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), valores)).mappings().all()]

    # -- El catálogo --------------------------------------------------------------------------------------------------------------------------------

    async def conceptos_por_clave(self, claves: Sequence[str]) -> dict[str, dict[str, Any]]:
        filas = await self._filas(
            "select c.id, upper(c.clave) as clave, c.estatus = 'activo' as activo from concepto c where upper(c.clave) = any(cast(:k as text[])) and c.tipo = 'concepto'",
            k=[c.upper() for c in claves],
        )
        return {f["clave"]: f for f in filas}

    # -- Los recorridos de un mueble ----------------------------------------------------------------------------------------------------------------

    async def puntos(self, colocado_ids: Sequence[Any]) -> list[dict[str, Any]]:
        """Los que están puestos en un punto del plano, con su punto y su hoja."""
        filas = await self._filas(
            "select ac.id, ac.obra_id, ac.trazo_id, ac.artefacto_id, ac.tipo, ac.espacio_id, ac.opciones, ac.giro_grados, t.plano_id, "
            "ST_AsGeoJSON(t.geometria, 9, 0) as geojson from artefacto_colocado ac join trazo t on t.id = ac.trazo_id "
            "where ac.id = any(cast(:i as uuid[])) and geometrytype(t.geometria) = 'POINT' order by ac.created_at, ac.id",
            i=_ids(colocado_ids),
        )
        return [{**f, "geojson": json.loads(f["geojson"])} for f in filas]

    async def colocados_de_la_hoja(self, plano_id: UUID) -> list[Any]:
        return [f["id"] for f in await self._filas("select ac.id from artefacto_colocado ac join trazo t on t.id = ac.trazo_id where t.plano_id = :p", p=str(plano_id))]

    async def colocados_de_los_trazos(self, trazo_ids: Sequence[Any]) -> list[Any]:
        filas = await self._filas("select id from artefacto_colocado where trazo_id = any(cast(:t as uuid[]))", t=_ids(trazo_ids))
        return [f["id"] for f in filas]

    async def recorridos(self, colocado_ids: Sequence[Any]) -> list[dict[str, Any]]:
        if not colocado_ids:
            return []
        return await self._filas(f"select * from ({_RECORRIDOS}) r where r.colocado_id = any(cast(:i as uuid[]))", i=_ids(colocado_ids))  # noqa: S608

    async def de_recorridos(self, recorrido_ids: Sequence[Any]) -> list[dict[str, Any]]:
        if not recorrido_ids:
            return []
        return await self._filas(f"select * from ({_RECORRIDOS}) r where r.recorrido_id = any(cast(:i as uuid[]))", i=_ids(recorrido_ids))  # noqa: S608

    async def conectar(self, *, obra_id: Any, colocado_id: Any, elemento_uid: str, familia: str, elemento_clave: str, recorrido_id: UUID) -> None:
        columna = _TABLAS[elemento_clave][0]
        await self._sesion.execute(
            text(
                f"insert into recorrido_de_artefacto (org_id, obra_id, colocado_id, elemento_uid, familia, {columna}) "  # noqa: S608
                "values (app.current_org_id(), :o, :c, :u, :f, :r)"
            ),
            {"o": str(obra_id), "c": str(colocado_id), "u": elemento_uid, "f": familia, "r": str(recorrido_id)},
        )

    async def desconectar(self, colocado_id: Any, elemento_uid: str, familia: str) -> None:
        await self._sesion.execute(
            text("delete from recorrido_de_artefacto where colocado_id = :c and elemento_uid = :u and familia = :f"),
            {"c": str(colocado_id), "u": elemento_uid, "f": familia},
        )

    # -- Los juegos ---------------------------------------------------------------------------------------------------------------------------------

    async def juegos(self, juego_id: UUID | None = None) -> list[dict[str, Any]]:
        filas = await self._filas(
            "select j.id, j.nombre, j.orden, p.artefacto_raiz_id as raiz_id, p.tipo, p.dx_m, p.dy_m, p.giro_grados from juego_de_muebles j "
            "left join juego_de_muebles_pieza p on p.juego_id = j.id where cast(:j as uuid) is null or j.id = cast(:j as uuid) "
            "order by j.orden, lower(j.nombre), j.id, p.orden",
            j=str(juego_id) if juego_id else None,
        )
        juegos: dict[Any, dict[str, Any]] = {}
        for f in filas:
            juego = juegos.setdefault(f["id"], {"id": f["id"], "nombre": f["nombre"], "orden": f["orden"], "piezas": []})
            if f["raiz_id"] is not None:
                juego["piezas"].append({"raiz_id": f["raiz_id"], "tipo": f["tipo"], "dx_m": f["dx_m"], "dy_m": f["dy_m"], "giro_grados": f["giro_grados"]})
        return list(juegos.values())

    async def crear_juego(self, *, juego_id: UUID, nombre: str, orden: int, piezas: Sequence[dict[str, Any]], autor_id: UUID) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text("insert into juego_de_muebles (id, org_id, nombre, orden, autor_id) values (:i, app.current_org_id(), :n, :o, :a)"),
                    {"i": str(juego_id), "n": nombre, "o": orden, "a": str(autor_id)},
                )
        except IntegrityError as e:
            raise ErrorDeArtefactoGeneral(f"Ya hay un juego que se llama «{nombre}».") from e
        await self._sesion.execute(
            text(
                "insert into juego_de_muebles_pieza (org_id, juego_id, artefacto_raiz_id, tipo, dx_m, dy_m, giro_grados, orden) "
                "select app.current_org_id(), :j, x.raiz_id, x.tipo, x.dx_m, x.dy_m, coalesce(x.giro_grados, 0), x.orden "
                "from jsonb_to_recordset(cast(:p as jsonb)) as x(raiz_id uuid, tipo text, dx_m numeric, dy_m numeric, giro_grados numeric, orden int)"
            ),
            {"j": str(juego_id), "p": json.dumps([{**p, "raiz_id": str(p["raiz_id"]), "orden": n} for n, p in enumerate(piezas)], default=float)},
        )

    async def eliminar_juego(self, juego_id: UUID) -> bool:
        r = await self._sesion.execute(text("delete from juego_de_muebles where id = :i returning id"), {"i": str(juego_id)})
        return r.first() is not None

    async def cuarto_en(self, plano_id: UUID, punto_wkt: str) -> dict[str, Any] | None:
        """El cuarto dibujado de la hoja donde cae el punto (el menor, si hay uno dentro de otro): su id y su contorno."""
        filas = await self._filas(
            """
            with cuartos as materialized (
              select e.id, ST_MakeValid(coalesce(e.geometria_pano, e.geometria_ejes)) as g from espacio e where e.plano_id = :p
            )
            select c.id, ST_AsGeoJSON(c.g, 9, 0) as geojson from cuartos c
             where ST_Contains(c.g, ST_GeomFromText(:w, 0)) and geometrytype(c.g) = 'POLYGON'
             order by ST_Area(c.g), c.id limit 1
            """,
            p=str(plano_id), w=punto_wkt,
        )
        if not filas:
            return None
        anillo = json.loads(filas[0]["geojson"])["coordinates"][0][:-1]
        return {"espacio_id": filas[0]["id"], "contorno": [(float(x), float(y)) for x, y, *_ in anillo]}

    async def puntos_de_los_muebles(self, plano_id: UUID) -> list[tuple[float, float]]:
        filas = await self._filas(
            "select ST_X(t.geometria) as x, ST_Y(t.geometria) as y from artefacto_colocado ac join trazo t on t.id = ac.trazo_id "
            "where t.plano_id = :p and geometrytype(t.geometria) = 'POINT'",
            p=str(plano_id),
        )
        return [(float(f["x"]), float(f["y"])) for f in filas]
