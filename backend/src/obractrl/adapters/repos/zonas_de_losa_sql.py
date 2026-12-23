"""SQL de las zonas de losa (migración 0137): zonas, polígonos con rol de losa y puntos de nivel exterior. RLS por organización."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.memoria_de_lectura import recordada
from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import niveles_de_la_obra
from obractrl.domain.cuantificacion.zonas_de_losa import ErrorDeZonaDeLosa

__all__ = ["RepositorioZonasDeLosaSQL"]

# La zona hereda las cotas de su nivel de obra y puede ajustarlas (fase 1.2): lo que sale aquí son las cotas EFECTIVAS (el ajuste de la zona o, si no, el del nivel); las
# `ajusta_*` dicen cuáles son ajuste propio. `nivel` es el nombre del nivel del catálogo; `nivel_id` es su id (el de las actividades del árbol).
_DESDE_ZONA = "losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id join nivel nv on nv.id = n.nivel_id"
_PISO_PB = (
    "coalesce((select pb.cota_piso_m from nivel_de_obra pb join nivel pn on pn.id = pb.nivel_id where pb.obra_id = n.obra_id and pb.tipo = 'planta' "
    "order by (pn.numero_de_nivel = 1) desc nulls last, pb.cota_piso_m nulls last, pn.orden limit 1), 0)"
)
_COLUMNAS_ZONA = (
    "z.id, z.plano_id, z.nivel_de_obra_id, n.obra_id, n.nivel_id, n.tipo as tipo_de_nivel, nv.descripcion as nivel, z.nombre, z.arranca_en_id, z.nodo_id, "
    "coalesce(z.cota_piso_m, n.cota_piso_m, 0) as cota_piso_m, "
    "coalesce(z.altura_libre_m, n.altura_entrepiso_m - n.espesor_losa_m) as altura_libre_m, "
    "coalesce(z.espesor_m, n.espesor_losa_m) as espesor_m, "
    "z.cota_piso_m is not null as ajusta_cota_piso, z.altura_libre_m is not null as ajusta_altura_libre, z.espesor_m is not null as ajusta_espesor, "
    "n.cota_piso_m as cota_del_nivel_m, "
    # El piso terminado de planta baja de la obra (el nivel `planta` de número 1 o el más bajo; 0 por la convención de cotas): hasta ahí llega la altura de lo que se
    # desplanta en la cimentación (fase 2.5).
    f"{_PISO_PB} as cota_piso_pb_m, "
    # La cara superior de la losa de cimentación (de ahí arranca el muro de PB): la cota que la zona fije o, sin ella, el piso terminado de planta baja.
    f"coalesce(z.cota_piso_m, {_PISO_PB}) as cota_cara_superior_losa_m, "
    "z.tipo_de_losa, z.uso_de_losa, z.sin_losa, z.inclinacion, z.created_at, z.updated_at"
)


class RepositorioZonasDeLosaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _con_el_piso_del_nivel(self, filas: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """El piso de una zona (su nivel de piso a techo) sale de un solo lugar, el dominio (0214): su ajuste propio > el piso, la altura y el espesor del nivel donde arranca > la cota
        de la planta > 0. Con eso `cota_piso_m` ya no es lo que se capturó sino el piso del nivel; `ajusta_cota_piso` sigue diciendo si es un ajuste propio."""
        if not filas:
            return filas
        pisos: dict[str, Any] = {}
        for obra_id in {f["obra_id"] for f in filas}:
            for nivel in await niveles_de_la_obra(self._sesion, obra_id):
                if nivel.id is not None:
                    pisos[nivel.id] = nivel
        salida = []
        for f in filas:
            n = pisos.get(str(f["id"]))
            salida.append({**f, "cota_piso_m": n.piso_m, "numero_de_nivel_de_piso_a_techo": n.numero, "etiqueta_del_nivel": n.etiqueta, "arranca_en": n.arranca_en} if n is not None else f)
        return salida

    @recordada
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, obra_id, escala_m_por_unidad, nivel_de_obra_id from plano where id = :p"), {"p": str(plano_id)}
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    @recordada
    async def muros(self, plano_id: UUID) -> list[dict[str, Any]]:
        """Los muros del plano: líneas con grosor (no huecos, no propuestas ni revestimientos), con su ubicación (0133) y su tipo."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.muro_ubicacion as ubicacion, t.muro_tipo as tipo
                      from trazo t
                     where t.plano_id = :p and geometrytype(t.geometria) = 'LINESTRING' and t.grosor_m is not null
                       and t.hueco_de is null and not t.propuesta and t.revestimiento_de is null
                     order by t.created_at, t.id
                    """
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    @recordada
    async def zonas(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"select {_COLUMNAS_ZONA} from {_DESDE_ZONA} where z.plano_id = :p "
                    "order by z.cota_piso_m, z.altura_libre_m, lower(z.nombre), z.id"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return await self._con_el_piso_del_nivel([dict(f) for f in filas])

    @recordada
    async def zonas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"select {_COLUMNAS_ZONA} from {_DESDE_ZONA} join plano p on p.id = z.plano_id where p.obra_id = :o "
                    "order by p.created_at, p.id, z.cota_piso_m, z.altura_libre_m, lower(z.nombre), z.id"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return await self._con_el_piso_del_nivel([dict(f) for f in filas])

    @recordada
    async def zona(self, zona_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(f"select {_COLUMNAS_ZONA} from {_DESDE_ZONA} where z.id = :z"), {"z": str(zona_id)})
        ).mappings().one_or_none()
        return (await self._con_el_piso_del_nivel([dict(fila)]))[0] if fila else None

    @recordada
    async def losas(self, plano_id: UUID) -> list[dict[str, Any]]:
        # `area_en_vacios`: lo que del polígono cae dentro de las zonas SIN LOSA (vacíos) del MISMO nivel y de la MISMA hoja (la unión, así que dos vacíos que se traslapan no
        # descuentan dos veces), en unidades de plano al cuadrado; un vacío no se descuenta a sí mismo. El descuento (tope y escala) lo decide el dominio (`descontar_vacios`).
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.losa_zona_id as zona_id, t.losa_espesor_m as espesor_propio_m, t.espacio_id, z.sin_losa,
                           ST_AsGeoJSON(g.geom, 9, 0) as geojson,
                           case when z.sin_losa or v.vacios is null then 0
                                else ST_Area(ST_Intersection(ST_MakeValid(g.geom), ST_MakeValid(v.vacios))) end as area_en_vacios,
                           case when z.inclinacion is null or z.sin_losa or v.vacios is null then null
                                else ST_AsGeoJSON(ST_CollectionExtract(ST_Intersection(ST_MakeValid(g.geom), ST_MakeValid(v.vacios)), 3), 9, 0) end as geojson_en_vacios
                      from trazo t
                      join losa_zona z on z.id = t.losa_zona_id
                     cross join lateral (select app.geometria_efectiva(t.id, t.geometria) as geom) g
                      left join lateral (
                            select ST_Union(ST_MakeValid(app.geometria_efectiva(tv.id, tv.geometria))) as vacios
                              from trazo tv join losa_zona zv on zv.id = tv.losa_zona_id
                             where tv.plano_id = t.plano_id and zv.sin_losa and zv.nivel_de_obra_id = z.nivel_de_obra_id and tv.hueco_de is null
                      ) v on true
                     where t.plano_id = :p and t.hueco_de is null
                     order by t.created_at, t.id
                    """
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [
            {
                **{k: v for k, v in f.items() if k not in ("geojson", "geojson_en_vacios")},
                "geojson": json.loads(f["geojson"]),
                "geojson_en_vacios": json.loads(f["geojson_en_vacios"]) if f["geojson_en_vacios"] else None,
            }
            for f in filas
        ]

    @recordada
    async def puntos_de_nivel(self, plano_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, ST_X(t.geometria) as x, ST_Y(t.geometria) as y, t.nivel_exterior_m as cota_m, t.rotulo
                      from trazo t
                     where t.plano_id = :p and t.nivel_exterior_m is not null and t.hueco_de is null
                     order by t.created_at, t.id
                    """
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    @recordada
    async def nivel_de_obra(self, nivel_de_obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m from nivel_de_obra where id = :n"
                ),
                {"n": str(nivel_de_obra_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def crear(self, *, plano_id: UUID, nivel_de_obra_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        try:
            async with self._sesion.begin_nested():
                nuevo = (
                    await self._sesion.execute(
                        text(
                            """
                            insert into losa_zona (org_id, plano_id, nivel_de_obra_id, nombre, cota_piso_m, altura_libre_m, espesor_m, tipo_de_losa, uso_de_losa, sin_losa, inclinacion, autor_id)
                            select app.current_org_id(), :p, :n, :nombre, :cota, :altura, :espesor,
                                   coalesce(:tipo, 'maciza'), coalesce(:uso, 'entrepiso'), :sin_losa, cast(:inclinacion as jsonb), :autor
                            returning id
                            """
                        ),
                        self._valores(datos) | {"p": str(plano_id), "n": str(nivel_de_obra_id), "autor": str(autor_id)},
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise self._conflicto(e, datos["nombre"]) from e
        return UUID(str(nuevo))

    async def actualizar(self, zona_id: UUID, datos: dict[str, Any]) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        "update losa_zona set nombre = :nombre, cota_piso_m = :cota, altura_libre_m = :altura, "
                        "espesor_m = :espesor, tipo_de_losa = coalesce(:tipo, tipo_de_losa), uso_de_losa = coalesce(:uso, uso_de_losa), uso_elegido = (uso_elegido or cast(:uso as text) is not null), sin_losa = :sin_losa, inclinacion = cast(:inclinacion as jsonb) where id = :z"
                    ),
                    self._valores(datos) | {"z": str(zona_id)},
                )
        except IntegrityError as e:
            raise self._conflicto(e, datos["nombre"]) from e

    @staticmethod
    def _valores(datos: dict[str, Any]) -> dict[str, Any]:
        return {
            "nombre": datos["nombre"], "cota": datos["cota_piso_m"],
            "altura": datos["altura_libre_m"], "espesor": datos["espesor_m"],
            "tipo": datos.get("tipo_de_losa"), "uso": datos.get("uso_de_losa"), "sin_losa": bool(datos.get("sin_losa", False)),
            "inclinacion": json.dumps(datos["inclinacion"]) if datos.get("inclinacion") else None,
        }

    @staticmethod
    def _conflicto(error: IntegrityError, nombre: str) -> ErrorDeZonaDeLosa:
        if "ux_losa_zona_nombre" in str(error.orig):
            return ErrorDeZonaDeLosa(f"Ya hay una zona de losa llamada «{nombre}» en este nivel.")
        return ErrorDeZonaDeLosa("Los datos de la zona de losa no valen.")

    async def eliminar(self, zona_id: UUID) -> None:
        # El espesor propio de una subzona no significa nada sin su zona: se suelta con ella.
        await self._sesion.execute(text("update trazo set losa_espesor_m = null where losa_zona_id = :z"), {"z": str(zona_id)})
        await self._sesion.execute(text("delete from losa_zona where id = :z"), {"z": str(zona_id)})

    async def cuantos_elementos(self, zona_id: UUID) -> int:
        return int((await self._sesion.execute(text("select count(*) from losa_elemento where zona_id = :z"), {"z": str(zona_id)})).scalar_one())

    async def trazo(self, trazo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select t.id, t.plano_id, geometrytype(t.geometria) as tipo, t.hueco_de, t.grosor_m,
                           ST_AsGeoJSON(app.geometria_efectiva(t.id, t.geometria), 9, 0) as geojson
                      from trazo t where t.id = :t
                    """
                ),
                {"t": str(trazo_id)},
            )
        ).mappings().one_or_none()
        if fila is None:
            return None
        return {**{k: v for k, v in fila.items() if k != "geojson"}, "geojson": json.loads(fila["geojson"])}

    async def fijar_losa(self, trazo_id: UUID, zona_id: UUID | None, espesor_m: Decimal | None) -> None:
        await self._sesion.execute(
            text("update trazo set losa_zona_id = cast(:z as uuid), losa_espesor_m = :e where id = :t"),
            {"z": str(zona_id) if zona_id else None, "e": espesor_m if zona_id else None, "t": str(trazo_id)},
        )

    async def fijar_hoja(self, zona_id: UUID, plano_id: UUID) -> None:
        await self._sesion.execute(text("update losa_zona set plano_id = :p where id = :z and plano_id is null"), {"p": str(plano_id), "z": str(zona_id)})

    async def fijar_nivel_exterior(self, trazo_id: UUID, cota_m: Decimal | None, rotulo: str | None) -> None:
        await self._sesion.execute(
            text("update trazo set nivel_exterior_m = :c, rotulo = :r where id = :t"),
            {"c": cota_m, "r": rotulo if cota_m is not None else None, "t": str(trazo_id)},
        )
