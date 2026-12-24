"""SQL de los niveles por altura de piso a techo (migración 0214): las plantas y las zonas de la obra como el dominio las pide, los muros con los niveles que los cubren y las
altas, cambios y bajas de un nivel. RLS por organización."""

from __future__ import annotations

import json
from collections.abc import Sequence
from decimal import Decimal
from typing import Any, ClassVar
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.memoria_de_lectura import una_vez
from obractrl.domain.cuantificacion.niveles_de_piso_a_techo import (
    AceroDelNivel,
    ErrorDeNivelDePisoATecho,
    NivelDePisoATecho,
    PlantaDeObra,
    ZonaComoNivel,
    acero_del_nivel,
    nivel_de_cada_muro,
    resolver_niveles,
)

__all__ = ["RepositorioNivelesDePisoATechoSQL", "acero_por_muro", "niveles_de_la_obra"]


def _d(valor: Any) -> Decimal | None:
    return Decimal(str(valor)) if valor is not None else None


async def niveles_de_la_obra(sesion: AsyncSession, obra_id: UUID) -> list[NivelDePisoATecho]:
    return list(await una_vez(sesion, ("niveles_de_la_obra", str(obra_id)), lambda: _niveles_de_la_obra(sesion, obra_id)))


async def _niveles_de_la_obra(sesion: AsyncSession, obra_id: UUID) -> list[NivelDePisoATecho]:
    """Los niveles de la obra resueltos por el dominio (número, etiqueta, altura, piso, arranque). Es la única fuente del piso de un nivel."""
    plantas = (
        await sesion.execute(
            text(
                """
                select d.id, n.clave, n.descripcion, d.tipo, app.numero_de_planta(d.obra_id, n.id) as orden,
                       d.cota_piso_m, d.altura_entrepiso_m, d.espesor_losa_m,
                       (select p.id from plano p where p.nivel_de_obra_id = d.id order by p.created_at, p.id limit 1) as plano_id
                  from nivel_de_obra d join nivel n on n.id = d.nivel_id
                 where d.obra_id = :o
                """
            ),
            {"o": str(obra_id)},
        )
    ).mappings().all()
    zonas = (
        await sesion.execute(
            text(
                """
                select z.id, z.nivel_de_obra_id, z.nombre, z.plano_id, z.arranca_en_id, z.nodo_id, z.cota_piso_m, z.altura_libre_m, z.espesor_m, z.uso_de_losa, z.sin_losa
                  from losa_zona z join nivel_de_obra d on d.id = z.nivel_de_obra_id
                 where d.obra_id = :o
                """
            ),
            {"o": str(obra_id)},
        )
    ).mappings().all()
    return resolver_niveles(
        [
            PlantaDeObra(
                id=str(p["id"]), clave=str(p["clave"]), tipo=str(p["tipo"]), orden=int(p["orden"] or 0), nombre=str(p["descripcion"] or ""),
                cota_piso_m=_d(p["cota_piso_m"]), altura_entrepiso_m=_d(p["altura_entrepiso_m"]), espesor_losa_m=_d(p["espesor_losa_m"]),
                plano_id=str(p["plano_id"]) if p["plano_id"] else None,
            )
            for p in plantas
        ],
        [
            ZonaComoNivel(
                id=str(z["id"]), planta_id=str(z["nivel_de_obra_id"]), nombre=str(z["nombre"]), plano_id=str(z["plano_id"]) if z["plano_id"] else None,
                arranca_en_id=str(z["arranca_en_id"]) if z["arranca_en_id"] else None, nodo_id=str(z["nodo_id"]) if z["nodo_id"] else None,
                cota_piso_m=_d(z["cota_piso_m"]), altura_libre_m=_d(z["altura_libre_m"]), espesor_m=_d(z["espesor_m"]),
                uso_de_losa=str(z["uso_de_losa"]), sin_losa=bool(z["sin_losa"]),
            )
            for z in zonas
        ],
    )


