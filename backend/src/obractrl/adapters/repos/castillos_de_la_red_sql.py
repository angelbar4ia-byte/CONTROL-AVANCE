"""SQL de los castillos de la red de muros (migración 0168). RLS por organización y obra visible (igual que `muro_nodo`)."""

from __future__ import annotations

from contextlib import AbstractContextManager
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.memoria_de_lectura import recordada, recordar_lecturas
from obractrl.adapters.repos.niveles_de_castillos_sql import ubicar_castillos
from obractrl.domain.cuantificacion.drivers import definicion_de, resolver

__all__ = ["RepositorioCastillosDeRedSQL"]

_COLUMNAS = (
    "id, plano_id, version_plano, nodo_id, tramo_id, distancia_m, cargo_tramo_id, elemento_ref, ancho_m, origen, regla, clave, suprimido, movido, vano_id, lado, tipo_a_mano"
)


class RepositorioCastillosDeRedSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    def recordando_lecturas(self) -> AbstractContextManager[None]:
        """Mientras dura el bloque, las lecturas marcadas con `recordada` se hacen una vez (solo para cálculos que no escriben)."""
        return recordar_lecturas(self._sesion)

    @recordada
    async def reglas(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select extremos, esquinas, tes, cruces, jambas, separacion_max_m, elemento_ref from muro_castillo_reglas where plano_id = :p"),
                {"p": str(plano_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def guardar_reglas(self, plano_id: UUID, reglas: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                """
                insert into muro_castillo_reglas (plano_id, org_id, extremos, esquinas, tes, cruces, jambas, separacion_max_m, elemento_ref)
                values (:p, cast(current_setting('app.org_id') as uuid), :extremos, :esquinas, :tes, :cruces, :jambas, :separacion_max_m, :elemento_ref)
                on conflict (plano_id) do update set extremos = excluded.extremos, esquinas = excluded.esquinas, tes = excluded.tes, cruces = excluded.cruces,
                  jambas = excluded.jambas, separacion_max_m = excluded.separacion_max_m, elemento_ref = excluded.elemento_ref
                """
            ),
            {"p": str(plano_id), **reglas},
        )

    @recordada
    async def elemento(self, clave: str) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave, nombre, tipo, parametros from elemento_parametrico where vigente and lower(btrim(clave)) = lower(btrim(:c)) limit 1"),
                {"c": clave},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    @recordada
    async def de_la_hoja(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(f"select {_COLUMNAS} from muro_castillo where plano_id = :p and version_plano = :v order by created_at, id"),  # noqa: S608
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def uno(self, castillo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(f"select {_COLUMNAS} from muro_castillo where id = :i"), {"i": str(castillo_id)})  # noqa: S608
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def vanos_de_los_tramos(self, plano_id: UUID, version_plano: int) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select v.id, v.trazo_id as tramo_id, v.posicion_m, v.ancho_m, coalesce(v.jambas, vv.jambas, false) as con_jambas
                      from vano v join muro_tramo mt on mt.trazo_id = v.trazo_id join trazo t on t.id = v.trazo_id
                      left join vano_version vv on vv.id = v.version_id
                     where t.plano_id = :p and t.version_plano = :v and v.tipo <> 'castillo' and v.posicion_m is not null
                     order by v.created_at, v.id
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def crear(
        self, castillo_id: UUID, *, plano_id: UUID, version_plano: int, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None,
        elemento_ref: str, ancho_m: Decimal, origen: str, regla: str | None = None, clave: str | None = None, vano_id: UUID | None = None, lado: int | None = None,
    ) -> None:
        await self._sesion.execute(
            text(
                """
                insert into muro_castillo (id, org_id, plano_id, version_plano, nodo_id, tramo_id, distancia_m, elemento_ref, ancho_m, origen, regla, clave, vano_id, lado)
                values (:id, cast(current_setting('app.org_id') as uuid), :p, :v, cast(:n as uuid), cast(:t as uuid), :d, :e, :a, :o, :r, :c, cast(:vano as uuid), :l)
                """
            ),
            {
                "id": str(castillo_id), "p": str(plano_id), "v": version_plano, "n": str(nodo_id) if nodo_id else None, "t": str(tramo_id) if tramo_id else None,
                "d": distancia_m, "e": elemento_ref, "a": ancho_m, "o": origen, "r": regla, "c": clave, "vano": str(vano_id) if vano_id else None, "l": lado,
            },
        )

    async def poner_donde(self, castillo_id: UUID, *, nodo_id: UUID | None, tramo_id: UUID | None, distancia_m: Decimal | None, movido: bool | None = None) -> None:
        await self._sesion.execute(
            text(
                "update muro_castillo set nodo_id = cast(:n as uuid), tramo_id = cast(:t as uuid), distancia_m = :d, movido = coalesce(:m, movido) where id = :i"
            ),
            {"i": str(castillo_id), "n": str(nodo_id) if nodo_id else None, "t": str(tramo_id) if tramo_id else None, "d": distancia_m, "m": movido},
        )

    async def fijar_estado(self, castillo_id: UUID, *, suprimido: bool, movido: bool, tipo_a_mano: bool | None = None) -> None:
        await self._sesion.execute(
            text("update muro_castillo set suprimido = :s, movido = :m, tipo_a_mano = coalesce(:t, tipo_a_mano) where id = :i"),
            {"i": str(castillo_id), "s": suprimido, "m": movido, "t": tipo_a_mano},
        )

    async def fijar_elemento(self, castillo_id: UUID, *, elemento_ref: str, ancho_m: Decimal, tipo_a_mano: bool | None = None) -> None:
        await self._sesion.execute(
            text("update muro_castillo set elemento_ref = :e, ancho_m = :a, tipo_a_mano = coalesce(:t, tipo_a_mano) where id = :i"),
            {"i": str(castillo_id), "e": elemento_ref, "a": ancho_m, "t": tipo_a_mano},
        )

    @recordada
    async def artefactos_de_los_tramos(self, plano_id: UUID, version_plano: int) -> dict[UUID, list[dict[str, Any]]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id as trazo_id, mp.elementos
                      from muro_tramo mt join trazo t on t.id = mt.trazo_id join muro_plantilla mp on mp.id = t.muro_plantilla_id
                     where t.plano_id = :p and t.version_plano = :v and t.hueco_de is null
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return {UUID(str(f["trazo_id"])): list(f["elementos"] or []) for f in filas}

    @recordada
    async def separacion_del_driver(self, plano_id: UUID) -> Decimal | None:
        """El driver `separacion_castillos` vigente en la obra de la hoja (el valor de la obra si el driver es ajustable y lo tiene; si no, el de la organización o el inicial)."""
        definicion = definicion_de("separacion_castillos")
        if definicion is None:
            return None
        filas = (
            await self._sesion.execute(
                text(
                    "select v.nivel, v.valor, v.modo from driver_valor v join plano p on p.id = :p "
                    "where v.clave = 'separacion_castillos' and (v.nivel = 'global' or (v.nivel = 'obra' and v.obra_id = p.obra_id))"
                ),
                {"p": str(plano_id)},
            )
        ).mappings().all()
        g = next((f for f in filas if f["nivel"] == "global"), None)
        o = next((f for f in filas if f["nivel"] == "obra"), None)
        vigente = resolver(
            definicion, valor_global=g["valor"] if g else None, modo_global=g["modo"] if g else None, valor_obra=o["valor"] if o else None
        )
        return Decimal(str(vigente.valor))

    async def fijar_regla(self, castillo_id: UUID, regla: str) -> None:
        await self._sesion.execute(text("update muro_castillo set regla = :r where id = :i and origen = 'regla'"), {"i": str(castillo_id), "r": regla})

    async def fijar_clave(self, castillo_id: UUID, clave: str) -> None:
        await self._sesion.execute(text("update muro_castillo set clave = :c where id = :i and origen = 'regla'"), {"i": str(castillo_id), "c": clave})

    async def borrar(self, castillos: list[UUID]) -> None:
        if castillos:
            await self._sesion.execute(text("delete from muro_castillo where id = any(cast(:ids as uuid[]))"), {"ids": [str(c) for c in castillos]})

    async def fijar_cargos(self, cargos: dict[UUID, UUID | None]) -> None:
        if not cargos:
            return
        await self._sesion.execute(
            text(
                "update muro_castillo c set cargo_tramo_id = v.tramo from unnest(cast(:ids as uuid[]), cast(:tramos as uuid[])) as v(id, tramo) "
                "where c.id = v.id and c.cargo_tramo_id is distinct from v.tramo"
            ),
            {"ids": [str(c) for c in cargos], "tramos": [str(t) if t else None for t in cargos.values()]},
        )

    async def cargado_por_tramo(self, plano_id: UUID, version_plano: int) -> dict[UUID, Decimal]:
        filas = (
            await self._sesion.execute(
                text(
                    "select cargo_tramo_id, sum(ancho_m) as ancho from muro_castillo "
                    "where plano_id = :p and version_plano = :v and cargo_tramo_id is not null and not suprimido group by cargo_tramo_id"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).all()
        return {UUID(str(t)): Decimal(str(a)) for t, a in filas}

    async def pasar_de_nodo(self, *, de: UUID, a: UUID) -> int:
        r = await self._sesion.execute(
            text(
                "update muro_castillo set nodo_id = :a where nodo_id = :d and (origen = 'manual' or movido) "
                "and not exists (select 1 from muro_castillo o where o.nodo_id = :a and not o.suprimido)"
            ),
            {"a": str(a), "d": str(de)},
        )
        return int(r.rowcount or 0)  # type: ignore[attr-defined]

    async def pasar_a_tramo(self, castillo_id: UUID, *, tramo_id: UUID, distancia_m: Decimal) -> None:
        await self._sesion.execute(
            text("update muro_castillo set tramo_id = :t, nodo_id = null, distancia_m = :d where id = :i"),
            {"i": str(castillo_id), "t": str(tramo_id), "d": distancia_m},
        )

    async def de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select c.id as castillo_id, c.cargo_tramo_id as trazo_id, c.elemento_ref as ref, c.tipo_a_mano, ep.id as elemento_id, ep.clave,
                           t.muro_ubicacion as ubicacion, t.espacio_id, t.espacio_comparte_id, t.espacio_reparto_pct,
                           app.numero_de_planta(p.obra_id, n.id) as numero_de_nivel, n.id as nivel_id, coalesce(t.muro_etapa_id, x.etapa_id) as etapa_id
                      from muro_castillo c
                      join trazo t on t.id = c.cargo_tramo_id and t.hueco_de is null and not t.propuesta
                      join plano p on p.id = t.plano_id
                      left join nivel_de_obra nh on nh.id = p.nivel_de_obra_id
                      join elemento_parametrico ep on lower(btrim(ep.clave)) = lower(btrim(c.elemento_ref)) and ep.vigente
                      left join lateral (
                        select coalesce(a.nivel_id, pn.nivel_id) as nivel_id, coalesce(a.etapa_id, pn.etapa_id) as etapa_id
                          from enlace_cuantificacion e
                          left join actividad a on a.id = e.actividad_id
                          left join prototipo_nodo pn on pn.id = e.prototipo_nodo_id
                         where e.trazo_id = t.id and e.vigente and coalesce(a.nivel_id, pn.nivel_id, a.etapa_id, pn.etapa_id) is not null
                         order by e.created_at, e.id limit 1
                      ) x on true
                      left join nivel n on n.id = coalesce(t.muro_nivel_id, nh.nivel_id, x.nivel_id)
                     where p.obra_id = :o and not c.suprimido
                     order by c.created_at, c.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def ubicar(self, obra_id: UUID, plano_id: UUID | None = None) -> dict[str, Any]:
        return dict(await ubicar_castillos(self._sesion, obra_id, plano_id))

    async def del_tramo_y_sus_nodos(self, trazo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    f"""
                    select {', '.join('c.' + c.strip() for c in _COLUMNAS.split(','))}
                      from muro_castillo c join muro_tramo mt on mt.trazo_id = :t
                     where not c.suprimido and (c.tramo_id = mt.trazo_id or c.nodo_id in (mt.nodo_ini_id, mt.nodo_fin_id))
                     order by c.created_at, c.id
                    """  # noqa: S608
                ),
                {"t": str(trazo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]
