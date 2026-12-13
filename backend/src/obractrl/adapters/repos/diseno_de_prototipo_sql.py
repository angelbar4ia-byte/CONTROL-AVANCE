"""SQL del escenario 5 (migración 0187). RLS por organización y alcance de la obra; la copia y la versión las hace la base (`app.diseno_publicar`, security definer)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.diseno_de_prototipo import ErrorDeDiseno

__all__ = ["RepositorioDisenoDePrototipoSQL"]


def _error_de_la_base(error: BaseException) -> ErrorDeDiseno | None:
    """Las reglas que la base rechaza con `invalid_parameter_value` (22023): ya publicado, clave repetida, sin cambios, origen borrado. Su mensaje ya está en español."""
    orig = getattr(error, "orig", error)
    codigo = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    texto = str(orig)
    if codigo == "22023" or "InvalidParameterValueError" in texto:
        return ErrorDeDiseno(texto.split(": ", 1)[-1].strip().splitlines()[0])
    return None


class RepositorioDisenoDePrototipoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, clave, nombre, de_una_obra from prototipo where id = :p"), {"p": str(prototipo_id)})
        ).mappings().first()
        return dict(fila) if fila else None

    async def clave_de_prototipo_en_uso(self, clave: str) -> bool:
        return (await self._sesion.execute(text("select 1 from prototipo where clave = :c"), {"c": clave})).first() is not None

    async def marcar_heredadas(self, prototipo_id: UUID) -> int:
        r = await self._sesion.execute(
            text("update prototipo_nodo set modo_cantidad = 'heredada' where prototipo_id = :p and tipo = 'concepto'"), {"p": str(prototipo_id)}
        )
        return int(r.rowcount or 0)

    async def registrar(
        self,
        obra_id: UUID,
        *,
        prototipo_origen_id: UUID,
        version_origen_id: UUID | None,
        destino: str,
        clave_nuevo: str | None,
        nombre_nuevo: str | None,
        autor_id: UUID,
        nodos: Mapping[UUID, UUID],
    ) -> UUID:
        diseno_id = UUID(
            str(
                (
                    await self._sesion.execute(
                        text(
                            """
                            insert into diseno_de_prototipo
                                (org_id, obra_id, prototipo_origen_id, version_origen_id, destino, clave_nuevo, nombre_nuevo, autor_id)
                            values (app.current_org_id(), :o, :p, cast(:v as uuid), :d, :c, :n, :a)
                            returning id
                            """
                        ),
                        {
                            "o": str(obra_id), "p": str(prototipo_origen_id), "v": str(version_origen_id) if version_origen_id else None,
                            "d": destino, "c": clave_nuevo, "n": nombre_nuevo, "a": str(autor_id),
                        },
                    )
                ).scalar_one()
            )
        )
        for origen, copia in nodos.items():
            await self._sesion.execute(
                text("insert into diseno_de_prototipo_nodo (nodo_id, org_id, diseno_id, origen_id) values (:n, app.current_org_id(), :d, :o)"),
                {"n": str(copia), "d": str(diseno_id), "o": str(origen)},
            )
        return diseno_id

    async def diseno(self, obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select d.id, d.obra_id, d.destino, d.clave_nuevo, d.nombre_nuevo, d.estado, d.prototipo_origen_id, d.version_origen_id, d.prototipo_publicado_id,
                           d.version_publicada_id, d.publicado_en, d.created_at,
                           po.clave as origen_clave, po.nombre as origen_nombre, vo.etiqueta as origen_version,
                           pp.clave as publicado_clave, pp.nombre as publicado_nombre, vp.etiqueta as publicado_version, vp.numero as publicado_numero
                      from diseno_de_prototipo d
                      left join prototipo po on po.id = d.prototipo_origen_id
                      left join prototipo_version vo on vo.id = d.version_origen_id
                      left join prototipo pp on pp.id = d.prototipo_publicado_id
                      left join prototipo_version vp on vp.id = d.version_publicada_id
                     where d.obra_id = :o
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def renglones(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.prototipo_nodo_id, c.clave as concepto_clave, coalesce(a.descripcion, c.descripcion, '') as descripcion,
                           a.modo_cantidad::text as modo_cantidad, a.cant_base, a.cant_heredada, a.precio_unitario,
                           case when a.parte_independiente then 'concepto:' || a.id::text
                                when a.etapa_id is not null then 'etapa:' || a.etapa_id::text
                                else 'sin_etapa:-' end as clave_de_parte,
                           -- 4.1: la parte de la actividad ya se aceptó al enviarla a presupuesto (quedó su `parte_aceptacion`).
                           exists (
                             select 1 from parte_aceptacion pa
                              where pa.obra_id = a.obra_id
                                and pa.clave = case when a.parte_independiente then 'concepto:' || a.id::text
                                                    when a.etapa_id is not null then 'etapa:' || a.etapa_id::text
                                                    else 'sin_etapa:-' end
                           ) as aceptada
                      from actividad a left join concepto c on c.id = a.concepto_id
                     where a.obra_id = :o
                     order by a.orden nulls last, a.created_at, a.id
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def publicar(self, obra_id: UUID, nota: str | None, cantidades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(
                        text("select app.diseno_publicar(:o, :n, cast(:c as jsonb))"),
                        {"o": str(obra_id), "n": nota, "c": json.dumps(list(cantidades), default=str)},
                    )
                ).scalar_one()
        except DBAPIError as e:
            traducido = _error_de_la_base(e)
            if traducido is not None:
                raise traducido from e
            raise
        return dict(fila if isinstance(fila, dict) else json.loads(fila))
