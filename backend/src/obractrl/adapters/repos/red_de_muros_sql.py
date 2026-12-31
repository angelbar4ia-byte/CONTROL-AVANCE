"""SQL de la red de muros por nodos (migración 0165). RLS por organización y obra visible (igual que `trazo`)."""

from __future__ import annotations

import json
from collections.abc import Iterable
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.memoria_de_lectura import recordada, recordar_juntas

__all__ = ["RepositorioRedDeMurosSQL"]


class RepositorioRedDeMurosSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    @recordada
    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, obra_id, escala_m_por_unidad from plano where id = :p"), {"p": str(plano_id)}
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def versiones_con_red(self, plano_id: UUID) -> list[int]:
        filas: list[Any] = list((
            await self._sesion.execute(
                text("select distinct version_plano from muro_nodo where plano_id = :p order by version_plano"), {"p": str(plano_id)}
            )
        ).scalars().all())
        return [int(v) for v in filas]

    async def hojas_con_red(self, obra_id: UUID) -> list[UUID]:
        filas: list[Any] = list((
            await self._sesion.execute(
                text("select p.id from plano p where p.obra_id = :o and exists (select 1 from muro_nodo n where n.plano_id = p.id) order by p.id"),
                {"o": str(obra_id)},
            )
        ).scalars().all())
        return [UUID(str(i)) for i in filas]

    async def reescalar_lo_colocado(self, plano_id: UUID, factor: Decimal) -> None:
        parametros = {"p": str(plano_id), "f": factor}
        await self._sesion.execute(
            text(
                "update vano v set posicion_m = round(v.posicion_m * cast(:f as numeric), 3) from trazo t "
                "where t.id = v.trazo_id and t.plano_id = :p and v.posicion_m is not null"
            ),
            parametros,
        )
        await self._sesion.execute(
            text(
                "update muro_castillo set distancia_m = round(distancia_m * cast(:f as numeric), 3) "
                "where plano_id = :p and distancia_m is not null and (origen = 'manual' or movido)"
            ),
            parametros,
        )

    @recordada
    async def red(self, plano_id: UUID, version_plano: int) -> dict[str, Any]:
        nodos = (
            await self._sesion.execute(
                text(
                    "select id, ST_X(geometria) as x, ST_Y(geometria) as y from muro_nodo "
                    "where plano_id = :p and version_plano = :v order by created_at, id"
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        tramos = (
            await self._sesion.execute(
                text(
                    """
                    select mt.trazo_id, mt.nodo_ini_id, mt.nodo_fin_id, t.grosor_m, mt.orden, mt.recorte_ini_m, mt.recorte_fin_m,
                           t.autor_id, t.aprobado_por
                      from muro_tramo mt join trazo t on t.id = mt.trazo_id
                     where t.plano_id = :p and t.version_plano = :v
                     order by mt.orden
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        # Son dos consultas (dos fotos en READ COMMITTED): un tramo trazado entre las dos trae un nodo que la primera no vio. Se queda fuera: la red que se lee es la de antes del alta.
        vistos = {str(n["id"]) for n in nodos}
        return {
            "nodos": [dict(n) for n in nodos],
            "tramos": [dict(t) for t in tramos if str(t["nodo_ini_id"]) in vistos and str(t["nodo_fin_id"]) in vistos],
        }

    async def nodo(self, nodo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, plano_id, version_plano, ST_X(geometria) as x, ST_Y(geometria) as y from muro_nodo where id = :n"),
                {"n": str(nodo_id)},
            )
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    @recordada
    async def tramo(self, trazo_id: UUID) -> dict[str, Any] | None:
        clave = str(UUID(str(trazo_id)))
        return (await self._tramos([clave])).get(clave)

    async def leer_tramos_de_una_vez(self, trazo_ids: Iterable[Any]) -> None:
        """Con la memoria de lectura abierta, deja leído `tramo` de todos esos trazos con una sola consulta."""
        ids = list(dict.fromkeys(str(UUID(str(t))) for t in trazo_ids))
        await recordar_juntas(self._sesion, self.tramo, ids, self._tramos, None)

    async def _tramos(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select mt.trazo_id, mt.plano_id, t.version_plano, mt.nodo_ini_id, mt.nodo_fin_id "
                    "from muro_tramo mt join trazo t on t.id = mt.trazo_id where mt.trazo_id = any(cast(:ids as uuid[]))"
                ),
                {"ids": ids},
            )
        ).mappings().all()
        return {str(f["trazo_id"]): dict(f) for f in filas}

    async def crear_nodo(self, nodo_id: UUID, *, plano_id: UUID, version_plano: int, x: float, y: float) -> None:
        await self._sesion.execute(
            text(
                "insert into muro_nodo (id, org_id, plano_id, version_plano, geometria) values "
                "(:id, cast(current_setting('app.org_id') as uuid), :p, :v, ST_SetSRID(ST_MakePoint(:x, :y), 0))"
            ),
            {"id": str(nodo_id), "p": str(plano_id), "v": version_plano, "x": x, "y": y},
        )

    async def crear_tramo(self, trazo_id: UUID, *, plano_id: UUID, nodo_ini_id: UUID, nodo_fin_id: UUID) -> None:
        await self._sesion.execute(
            text(
                "insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id) values "
                "(:t, cast(current_setting('app.org_id') as uuid), :p, :a, :b)"
            ),
            {"t": str(trazo_id), "p": str(plano_id), "a": str(nodo_ini_id), "b": str(nodo_fin_id)},
        )
        # La geometría del tramo es la de sus nodos, bit a bit (la comparación del cierre de la transacción es exacta).
        await self._sesion.execute(
            text(
                "update trazo set geometria = (select ST_MakeLine(a.geometria, b.geometria) from muro_nodo a, muro_nodo b "
                "where a.id = :a and b.id = :b) where id = :t"
            ),
            {"t": str(trazo_id), "a": str(nodo_ini_id), "b": str(nodo_fin_id)},
        )

    async def fijar_nodo(self, nodo_id: UUID, x: float, y: float) -> None:
        await self._sesion.execute(
            text("update muro_nodo set geometria = ST_SetSRID(ST_MakePoint(:x, :y), 0) where id = :n"),
            {"n": str(nodo_id), "x": x, "y": y},
        )

    async def ajustar_trazos_del_nodo(self, nodo_id: UUID) -> list[UUID]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    update trazo t set geometria = ST_MakeLine(a.geometria, b.geometria)
                      from muro_tramo mt
                      join muro_nodo a on a.id = mt.nodo_ini_id
                      join muro_nodo b on b.id = mt.nodo_fin_id
                     where t.id = mt.trazo_id and (mt.nodo_ini_id = :n or mt.nodo_fin_id = :n)
                    returning t.id
                    """
                ),
                {"n": str(nodo_id)},
            )
        ).scalars().all()
        return [UUID(str(i)) for i in filas]

    async def fijar_recortes(self, recortes: dict[UUID, tuple[Decimal, Decimal]]) -> None:
        for trazo_id, (ini, fin) in recortes.items():
            await self._sesion.execute(
                text("update muro_tramo set recorte_ini_m = :i, recorte_fin_m = :f where trazo_id = :t"),
                {"t": str(trazo_id), "i": ini, "f": fin},
            )

    async def quitar_nodos_sin_tramos(self, plano_id: UUID, version_plano: int) -> int:
        r = await self._sesion.execute(
            text(
                "delete from muro_nodo n where n.plano_id = :p and n.version_plano = :v and not exists "
                "(select 1 from muro_tramo mt where mt.nodo_ini_id = n.id or mt.nodo_fin_id = n.id)"
            ),
            {"p": str(plano_id), "v": version_plano},
        )
        return int(r.rowcount or 0)  # type: ignore[attr-defined]

    async def pasar_tramos_de_nodo(self, *, de: UUID, a: UUID) -> None:
        await self._sesion.execute(
            text("update muro_tramo set nodo_ini_id = :a where nodo_ini_id = :d"), {"a": str(a), "d": str(de)}
        )
        await self._sesion.execute(
            text("update muro_tramo set nodo_fin_id = :a where nodo_fin_id = :d"), {"a": str(a), "d": str(de)}
        )
        await self.ajustar_trazos_del_nodo(a)
        await self._sesion.execute(text("delete from muro_nodo where id = :d"), {"d": str(de)})

    async def quitar_uniones_del_trazo(self, trazo_id: UUID) -> int:
        existe = (await self._sesion.execute(text("select to_regclass('public.trazo_union') is not null"))).scalar_one()
        if not existe:
            return 0
        r = await self._sesion.execute(text("delete from trazo_union where trazo_id = :t"), {"t": str(trazo_id)})
        return int(r.rowcount or 0)  # type: ignore[attr-defined]

    async def muros_por_adoptar(self, plano_id: UUID, version_plano: int) -> dict[str, list[dict[str, Any]]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select t.id as trazo_id, GeometryType(t.geometria) as tipo, ST_NPoints(t.geometria) as n, t.grosor_m,
                           ST_X(ST_StartPoint(t.geometria)) as x1, ST_Y(ST_StartPoint(t.geometria)) as y1,
                           ST_X(ST_EndPoint(t.geometria)) as x2, ST_Y(ST_EndPoint(t.geometria)) as y2
                      from trazo t
                     where t.plano_id = :p and t.version_plano = :v and t.hueco_de is null and t.grosor_m is not null
                       and GeometryType(t.geometria) = 'LINESTRING' and t.revestimiento_de is null
                       and not exists (select 1 from muro_tramo mt where mt.trazo_id = t.id)
                     order by t.created_at, t.id
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).mappings().all()
        return {
            "adoptables": [dict(f) for f in filas if f["n"] == 2],
            "legados": [{"trazo_id": f["trazo_id"], "vertices": f["n"]} for f in filas if f["n"] != 2],
        }

    async def vanos_del_tramo(self, trazo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select id, clave, posicion_m, ancho_m, tipo from vano where trazo_id = :t order by created_at, id"), {"t": str(trazo_id)}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def castillos_sembrados(self, trazo_id: UUID) -> int:
        return int((await self._sesion.execute(text("select count(*) from vano where trazo_id = :t and tipo = 'castillo'"), {"t": str(trazo_id)})).scalar_one())

    async def revestimientos_de(self, trazo_id: UUID) -> int:
        return int((await self._sesion.execute(text("select count(*) from trazo where revestimiento_de = :t"), {"t": str(trazo_id)})).scalar_one())

    async def partir_tramo(self, trazo_id: UUID, *, nuevo_trazo_id: UUID, nodo_id: UUID, nodo_fin_id: UUID, plano_id: UUID) -> None:
        columnas = (
            await self._sesion.execute(
                text(
                    "select column_name from information_schema.columns where table_schema = 'public' and table_name = 'trazo' and is_generated = 'NEVER' "
                    "and column_name not in ('id', 'created_at', 'geometria') order by ordinal_position"
                )
            )
        ).scalars().all()
        lista = ", ".join(columnas)
        await self._sesion.execute(
            text(f"insert into trazo (id, geometria, {lista}) select :n, geometria, {lista} from trazo where id = :t"),  # noqa: S608
            {"n": str(nuevo_trazo_id), "t": str(trazo_id)},
        )
        await self._sesion.execute(
            text(
                "insert into muro_tramo (trazo_id, org_id, plano_id, nodo_ini_id, nodo_fin_id, espacio_izq_id, espacio_der_id) "
                "select :n, cast(current_setting('app.org_id') as uuid), :p, :a, :b, espacio_izq_id, espacio_der_id from muro_tramo where trazo_id = :t"
            ),
            {"n": str(nuevo_trazo_id), "p": str(plano_id), "a": str(nodo_id), "b": str(nodo_fin_id), "t": str(trazo_id)},
        )
        await self._sesion.execute(text("update muro_tramo set nodo_fin_id = :a where trazo_id = :t"), {"a": str(nodo_id), "t": str(trazo_id)})
        await self.ajustar_trazos_del_nodo(nodo_id)

    async def copiar_enlaces(self, de: UUID, a: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select id, tipo_nodo, actividad_id, prototipo_nodo_id, medida, factor, matriz_concepto_id, conversion "
                    "from enlace_cuantificacion where trazo_id = :t and vigente order by created_at, id"
                ),
                {"t": str(de)},
            )
        ).mappings().all()
        salida: list[dict[str, Any]] = []
        for f in filas:
            nuevo = (
                await self._sesion.execute(
                    text(
                        "insert into enlace_cuantificacion (org_id, trazo_id, tipo_nodo, actividad_id, prototipo_nodo_id, medida, factor, matriz_concepto_id, conversion) "
                        "select org_id, :a, tipo_nodo, actividad_id, prototipo_nodo_id, medida, factor, matriz_concepto_id, conversion "
                        "from enlace_cuantificacion where id = :i returning id"
                    ),
                    {"a": str(a), "i": str(f["id"])},
                )
            ).scalar_one()
            salida.append({"id_de": f["id"], "id_a": nuevo, "conversion": f["conversion"]})
        return salida

    async def fijar_conversion(self, enlace_id: UUID, conversion: dict[str, Any]) -> None:
        await self._sesion.execute(
            text("update enlace_cuantificacion set conversion = cast(:c as jsonb) where id = :i"), {"i": str(enlace_id), "c": json.dumps(conversion)}
        )

    async def pasar_vanos(self, vanos: list[tuple[UUID, Decimal]], a: UUID) -> None:
        for vano_id, posicion in vanos:
            await self._sesion.execute(
                text("update vano set trazo_id = :a, posicion_m = :p where id = :i"), {"a": str(a), "p": posicion, "i": str(vano_id)}
            )

    async def ajustar_vanos_al_largo(self, plano_id: UUID, version_plano: int) -> list[UUID]:
        """Corre al centro más cercano que cabe los vanos de los tramos de la hoja que se salieron porque el tramo se acortó (un nodo se movió). Un vano más ancho que el tramo no se
        toca (queda como estaba: lo dirá la validación al editarlo). Devuelve los tramos cuyos vanos se movieron."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    update vano v set posicion_m = round(greatest(v.ancho_m / 2, least(v.posicion_m, q.largo - v.ancho_m / 2))::numeric, 3)
                      from (select t.id, ST_Length(t.geometria) * coalesce(p.escala_m_por_unidad, 1) as largo
                              from trazo t join muro_tramo mt on mt.trazo_id = t.id join plano p on p.id = t.plano_id
                             where t.plano_id = :p and t.version_plano = :v) q
                     where v.trazo_id = q.id and v.tipo <> 'castillo' and v.posicion_m is not null and v.ancho_m <= q.largo
                       and (v.posicion_m + v.ancho_m / 2 > q.largo or v.posicion_m - v.ancho_m / 2 < 0)
                    returning v.trazo_id
                    """
                ),
                {"p": str(plano_id), "v": version_plano},
            )
        ).scalars().all()
        return [UUID(str(t)) for t in dict.fromkeys(filas)]
