"""SQL de las capas de acabado (migración 0221): el catálogo, el ajuste de un muro y las partidas elegidas a mano. RLS por organización."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.capas_de_acabado import ErrorDeCapa

__all__ = ["RepositorioCapasDeMuroSQL"]


def _json(valor: Any) -> Any:
    return json.loads(valor) if isinstance(valor, str) else valor


class RepositorioCapasDeMuroSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **p: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), p)).mappings().all()]

    # ── Catálogo ─────────────────────────────────────────────────────────────────────────────────

    async def catalogo(self) -> list[dict[str, Any]]:
        capas = await self._filas(
            "select id, nombre, dibujo, sigue_bajo_azulejo, orden, activa from capa_de_acabado order by orden, lower(nombre), id"
        )
        conceptos = await self._filas(
            """
            select x.capa_id, x.cara, x.concepto_id, x.desde_m, x.hasta_m, x.orden, c.clave, c.descripcion, u.clave as unidad
              from capa_de_acabado_concepto x
              join concepto c on c.id = x.concepto_id
              left join unidad u on u.id = c.unidad_id
             order by x.capa_id, x.cara desc, x.orden, x.id
            """
        )
        por_capa: dict[str, list[dict[str, Any]]] = {}
        for f in conceptos:
            por_capa.setdefault(str(f["capa_id"]), []).append({**f, "concepto_id": str(f["concepto_id"])})
        return [{**c, "conceptos": por_capa.get(str(c["id"]), [])} for c in capas]

    async def conceptos_por_id(self, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        validos: list[str] = []
        for i in ids:
            try:
                validos.append(str(UUID(str(i))))
            except ValueError:
                continue
        if not validos:
            return {}
        filas = await self._filas(
            "select c.id, c.clave, c.descripcion, u.clave as unidad from concepto c left join unidad u on u.id = c.unidad_id "
            "where c.id = any(cast(:ids as uuid[]))",
            ids=validos,
        )
        return {str(f["id"]): f for f in filas}

    async def conceptos_por_clave(self, claves: Sequence[str]) -> dict[str, dict[str, Any]]:
        filas = await self._filas(
            "select c.id, c.clave, c.descripcion, u.clave as unidad from concepto c left join unidad u on u.id = c.unidad_id "
            "where upper(c.clave) = any(cast(:claves as text[]))",
            claves=[c.upper() for c in claves],
        )
        return {str(f["clave"]).upper(): f for f in filas}

    async def _escribir_conceptos(self, capa_id: UUID, conceptos: Sequence[dict[str, Any]]) -> None:
        for c in conceptos:
            await self._sesion.execute(
                text(
                    "insert into capa_de_acabado_concepto (org_id, capa_id, cara, concepto_id, desde_m, hasta_m, orden) "
                    "values (app.current_org_id(), :capa, :cara, :concepto, cast(:desde as numeric), cast(:hasta as numeric), :orden)"
                ),
                {
                    "capa": str(capa_id), "cara": c["cara"], "concepto": c["concepto_id"], "desde": c["desde_m"], "hasta": c["hasta_m"],
                    "orden": c["orden"],
                },
            )

    async def crear_capa(self, datos: dict[str, Any], *, autor_id: UUID) -> UUID:
        try:
            async with self._sesion.begin_nested():
                capa_id = (
                    await self._sesion.execute(
                        text(
                            "insert into capa_de_acabado (org_id, nombre, dibujo, sigue_bajo_azulejo, orden, activa, creada_por) "
                            "values (app.current_org_id(), :nombre, :dibujo, :sigue_bajo_azulejo, :orden, :activa, :autor) returning id"
                        ),
                        {**{k: datos[k] for k in ("nombre", "dibujo", "sigue_bajo_azulejo", "orden", "activa")}, "autor": str(autor_id)},
                    )
                ).scalar_one()
                await self._escribir_conceptos(capa_id, datos["conceptos"])
        except IntegrityError as e:
            raise ErrorDeCapa(f"Ya hay una capa que se llama «{datos['nombre']}».") from e
        return UUID(str(capa_id))

    async def cambiar_capa(self, capa_id: UUID, datos: dict[str, Any]) -> bool:
        try:
            async with self._sesion.begin_nested():
                hecho = (
                    await self._sesion.execute(
                        text(
                            "update capa_de_acabado set nombre = :nombre, dibujo = :dibujo, sigue_bajo_azulejo = :sigue_bajo_azulejo, "
                            "orden = :orden, activa = :activa where id = :i returning id"
                        ),
                        {**{k: datos[k] for k in ("nombre", "dibujo", "sigue_bajo_azulejo", "orden", "activa")}, "i": str(capa_id)},
                    )
                ).first()
                if hecho is None:
                    return False
                await self._sesion.execute(text("delete from capa_de_acabado_concepto where capa_id = :i"), {"i": str(capa_id)})
                await self._escribir_conceptos(capa_id, datos["conceptos"])
        except IntegrityError as e:
            raise ErrorDeCapa(f"Ya hay una capa que se llama «{datos['nombre']}».") from e
        return True

    # ── Muros ────────────────────────────────────────────────────────────────────────────────────

    async def muro(self, trazo_id: UUID) -> dict[str, Any] | None:
        filas = await self._filas(
            """
            select t.id as trazo_id, t.plano_id, p.obra_id, t.muro_capas, t.muro_plantilla_id, geometrytype(t.geometria) = 'LINESTRING' as es_linea,
                   t.revestimiento_de is not null as es_revestimiento
              from trazo t join plano p on p.id = t.plano_id
             where t.id = :t
            """,
            t=str(trazo_id),
        )
        if not filas:
            return None
        return {**filas[0], "muro_capas": _json(filas[0]["muro_capas"])}

    async def fijar_muro_capas(self, trazo_id: UUID, valor: dict[str, Any] | None) -> None:
        await self._sesion.execute(
            text("update trazo set muro_capas = cast(:v as jsonb) where id = :t"),
            {"v": None if valor is None else json.dumps(valor), "t": str(trazo_id)},
        )

    async def muros_del_plano(self, plano_id: UUID, plantillas: Sequence[UUID]) -> list[dict[str, Any]]:
        return await self._filas(
            """
            select t.id as trazo_id, t.muro_plantilla_id
              from trazo t
             where t.plano_id = :p and t.muro_plantilla_id = any(cast(:ids as uuid[])) and t.hueco_de is null and not t.propuesta
               and t.revestimiento_de is null
             order by t.created_at, t.id
            """,
            p=str(plano_id),
            ids=[str(i) for i in plantillas],
        )

    # ── Partidas elegidas ────────────────────────────────────────────────────────────────────────

    async def obra_existe(self, obra_id: UUID) -> bool:
        return bool(await self._filas("select 1 from obra where id = :o", o=str(obra_id)))

    async def partidas_elegidas(self, obra_id: UUID) -> list[dict[str, Any]]:
        return await self._filas(
            """
            select e.concepto_id, c.clave, e.planta_id, e.fachada, e.nodo_id, n.nombre as partida
              from obra_partida_de_capa e
              join concepto c on c.id = e.concepto_id
              join prototipo_nodo n on n.id = e.nodo_id
             where e.obra_id = :o
             order by c.clave, e.fachada, e.planta_id
            """,
            o=str(obra_id),
        )

    async def elegir_partida(
        self, obra_id: UUID, *, concepto_id: UUID, planta_id: UUID | None, fachada: bool, nodo_id: UUID | None, autor_id: UUID
    ) -> None:
        donde = {"o": str(obra_id), "c": str(concepto_id), "p": str(planta_id) if planta_id else None, "f": fachada}
        await self._sesion.execute(
            text(
                "delete from obra_partida_de_capa where obra_id = :o and concepto_id = :c and fachada = :f "
                "and planta_id is not distinct from cast(:p as uuid)"
            ),
            donde,
        )
        if nodo_id is not None:
            await self._sesion.execute(
                text(
                    "insert into obra_partida_de_capa (org_id, obra_id, concepto_id, planta_id, fachada, nodo_id, elegida_por) "
                    "values (app.current_org_id(), :o, :c, cast(:p as uuid), :f, :n, :autor)"
                ),
                {**donde, "n": str(nodo_id), "autor": str(autor_id)},
            )
