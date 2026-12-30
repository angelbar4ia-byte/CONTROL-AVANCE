"""Cotizaciones de hojas de presupuesto (0227). El alcance lo ponen las políticas de RLS."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioCotizacionesDeHojaSQL"]

_COLUMNAS = {"estado", "respuesta", "respondida_por", "respondida_en", "obra_id"}
_RESUMEN = """
    q.id, q.hoja_id, q.folio, q.nombre, q.cliente, q.condiciones, q.vence_en, q.costo_directo, q.subtotal, q.iva_pct, q.iva, q.total,
    q.estado, q.respuesta, q.creada_en, c.nombre as creada_por, q.respondida_en, r.nombre as respondida_por, q.obra_id, o.clave as obra_clave,
    h.archivo_cliente_id is not null as con_excel_del_cliente
"""
_DESDE = """
    from cotizacion_de_hoja q
    join hoja_presupuesto h on h.id = q.hoja_id
    left join usuario c on c.id = q.creada_por
    left join usuario r on r.id = q.respondida_por
    left join obra o on o.id = q.obra_id
"""


def _valor(v: Any) -> Any:
    return str(v) if isinstance(v, UUID) else v


class RepositorioCotizacionesDeHojaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def _filas(self, sql: str, **p: Any) -> list[dict[str, Any]]:
        return [dict(f) for f in (await self._sesion.execute(text(sql), {k: _valor(v) for k, v in p.items()})).mappings()]

    async def listar(self, hoja_id: UUID) -> list[dict[str, Any]]:
        return await self._filas(f"select {_RESUMEN} {_DESDE} where q.hoja_id = :h order by q.creada_en desc, q.folio desc", h=hoja_id)

    async def todas(self) -> list[dict[str, Any]]:
        return await self._filas("select id, hoja_id, folio, nombre, cliente, creada_en, estado, subtotal from cotizacion_de_hoja order by creada_en desc, folio desc")

    async def obtener(self, cotizacion_id: UUID, *, bloquear: bool = False) -> dict[str, Any] | None:
        filas = await self._filas(
            f"select {_RESUMEN}, q.renglones::text as renglones, (select g.nombre from organizacion g where g.id = q.org_id) as organizacion "
            f"{_DESDE} where q.id = :id {'for update of q' if bloquear else ''}",
            id=cotizacion_id,
        )
        if not filas:
            return None
        return {**filas[0], "renglones": [_leer(r) for r in json.loads(filas[0]["renglones"])]}

    async def crear(self, datos: dict[str, Any]) -> UUID:
        # El folio es consecutivo por organización: quien emite otra al mismo tiempo espera su turno.
        await self._sesion.execute(text("select pg_advisory_xact_lock(hashtextextended('cotizacion_de_hoja:' || current_setting('app.org_id'), 0))"))
        [fila] = await self._filas(
            """
            insert into cotizacion_de_hoja (org_id, folio, hoja_id, nombre, cliente, condiciones, vence_en, renglones, costo_directo,
                                            subtotal, iva_pct, iva, total, creada_por)
            select app.current_org_id(),
                   'COT-' || lpad((coalesce(max(substring(folio from '[0-9]+$')::int), 0) + 1)::text, 4, '0'),
                   cast(:hoja_id as uuid), :nombre, :cliente, :condiciones, cast(:vence_en as date), cast(:renglones as jsonb), :costo_directo,
                   :subtotal, :iva_pct, :iva, :total, cast(:usuario_id as uuid)
              from cotizacion_de_hoja where org_id = app.current_org_id()
            returning id
            """,
            **{**datos, "renglones": json.dumps(datos["renglones"], default=str)},
        )
        return UUID(str(fila["id"]))

    async def reemplazar_enviadas(self, hoja_id: UUID) -> None:
        await self._sesion.execute(
            text("update cotizacion_de_hoja set estado = 'reemplazada' where hoja_id = :h and estado = 'enviada'"), {"h": str(hoja_id)}
        )

    async def cambiar(self, cotizacion_id: UUID, cambios: dict[str, Any]) -> None:
        columnas = [c for c in cambios if c in _COLUMNAS]
        await self._sesion.execute(
            text(f"update cotizacion_de_hoja set {', '.join(f'{c} = :{c}' for c in columnas)} where id = :fila_id"),
            {"fila_id": str(cotizacion_id), **{c: _valor(cambios[c]) for c in columnas}},
        )

    async def niveles_y_etapas(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        return (
            await self._filas("select id, descripcion as nombre from nivel"),
            await self._filas("select id, descripcion as nombre, nivel_id from etapa_constructiva"),
        )

    async def conceptos_que_ya_no_estan(self, conceptos: list[UUID]) -> set[UUID]:
        activos = await self._filas(
            "select id from concepto where estatus = 'activo' and id = any(cast(:ids as uuid[]))", ids=[str(c) for c in conceptos]
        )
        return set(conceptos) - {f["id"] for f in activos}

    async def existe_obra(self, clave: str) -> bool:
        return bool(await self._filas("select 1 from obra where clave = :c", c=clave))

    async def clave_de_prototipo_libre(self, base: str) -> str:
        clave, n = base, 1
        while await self._filas("select 1 from prototipo where clave = :c", c=clave):
            n += 1
            clave = f"{base}-{n}"
        return clave

    async def crear_arbol_y_presupuesto(self, prototipo_id: UUID, nodos: list[dict[str, Any]], *, nota: str) -> UUID:
        presupuesto_id = uuid4()
        for n in nodos:
            await self._sesion.execute(
                text(
                    """
                    insert into prototipo_nodo (id, org_id, prototipo_id, parent_id, tipo, nombre, clave, concepto_id, nivel_id, etapa_id,
                                                orden, cantidad, ocurrencia)
                    values (:id, app.current_org_id(), :p, cast(:parent_id as uuid), cast(:tipo as tipo_prototipo_nodo), :nombre, :clave,
                            cast(:concepto_id as uuid), cast(:nivel_id as uuid), cast(:etapa_id as uuid), :orden, :cantidad, :ocurrencia)
                    """
                ),
                {
                    "p": str(prototipo_id),
                    **{
                        c: _valor(n[c])
                        for c in ("id", "parent_id", "tipo", "nombre", "clave", "concepto_id", "nivel_id", "etapa_id", "orden", "cantidad", "ocurrencia")
                    },
                },
            )
        conceptos = [n for n in nodos if n["tipo"] == "concepto"]
        await self._sesion.execute(
            text(
                """
                insert into presupuesto (id, org_id, prototipo_id, version, vigente, origen, monto_total, estado, nota)
                values (:id, app.current_org_id(), :p, 1, true, 'cotizacion', :m, 'confirmada', :nota)
                """
            ),
            {"id": str(presupuesto_id), "p": str(prototipo_id), "m": sum((n["importe"] for n in conceptos), Decimal(0)), "nota": nota},
        )
        await self._sesion.execute(
            text(
                """
                insert into partida_presupuesto (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe, orden)
                values (app.current_org_id(), :b, :c, :n, :q, :pu, :i, :o)
                """
            ),
            [
                {
                    "b": str(presupuesto_id), "c": str(n["concepto_id"]), "n": str(n["id"]), "q": n["cantidad"], "pu": n["costo_unitario"],
                    "i": n["importe"], "o": i,
                }
                for i, n in enumerate(conceptos)
            ],
        )
        return presupuesto_id


def _leer(r: dict[str, Any]) -> dict[str, Any]:
    ids = {k: UUID(r[k]) if r[k] else None for k in ("id", "parent_id", "concepto_id")}
    numeros = {k: Decimal(r[k]) if r[k] is not None else None for k in ("cantidad", "costo_unitario", "costo", "precio_unitario", "importe")}
    return {**r, **ids, **numeros}
