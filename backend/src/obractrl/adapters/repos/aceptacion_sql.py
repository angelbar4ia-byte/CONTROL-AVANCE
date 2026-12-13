"""Repositorio SQL de la aceptación por parte (migración 0179). Siempre bajo RLS."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioAceptacionSQL"]


class RepositorioAceptacionSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def renglones_de_la_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.cant_base, a.precio_unitario, a.modo_cantidad::text as modo_cantidad,
                           c.clave as concepto_clave, u.clave as unidad,
                           coalesce(a.descripcion, c.descripcion, '') as descripcion,
                           case when a.parte_independiente then 'concepto:' || a.id::text
                                when a.etapa_id is not null then 'etapa:' || a.etapa_id::text
                                else 'sin_etapa:-' end as clave
                      from actividad a
                      left join concepto c on c.id = a.concepto_id
                      left join unidad u on u.id = c.unidad_id
                     where a.obra_id = :obra_id
                    """
                ),
                {"obra_id": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def aplicar_cantidad(self, actividad_id: UUID, cantidad: Decimal) -> None:
        await self._sesion.execute(
            text(
                """
                update actividad
                   set cant_estimada = case when modo_cantidad = 'estimada' then cant_base else cant_estimada end,
                       -- Escenario 5 (0187): en una obra de diseño, lo que decía el prototipo se guarda la primera vez que lo medido lo sustituye.
                       cant_heredada = case when modo_cantidad = 'heredada' and cant_heredada is null
                                             and exists (select 1 from diseno_de_prototipo d where d.obra_id = actividad.obra_id)
                                            then cant_base else cant_heredada end,
                       cant_base = :c, cant_programada = least(cant_programada, :c),
                       modo_cantidad = 'medida'
                 where id = :id
                """
            ),
            {"c": cantidad, "id": str(actividad_id)},
        )

    async def registrar(
        self,
        *,
        obra_id: UUID,
        clave: str,
        usuario_id: UUID,
        rol: str,
        nota: str | None,
        importe_antes: Decimal,
        importe_despues: Decimal,
        arbol_clonado_de: UUID | None,
        lineas: Sequence[dict[str, Any]],
    ) -> UUID:
        aceptacion_id = UUID(
            str(
                (
                    await self._sesion.execute(
                        text(
                            """
                            insert into parte_aceptacion
                                (org_id, obra_id, clave, usuario_id, rol, nota, importe_antes, importe_despues, n_cambios, arbol_clonado_de, version_clonada_de)
                            values (app.current_org_id(), :o, :c, :u, :r, :n, :ia, :id, :nc, cast(:arbol as uuid),
                                    case when cast(:arbol as uuid) is null then null
                                         else (select prototipo_version_id from obra where id = :o) end)
                            returning id
                            """
                        ),
                        {
                            "o": str(obra_id), "c": clave, "u": str(usuario_id), "r": rol, "n": nota, "ia": importe_antes, "id": importe_despues,
                            "nc": len(lineas), "arbol": str(arbol_clonado_de) if arbol_clonado_de else None,
                        },
                    )
                ).scalar_one()
            )
        )
        for linea in lineas:
            await self._sesion.execute(
                text(
                    """
                    insert into parte_aceptacion_linea
                        (org_id, aceptacion_id, actividad_id, concepto_clave, descripcion, cant_antes, cant_despues, precio, delta_importe)
                    values (app.current_org_id(), :a, :act, :ck, :d, :ca, :cd, :p, :di)
                    """
                ),
                {
                    "a": str(aceptacion_id), "act": str(linea["actividad_id"]), "ck": linea["concepto_clave"], "d": linea["descripcion"] or "",
                    "ca": linea["cant_antes"], "cd": linea["cant_despues"], "p": linea["precio"], "di": linea["delta_importe"],
                },
            )
        return aceptacion_id

    async def historial(self, obra_id: UUID, *, limite: int = 100) -> list[dict[str, Any]]:
        cabeceras = (
            await self._sesion.execute(
                text(
                    """
                    select id, clave, usuario_id, rol, nota, importe_antes, importe_despues, n_cambios, arbol_clonado_de, version_clonada_de, aceptada_en
                      from parte_aceptacion where obra_id = :o order by aceptada_en desc, id limit :l
                    """
                ),
                {"o": str(obra_id), "l": limite},
            )
        ).mappings().all()
        salida: list[dict[str, Any]] = []
        for c in cabeceras:
            lineas = (
                await self._sesion.execute(
                    text(
                        """
                        select actividad_id, concepto_clave, descripcion, cant_antes, cant_despues, precio, delta_importe
                          from parte_aceptacion_linea where aceptacion_id = :a order by concepto_clave nulls last, descripcion, id
                        """
                    ),
                    {"a": str(c["id"])},
                )
            ).mappings().all()
            salida.append({**dict(c), "lineas": [dict(x) for x in lineas]})
        return salida

    async def arbol_propio(self, obra_id: UUID) -> bool | None:
        fila = (
            await self._sesion.execute(
                text("select p.de_una_obra from obra o join prototipo p on p.id = o.prototipo_id where o.id = :o"), {"o": str(obra_id)}
            )
        ).first()
        return bool(fila[0]) if fila is not None else None
