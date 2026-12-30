"""SQL del Paramétrico: drivers por nivel y el árbol de partidas de la obra (migración 0134). RLS por organización y obra."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractContextManager
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.capas_de_muro_sql import RepositorioCapasDeMuroSQL
from obractrl.adapters.repos.memoria_de_lectura import (
    recordada,
    recordar_lecturas,
    una_vez_sin_copia,
)
from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import (
    RepositorioNivelesDePisoATechoSQL,
    niveles_de_la_obra,
)

__all__ = ["RepositorioParametricoSQL"]


class RepositorioParametricoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    def recordando_lecturas(self) -> AbstractContextManager[None]:
        """Mientras dura el bloque, las lecturas marcadas con `recordada` se hacen una vez (solo para cálculos que no escriben)."""
        return recordar_lecturas(self._sesion)

    # --- la obra --------------------------------------------------------------------------------------------------------

    async def obra_visible(self, obra_id: UUID) -> bool:
        """La obra existe y está en el alcance de quien pregunta (RLS)."""
        fila = (await self._sesion.execute(text("select 1 from obra where id = :o"), {"o": str(obra_id)})).first()
        return fila is not None

    # --- drivers --------------------------------------------------------------------------------------------------------

    @recordada
    async def globales(self) -> dict[str, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select clave, valor, modo, updated_at, actualizado_por from driver_valor where nivel = 'global'")
            )
        ).mappings().all()
        return {f["clave"]: dict(f) for f in filas}

    @recordada
    async def de_obra(self, obra_id: UUID) -> dict[str, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select clave, valor, updated_at, actualizado_por from driver_valor where nivel = 'obra' and obra_id = :o"),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return {f["clave"]: dict(f) for f in filas}

    async def guardar_global(self, clave: str, valor: Decimal, modo: str, usuario_id: UUID) -> None:
        await self._sesion.execute(
            text(
                """
                insert into driver_valor (org_id, clave, nivel, valor, modo, actualizado_por)
                values (app.current_org_id(), :c, 'global', :v, :m, :u)
                on conflict (org_id, clave) where nivel = 'global'
                do update set valor = excluded.valor, modo = excluded.modo, actualizado_por = excluded.actualizado_por
                """
            ),
            {"c": clave, "v": valor, "m": modo, "u": str(usuario_id)},
        )

    async def guardar_de_obra(self, obra_id: UUID, clave: str, valor: Decimal, usuario_id: UUID) -> None:
        await self._sesion.execute(
            text(
                """
                insert into driver_valor (org_id, clave, nivel, obra_id, valor, actualizado_por)
                values (app.current_org_id(), :c, 'obra', :o, :v, :u)
                on conflict (org_id, obra_id, clave) where nivel = 'obra'
                do update set valor = excluded.valor, actualizado_por = excluded.actualizado_por
                """
            ),
            {"c": clave, "o": str(obra_id), "v": valor, "u": str(usuario_id)},
        )

    async def quitar_de_obra(self, obra_id: UUID, clave: str) -> bool:
        r = await self._sesion.execute(
            text("delete from driver_valor where nivel = 'obra' and obra_id = :o and clave = :c"), {"o": str(obra_id), "c": clave}
        )
        return bool(getattr(r, "rowcount", 0))

    # --- propuestas de cambio de driver (0141, F3) -------------------------------------------------------------------------

    _COLUMNAS_PROPUESTA = """
        p.id, p.clave, p.alcance, p.obra_id, p.accion, p.valor, p.modo, p.valor_anterior, p.modo_anterior, p.estado,
        p.propuso_id, u1.nombre as propuso_nombre, p.propuso_rol, p.propuesto_en,
        p.decidio_id, u2.nombre as decidio_nombre, p.decidio_rol, p.decidido_en, p.motivo
    """
    _DE_PROPUESTA = """
        from propuesta_de_driver p
        left join usuario u1 on u1.id = p.propuso_id
        left join usuario u2 on u2.id = p.decidio_id
    """

    async def propuestas_de_driver(
        self, *, estado: str | None = None, obra_id: UUID | None = None, clave: str | None = None, limite: int = 200
    ) -> list[dict[str, Any]]:
        """Las propuestas de cambio de driver, las más nuevas primero. Con `obra_id` entran las globales y las de esa obra."""
        filtros, params = [], {"limite": limite}
        if estado is not None:
            filtros.append("p.estado = :estado")
            params["estado"] = estado
        if obra_id is not None:
            filtros.append("(p.obra_id is null or p.obra_id = :obra)")
            params["obra"] = str(obra_id)
        if clave is not None:
            filtros.append("p.clave = :clave")
            params["clave"] = clave
        donde = f"where {' and '.join(filtros)}" if filtros else ""
        filas = (
            await self._sesion.execute(
                text(f"select {self._COLUMNAS_PROPUESTA} {self._DE_PROPUESTA} {donde} order by p.propuesto_en desc, p.id limit :limite"),
                params,
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obtener_propuesta_de_driver(self, propuesta_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(f"select {self._COLUMNAS_PROPUESTA} {self._DE_PROPUESTA} where p.id = :i"), {"i": str(propuesta_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def registrar_propuesta_de_driver(
        self,
        *,
        clave: str,
        alcance: str,
        obra_id: UUID | None,
        accion: str,
        valor: Decimal | None,
        modo: str | None,
        valor_anterior: Decimal | None,
        modo_anterior: str | None,
        estado: str,
        propuso_id: UUID,
        propuso_rol: str,
        decidio_id: UUID | None,
        decidio_rol: str | None,
    ) -> UUID:
        decidida = estado != "pendiente"
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into propuesta_de_driver (org_id, clave, alcance, obra_id, accion, valor, modo, valor_anterior, modo_anterior,
                                                     estado, propuso_id, propuso_rol, decidio_id, decidio_rol, decidido_en)
                    values (app.current_org_id(), :c, :al, cast(:o as uuid), :ac, :v, :m, :va, :ma, :e, :pi, :pr,
                            cast(:di as uuid), :dr, case when :dec then now() end)
                    returning id
                    """
                ),
                {
                    "c": clave, "al": alcance, "o": str(obra_id) if obra_id else None, "ac": accion, "v": valor, "m": modo,
                    "va": valor_anterior, "ma": modo_anterior, "e": estado, "pi": str(propuso_id), "pr": propuso_rol,
                    "di": str(decidio_id) if decidio_id else None, "dr": decidio_rol, "dec": decidida,
                },
            )
        ).scalar_one()

    async def decidir_propuesta_de_driver(
        self, propuesta_id: UUID, *, estado: str, decidio_id: UUID, decidio_rol: str, motivo: str | None
    ) -> None:
        await self._sesion.execute(
            text(
                "update propuesta_de_driver set estado = :e, decidio_id = :d, decidio_rol = :r, decidido_en = now(), motivo = :m "
                "where id = :i and estado = 'pendiente'"
            ),
            {"e": estado, "d": str(decidio_id), "r": decidio_rol, "m": motivo, "i": str(propuesta_id)},
        )

    @recordada
    async def acero_por_trazo(self, obra_id: UUID, trazos: Sequence[str]) -> dict[str, Any]:
        """Dónde se busca el acero de los castillos de estos muros: las losas donde arranca el nivel de cada uno (0214). Vacío en una obra sin niveles dados de alta."""
        from obractrl.adapters.repos.niveles_de_piso_a_techo_sql import acero_por_muro

        return await acero_por_muro(self._sesion, obra_id, trazos)

    @recordada
    async def partidas(self, obra_id: UUID) -> list[dict[str, Any]]:
        """Los nodos de concepto del árbol de la obra, con el nivel, la etapa y el espacio del ancestro más cercano que los fija (el espacio sale de
        `espacio_nodo`, la rama del árbol que la obra asignó a un espacio; sin él, la partida es general)."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    with recursive nodos as (
                      select n.id, n.parent_id, n.tipo, n.nombre, n.concepto_id, n.nivel_id, n.etapa_id, n.orden, en.espacio_id
                        from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id
                        left join espacio_nodo en on en.prototipo_nodo_id = n.id and en.obra_id = o.id
                       where o.id = :o
                    ), subida as (
                      select id as hoja, parent_id, nivel_id, etapa_id, espacio_id, array[id] as ruta, array[nombre::text] as ruta_nombres from nodos where tipo = 'concepto'
                      union all
                      select s.hoja, p.parent_id, coalesce(s.nivel_id, p.nivel_id), coalesce(s.etapa_id, p.etapa_id),
                             coalesce(s.espacio_id, p.espacio_id), s.ruta || p.id, s.ruta_nombres || p.nombre::text
                        from subida s join nodos p on p.id = s.parent_id
                    )
                    select h.id, h.concepto_id, h.nombre, h.orden, s.nivel_id, s.etapa_id, s.espacio_id, s.ruta, s.ruta_nombres,
                           c.clave as concepto_clave, c.descripcion as concepto_descripcion
                      from nodos h join subida s on s.hoja = h.id and s.parent_id is null
                      join concepto c on c.id = h.concepto_id
                     where h.tipo = 'concepto'
                     order by h.orden, h.nombre, h.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def lugares_armados(self, obra_id: UUID, armar: Callable[[], Awaitable[Any]], *, solo_zonas: bool = False) -> Any:
        """Lo que se arma con `lugares` y el árbol de la obra, una vez mientras dure la memoria de lectura. Solo se consulta: no se copia."""
        return await una_vez_sin_copia(self._sesion, ("lugares_armados", str(obra_id), solo_zonas), armar)

    @recordada
    async def lugares_de_zona(self, obra_id: UUID) -> dict[str, Any]:
        """Lo que basta para lo calculado en una zona de losa (A1f): las actividades, lo elegido a mano, las plantas y los niveles."""
        capas = RepositorioCapasDeMuroSQL(self._sesion)
        return {
            "actividades": await capas.actividades_de_la_obra(obra_id),
            "elegidas": await capas.partidas_elegidas(obra_id),
            "plantas": await capas.plantas(obra_id),
            "niveles": await niveles_de_la_obra(self._sesion, obra_id),
        }

    @recordada
    async def lugares(self, obra_id: UUID, cosa_id: UUID | tuple[str, ...] | None = None) -> dict[str, Any]:
        """Lo de `lugares_de_zona` y, de cada elemento colocado y cada espacio, su planta y las losas que lo cubren: lo que se lee una vez por obra para saber
        en qué partida cuenta cada cosa trazada. Con ``cosa_id`` (una o varias), de los trazos y espacios solo los de esas cosas.

        Cada geometría se calcula una sola vez, en bloques ``materialized``: sin eso, con estadísticas viejas el plan de Postgres la repite por cada pareja
        de cosa y losa y la consulta pasa de centésimas a segundos."""
        cosas = None if cosa_id is None else [str(x) for x in (cosa_id if isinstance(cosa_id, tuple) else (cosa_id,))]
        trazos = (
            await self._sesion.execute(
                text(
                    """
                    with hojas as materialized (select p.id, p.obra_id, p.nivel_de_obra_id from plano p where p.obra_id = :o),
                    losas as materialized (
                      select tl.plano_id, tl.losa_zona_id as zona_id, ST_MakeValid(app.geometria_efectiva(tl.id, tl.geometria)) as geom
                        from hojas p join trazo tl on tl.plano_id = p.id join losa_zona z on z.id = tl.losa_zona_id and not z.sin_losa
                       where tl.hueco_de is null
                    ), cosas as materialized (
                      select t.id, t.plano_id, p.obra_id, p.nivel_de_obra_id, t.muro_nivel_id, t.muro_etapa_id, t.actividad_guia_id, t.nivel_piso_techo_id,
                             case when t.grosor_m is null then ST_MakeValid(app.geometria_efectiva(t.id, t.geometria)) end as geom
                        from hojas p join trazo t on t.plano_id = p.id
                       where t.hueco_de is null and not t.propuesta and (t.elemento_parametrico_id is not null or t.grosor_m is not null or t.losa_zona_id is not null
                              or exists (select 1 from artefacto_colocado ac where ac.trazo_id = t.id))
                         and (cast(:c as uuid[]) is null or t.id = any(cast(:c as uuid[])) or t.id in (select v.trazo_id from vano v where v.id = any(cast(:c as uuid[])))
                              or t.id in (select d.losa_trazo_id from domo d where d.id = any(cast(:c as uuid[]))))
                    ), cubiertos as materialized (
                      select k.id, jsonb_agg(jsonb_build_object('zona_id', k.zona_id, 'peso', k.peso)) as zonas
                        from (
                          select c.id, l.zona_id,
                                 sum(case ST_Dimension(c.geom) when 0 then 1 when 1 then ST_Length(ST_Intersection(c.geom, l.geom)) else ST_Area(ST_Intersection(c.geom, l.geom)) end) as peso
                            from cosas c join losas l on l.plano_id = c.plano_id and ST_Intersects(l.geom, c.geom)
                           group by c.id, l.zona_id
                        ) k group by k.id
                    )
                    select t.id, coalesce((select d.id from nivel_de_obra d where d.obra_id = t.obra_id and d.nivel_id = t.muro_nivel_id order by d.id limit 1), t.nivel_de_obra_id) as planta_id,
                           coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id, t.actividad_guia_id as guia, t.nivel_piso_techo_id as elegido, coalesce(k.zonas, '[]'::jsonb) as cubiertos
                      from cosas t
                      left join cubiertos k on k.id = t.id
                      left join lateral (
                        select coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                    """
                ),
                {"o": str(obra_id), "c": cosas},
            )
        ).mappings().all()
        espacios = (
            await self._sesion.execute(
                text(
                    """
                    with losas as materialized (
                      select tl.plano_id, tl.losa_zona_id as zona_id, ST_MakeValid(app.geometria_efectiva(tl.id, tl.geometria)) as geom
                        from plano p join trazo tl on tl.plano_id = p.id join losa_zona z on z.id = tl.losa_zona_id and not z.sin_losa
                       where p.obra_id = :o and tl.hueco_de is null
                    ), cuartos as materialized (
                      select e.id, e.plano_id, coalesce(p.nivel_de_obra_id, (select d.id from nivel_de_obra d where d.obra_id = e.obra_id and d.nivel_id = e.nivel_id order by d.id limit 1)) as planta_id,
                             ST_MakeValid(coalesce(e.geometria_pano, e.geometria_ejes)) as geom
                        from espacio e left join plano p on p.id = e.plano_id
                       where e.obra_id = :o and (cast(:c as uuid[]) is null or e.id = any(cast(:c as uuid[])))
                    ), cubiertos as materialized (
                      select distinct on (k.id) k.id, k.zona_id
                        from (select c.id, l.zona_id, sum(ST_Area(ST_Intersection(l.geom, c.geom))) as area from cuartos c join losas l on l.plano_id = c.plano_id group by c.id, l.zona_id) k
                       where k.area > 0 order by k.id, k.area desc, k.zona_id
                    )
                    select c.id, c.planta_id, k.zona_id from cuartos c left join cubiertos k on k.id = c.id
                    """
                ),
                {"o": str(obra_id), "c": cosas},
            )
        ).mappings().all()
        return {
            **await self.lugares_de_zona(obra_id),
            "muros": await RepositorioNivelesDePisoATechoSQL(self._sesion).muros_de_la_obra(obra_id),
            "trazos": [dict(f) for f in trazos],
            "espacios": [dict(f) for f in espacios],
        }

    @recordada
    async def capas(self, obra_id: UUID) -> dict[str, list[dict[str, Any]]]:
        """Los niveles y las etapas que el árbol de la obra usa: de ahí se eligen las capas de un enlace."""
        niveles = (
            await self._sesion.execute(
                text(
                    """
                    select distinct v.id, v.clave, v.descripcion, v.orden, v.numero_de_nivel, app.numero_de_planta(o.id, v.id) as numero_efectivo
                      from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id join nivel v on v.id = n.nivel_id
                     where o.id = :o order by v.orden, v.clave
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        etapas = (
            await self._sesion.execute(
                text(
                    """
                    select distinct v.id, v.clave, v.descripcion, v.orden
                      from prototipo_nodo n join obra o on o.prototipo_id = n.prototipo_id join etapa_constructiva v on v.id = n.etapa_id
                     where o.id = :o order by v.orden, v.clave
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        espacios = (
            await self._sesion.execute(
                text("select id, nombre, tipo, nivel_id, area_m2, orden from espacio where obra_id = :o order by orden, lower(nombre), id"),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return {"niveles": [dict(f) for f in niveles], "etapas": [dict(f) for f in etapas], "espacios": [dict(f) for f in espacios]}

    async def fijar_numero_de_nivel(self, nivel_id: UUID, numero: int | None) -> dict[str, Any] | None:
        """El número de nivel explícito (F5, 0141); `None` lo quita. Devuelve el nivel con su número efectivo, o `None` si no existe."""
        r = await self._sesion.execute(text("update nivel set numero_de_nivel = :n where id = :i"), {"n": numero, "i": str(nivel_id)})
        if not getattr(r, "rowcount", 0):
            return None
        fila = (
            await self._sesion.execute(
                text(
                    "select id, clave, descripcion, orden, numero_de_nivel, app.numero_de_nivel(id) as numero_efectivo from nivel where id = :i"
                ),
                {"i": str(nivel_id)},
            )
        ).mappings().one()
        return dict(fila)

    @recordada
    async def concepto_por_clave(self, clave: str) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select c.id, c.clave, c.descripcion, u.clave as unidad
                      from concepto c left join unidad u on u.id = c.unidad_id
                     where upper(c.clave) = upper(:k)
                        -- Una clave provisional (EJ-…) ya autorizada resuelve al concepto dado de alta con su clave definitiva (fase 1.4).
                        or c.clave = (select p.clave_definitiva from propuesta_de_estructura p
                                       where upper(p.concepto_clave) = upper(:k) and p.clase = 'concepto_nuevo' and p.estado = 'autorizada' limit 1)
                     order by (upper(c.clave) = upper(:k)) desc
                     limit 1
                    """
                ),
                {"k": clave.strip()},
            )
        ).mappings().first()
        return dict(fila) if fila else None