async def acero_por_muro(sesion: AsyncSession, obra_id: UUID, trazos: Sequence[str] | None = None) -> dict[str, AceroDelNivel]:
    """Dónde se busca el acero de los castillos de cada muro (``trazo_id`` → ramas de las losas donde arranca su nivel, o lo que falta para saberlo). Los muros que no están en un nivel dado
    de alta (obras de hoy) no salen: su acero se busca como siempre."""
    niveles = await niveles_de_la_obra(sesion, obra_id)
    reales = {n.id: n for n in niveles if n.id is not None}
    if not reales:
        return {}
    ramas = {
        str(f["id"]): str(f["nombre"])
        for f in (
            await sesion.execute(text("select n.id, n.nombre from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o"), {"o": str(obra_id)})
        ).mappings().all()
    }
    muros = await RepositorioNivelesDePisoATechoSQL(sesion).muros_de_la_obra(obra_id, trazos)
    salida: dict[str, AceroDelNivel] = {}
    for trazo_id, (nivel, _origen) in nivel_de_cada_muro(niveles, muros).items():
        acero = acero_del_nivel(nivel, reales, ramas)
        if acero is not None:
            salida[trazo_id] = acero
    return salida


class RepositorioNivelesDePisoATechoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obra_visible(self, obra_id: UUID) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from obra where id = :id)"), {"id": str(obra_id)})).scalar_one())

    async def niveles(self, obra_id: UUID) -> list[NivelDePisoATecho]:
        return await niveles_de_la_obra(self._sesion, obra_id)

    async def obra_del_nivel(self, nivel_id: UUID) -> UUID | None:
        fila = (
            await self._sesion.execute(
                text("select d.obra_id from losa_zona z join nivel_de_obra d on d.id = z.nivel_de_obra_id where z.id = :z"), {"z": str(nivel_id)}
            )
        ).scalar_one_or_none()
        return UUID(str(fila)) if fila else None

    async def plantas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las plantas de la obra con su catálogo: lo que `Alta` necesita para dar de alta la planta si hace falta."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select d.id, d.nivel_id, n.clave, n.descripcion, d.tipo, d.cota_piso_m, d.altura_entrepiso_m, d.espesor_losa_m, app.numero_de_planta(d.obra_id, n.id) as numero_de_nivel,
                       app.numero_de_planta(d.obra_id, n.id) as orden
                      from nivel_de_obra d join nivel n on n.id = d.nivel_id where d.obra_id = :o
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def catalogo_de_plantas(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select id, clave, descripcion, app.numero_de_nivel(id) as numero_de_nivel from nivel order by orden, clave")
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def hojas_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select id, nombre, nivel_de_obra_id from plano where obra_id = :o order by created_at, id"), {"o": str(obra_id)}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def poligonos_por_nivel(self, obra_id: UUID) -> dict[str, int]:
        filas = (
            await self._sesion.execute(
                text(
                    "select t.losa_zona_id as id, count(*) as n from trazo t join losa_zona z on z.id = t.losa_zona_id join nivel_de_obra d on d.id = z.nivel_de_obra_id "
                    "where d.obra_id = :o and t.hueco_de is null group by t.losa_zona_id"
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return {str(f["id"]): int(f["n"]) for f in filas}

    async def planta_de_la_hoja(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, obra_id, nivel_de_obra_id from plano where id = :p"), {"p": str(plano_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def fijar_hoja_de_la_planta(self, plano_id: UUID, planta_id: UUID) -> None:
        await self._sesion.execute(text("update plano set nivel_de_obra_id = :n where id = :p"), {"n": str(planta_id), "p": str(plano_id)})

    async def crear(self, *, planta_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        try:
            async with self._sesion.begin_nested():
                return UUID(
                    str(
                        (
                            await self._sesion.execute(
                                text(
                                    """
                                    insert into losa_zona (org_id, plano_id, nivel_de_obra_id, nombre, altura_libre_m, espesor_m, cota_piso_m, uso_de_losa, uso_elegido, arranca_en_id, nodo_id, autor_id)
                                    values (app.current_org_id(), cast(:plano as uuid), :planta, :nombre, :altura, :espesor, :piso, :uso, :elegido, cast(:arranca as uuid), cast(:nodo as uuid), :autor)
                                    returning id
                                    """
                                ),
                                self._valores(datos) | {"planta": str(planta_id), "autor": str(autor_id), "elegido": bool(datos.get("uso_elegido", False))},
                            )
                        ).scalar_one()
                    )
                )
        except IntegrityError as e:
            raise self._conflicto(e, datos["nombre"]) from e

    _COLUMNAS: ClassVar[dict[str, str]] = {
        "nombre": "nombre = :nombre", "altura_libre_m": "altura_libre_m = :altura", "espesor_m": "espesor_m = :espesor", "cota_piso_m": "cota_piso_m = :piso",
        "plano_id": "plano_id = cast(:plano as uuid)", "arranca_en_id": "arranca_en_id = cast(:arranca as uuid)", "nodo_id": "nodo_id = cast(:nodo as uuid)",
        "uso_de_losa": "uso_de_losa = :uso, uso_elegido = true",
    }

    async def actualizar(self, nivel_id: UUID, datos: dict[str, Any], nombre: str) -> None:
        """Guarda SOLO lo que viene en ``datos`` (un valor ``None`` lo deja otra vez heredado de la planta); lo demás no se toca. ``nombre`` es para el aviso de choque."""
        if not datos:
            return
        valores = self._valores({"nombre": nombre, **datos})
        sets = [self._COLUMNAS[k] for k in datos if k in self._COLUMNAS]
        parametros = {k: v for k, v in valores.items() if any(f":{k}" in c for c in sets)}
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(text(f"update losa_zona set {', '.join(sets)} where id = :z"), parametros | {"z": str(nivel_id)})  # noqa: S608 - columnas fijas
        except IntegrityError as e:
            raise self._conflicto(e, nombre) from e

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {
            "plano": str(d["plano_id"]) if d.get("plano_id") else None, "nombre": d["nombre"], "altura": d.get("altura_libre_m"), "espesor": d.get("espesor_m"),
            "piso": d.get("cota_piso_m"), "uso": d.get("uso_de_losa") or "entrepiso",
            "arranca": str(d["arranca_en_id"]) if d.get("arranca_en_id") else None, "nodo": str(d["nodo_id"]) if d.get("nodo_id") else None,
        }

    @staticmethod
    def _conflicto(error: IntegrityError, nombre: str) -> ErrorDeNivelDePisoATecho:
        texto = str(error.orig)
        if "ux_losa_zona_nombre" in texto:
            return ErrorDeNivelDePisoATecho(f"Ya hay un nivel llamado «{nombre}» en esta planta.")
        if "misma obra" in texto or "planta de abajo" in texto:
            return ErrorDeNivelDePisoATecho("El nivel donde arranca tiene que ser de esta obra y de una planta de abajo.")
        if "prototipo de la obra" in texto:
            return ErrorDeNivelDePisoATecho("La partida tiene que ser del árbol de esta obra.")
        if "debe ser del nivel de su hoja" in texto:
            return ErrorDeNivelDePisoATecho("La hoja tiene que ser de la planta del nivel.")
        return ErrorDeNivelDePisoATecho("Los datos del nivel no valen.")

    async def eliminar(self, nivel_id: UUID) -> None:
        await self._sesion.execute(text("update trazo set losa_espesor_m = null where losa_zona_id = :z"), {"z": str(nivel_id)})
        await self._sesion.execute(text("delete from losa_zona where id = :z"), {"z": str(nivel_id)})

    async def zonas_con_uso(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los niveles de la obra con su uso de losa y si alguien lo eligió: `id`, `planta_id`, `uso_de_losa`, `uso_elegido`, `planta_tipo`, `planta_nivel_id`, `numero_de_planta`."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select z.id, z.nivel_de_obra_id as planta_id, z.uso_de_losa, z.uso_elegido, d.tipo as planta_tipo, d.nivel_id as planta_nivel_id,
                           app.numero_de_planta(d.obra_id, d.nivel_id) as numero_de_planta
                      from losa_zona z join nivel_de_obra d on d.id = z.nivel_de_obra_id
                     where d.obra_id = :o and not z.sin_losa
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_uso_calculado(self, nivel_id: str, uso: str) -> None:
        """Guarda el uso calculado de un nivel que nadie eligió (sigue sin estar elegido)."""
        await self._sesion.execute(text("update losa_zona set uso_de_losa = :u where id = :z and not uso_elegido"), {"u": uso, "z": str(nivel_id)})

    async def ramas_del_arbol(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Las ramas del árbol de la obra que pueden ser la partida de una losa (agrupadores, etapas y niveles del árbol; no los conceptos), con el camino hasta ellas."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive nodos as (
                      select n.id, n.parent_id, n.tipo::text as tipo, n.nombre, n.orden, n.nivel_id
                        from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id where o.id = :o
                    ), camino as (
                      select id, parent_id, tipo, nombre, orden, nombre::text as ruta, nivel_id as capitulo_nivel_id from nodos where parent_id is null
                      union all
                      select h.id, h.parent_id, h.tipo, h.nombre, h.orden, c.ruta || ' › ' || h.nombre, c.capitulo_nivel_id from nodos h join camino c on c.id = h.parent_id
                    )
                    select id, nombre, tipo, ruta, capitulo_nivel_id from camino where tipo <> 'concepto' order by ruta
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def muros_de_la_obra(self, obra_id: UUID, trazos: Sequence[str] | None = None) -> list[dict[str, Any]]:
        """Los muros (líneas con grosor) de la obra con lo que decide a qué nivel pertenecen: la planta de su hoja, el nivel que se eligió al trazar y las losas dibujadas que lo
        cubren (`cubiertos`: zona y qué fracción de su largo cubre cada una)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    -- Cada geometría efectiva (la del muro y la de la losa) se calcula una sola vez: en un `join` el plan la repetía por cada pareja.
                    with muros as materialized (
                      select t.id, t.plano_id, p.nivel_de_obra_id, t.nivel_piso_techo_id, t.muro_altura_m, t.muro_partes is not null as con_partes, t.created_at,
                             app.geometria_efectiva(t.id, t.geometria) as geom,
                             -- el mismo criterio que `resolver_muro`: la losa cuelga de un lado del muro si está a (mitad del grosor + 5 cm, mínimo 8 cm) del eje, en metros
                             greatest(0.08, coalesce(t.grosor_m, 0) / 2 + 0.05) / coalesce(p.escala_m_por_unidad, 1) as separacion
                        from plano p join trazo t on t.plano_id = p.id
                       where p.obra_id = :o and geometrytype(t.geometria) = 'LINESTRING' and t.grosor_m is not null
                         and (cast(:ids as uuid[]) is null or t.id = any(cast(:ids as uuid[])))
                         and t.hueco_de is null and not t.propuesta and t.revestimiento_de is null
                    ), losas as materialized (
                      select tl.plano_id, tl.losa_zona_id as zona_id, app.geometria_efectiva(tl.id, tl.geometria) as geom
                        from (select distinct plano_id from muros) h
                        join trazo tl on tl.plano_id = h.plano_id
                        join losa_zona z on z.id = tl.losa_zona_id and not z.sin_losa
                       where tl.hueco_de is null
                    ), franjas as materialized (
                      select m.id, l.zona_id, m.geom, ST_Buffer(ST_MakeValid(l.geom), m.separacion) as franja
                        from muros m join losas l on l.plano_id = m.plano_id and ST_DWithin(m.geom, l.geom, m.separacion)
                    ), cubiertos as materialized (
                      select k.id, jsonb_agg(jsonb_build_object('zona_id', k.zona_id, 'fraccion', k.f) order by k.zona_id) as zonas
                        from (
                          select id, zona_id,
                                 -- si el muro cabe entero en la franja de la losa, cubre todo su largo (sin depender de la intersección: con GEOS 3.9.0, la de la CI, cuando el muro queda entero dentro de la franja la intersección sale vacía y ST_Length la da por 0);
                                 -- si no, solo la parte lineal de la intersección
                                 sum(case when ST_Covers(franja, geom) then ST_Length(geom) else ST_Length(ST_CollectionExtract(ST_Intersection(ST_MakeValid(geom), franja), 2)) end)
                                   / nullif(max(ST_Length(geom)), 0) as f
                            from franjas group by id, zona_id
                        ) k where k.f > 0.000001 group by k.id
                    )
                    select m.id as trazo_id, m.plano_id, m.nivel_de_obra_id as planta_id, m.nivel_piso_techo_id, m.muro_altura_m, m.con_partes, coalesce(c.zonas, '[]'::jsonb) as cubiertos
                      from muros m left join cubiertos c on c.id = m.id
                     order by m.created_at, m.id
                    """
                ),
                {"o": str(obra_id), "ids": [str(t) for t in trazos] if trazos is not None else None},
            )
        ).mappings().all()
        salida = []
        for f in filas:
            cubiertos = f["cubiertos"] if isinstance(f["cubiertos"], list) else json.loads(f["cubiertos"])
            salida.append({**dict(f), "cubiertos": cubiertos})
        return salida
