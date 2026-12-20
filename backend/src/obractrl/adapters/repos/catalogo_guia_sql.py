"""SQL del catálogo guía del Cuantificador (`application.casos_uso.catalogo_guia`).

RLS acota todo por organización (y las obras por `app.obra_visible`); `org_id` de los INSERT sale de `current_setting('app.org_id')`.
Aquí no se escribe ninguna cantidad de trazo: la actividad que nace trae `cant_base = 0` y lo medido la compara.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioCatalogoGuiaSQL"]


class RepositorioCatalogoGuiaSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def buscar(self, texto: str, obra_id: UUID | None, limite: int) -> list[dict[str, Any]]:
        """Conceptos activos del catálogo cuya clave o descripción contienen el texto (sin acentos ni mayúsculas); con obra, dice cuáles ya tiene."""
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select c.id as concepto_id, c.clave, c.descripcion,
                           to_jsonb(c)->>'descripcion_corta' as descripcion_corta,
                           u.clave as unidad, f.clave as familia_clave, f.nombre as familia_nombre,
                           (select a.id from actividad a
                             where cast(:obra_id as uuid) is not null and a.obra_id = cast(:obra_id as uuid) and a.concepto_id = c.id
                             order by a.created_at limit 1) as actividad_id
                      from concepto c
                      left join unidad u on u.id = c.unidad_id
                      left join familia f on f.id = c.familia_id
                     where c.tipo = 'concepto' and c.estatus = 'activo'
                       and (cast(:q as text) = '' or unaccent(lower(c.clave || ' ' || c.descripcion || ' ' || coalesce(to_jsonb(c)->>'descripcion_corta', '')))
                                       like '%' || unaccent(lower(cast(:q as text))) || '%')
                     order by (lower(c.clave) = lower(cast(:q as text))) desc, c.clave
                     limit :limite
                    """
                ),
                {"q": texto, "obra_id": str(obra_id) if obra_id else None, "limite": limite},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def unidades(self) -> list[dict[str, Any]]:
        filas = (await self._sesion.execute(text("select id, clave, nombre from unidad where estatus = 'activo' order by clave"))).mappings().all()
        return [dict(f) for f in filas]

    async def familias_de_conceptos(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select id, clave, nombre from familia where aplica_a = 'concepto' and estatus = 'activo' order by clave")
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obra_existe(self, obra_id: UUID) -> bool:
        return (
            await self._sesion.execute(text("select exists (select 1 from obra where id = :id)"), {"id": str(obra_id)})
        ).scalar_one()

    async def concepto(self, concepto_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select c.id, c.tipo::text as tipo, c.clave, c.descripcion, c.unidad_id,
                           (select un.clave from unidad un where un.id = c.unidad_id) as unidad,
                           coalesce((select k.precio_unitario from cpu k where k.concepto_id = c.id and k.vigente
                                      order by k.variante nulls first limit 1), 0) as precio_unitario,
                           coalesce((select k.precio_destajo from cpu k where k.concepto_id = c.id and k.vigente
                                      order by k.variante nulls first limit 1), 0) as precio_destajo
                      from concepto c where c.id = :id
                    """
                ),
                {"id": str(concepto_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def actividad_de(self, obra_id: UUID, concepto_id: UUID) -> UUID | None:
        return (
            await self._sesion.execute(
                text("select id from actividad where obra_id = :o and concepto_id = :c order by created_at limit 1"),
                {"o": str(obra_id), "c": str(concepto_id)},
            )
        ).scalar_one_or_none()

    async def crear_actividad(self, obra_id: UUID, concepto: dict[str, Any]) -> UUID:
        """Una partida sin cantidad de presupuesto, sin nivel ni etapa: lo que se mide en el plano la compara contra cero."""
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into actividad (org_id, obra_id, concepto_id, descripcion, cant_base, cant_programada, precio_unitario, precio_destajo)
                    values (cast(current_setting('app.org_id') as uuid), :obra_id, :concepto_id, :descripcion, 0, 0, :pu, :pd)
                    returning id
                    """
                ),
                {
                    "obra_id": str(obra_id),
                    "concepto_id": str(concepto["id"]),
                    "descripcion": concepto["descripcion"],
                    "pu": concepto["precio_unitario"],
                    "pd": concepto["precio_destajo"],
                },
            )
        ).scalar_one()

    async def unidad(self, unidad_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text("select id, clave, nombre from unidad where id = :id"), {"id": str(unidad_id)})).mappings().first()
        return dict(fila) if fila else None

    async def familia_de_conceptos(self, familia_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave, nombre from familia where id = :id and aplica_a = 'concepto'"), {"id": str(familia_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def solicitud_vigente_con_clave(self, clave: str) -> bool:
        return (
            await self._sesion.execute(
                text(
                    "select exists (select 1 from propuesta_de_estructura where clase = 'concepto_nuevo' and estado in ('pendiente', 'autorizada') "
                    "and upper(concepto_clave) = upper(:c))"
                ),
                {"c": clave},
            )
        ).scalar_one()

    async def crear_actividad_de_solicitud(self, obra_id: UUID, solicitud_id: UUID, descripcion: str) -> UUID:
        """La partida con que se mide un concepto en solicitud: sin concepto del catálogo (aún no existe), ligada a la solicitud."""
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into actividad (org_id, obra_id, concepto_id, propuesta_concepto_id, descripcion, cant_base, cant_programada)
                    values (cast(current_setting('app.org_id') as uuid), :obra_id, null, :p, :d, 0, 0)
                    returning id
                    """
                ),
                {"obra_id": str(obra_id), "p": str(solicitud_id), "d": descripcion},
            )
        ).scalar_one()

    async def bloquear_clave(self, clave: str) -> None:
        """Dos altas simultáneas de la misma clave se serializan: la segunda ve lo que la primera confirmó."""
        await self._sesion.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"concepto_nuevo:{clave}"})

    async def concepto_con_clave(self, clave: str) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select clave, descripcion from concepto where upper(btrim(clave)) = upper(btrim(:c))"), {"c": clave})
        ).mappings().first()
        return dict(fila) if fila else None

    async def concepto_con_descripcion(self, descripcion_normalizada: str, unidad_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select clave, descripcion from concepto
                     where tipo = 'concepto' and unidad_id = :u
                       and lower(regexp_replace(btrim(descripcion), '\\s+', ' ', 'g')) = :d
                     limit 1
                    """
                ),
                {"u": str(unidad_id), "d": descripcion_normalizada},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    # --- La partida por reasignar (P4) ---------------------------------------------------------------------------------------------

    async def partida(self, obra_id: UUID, actividad_id: UUID) -> dict[str, Any] | None:
        """La partida con lo que dice su solicitud de concepto (estado y unidad pedida), para saber si está por reasignar."""
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select a.id, a.obra_id, a.concepto_id, a.propuesta_concepto_id,
                           s.estado as solicitud_estado, s.concepto_clave as solicitud_clave, s.detalle->>'unidad' as solicitud_unidad
                      from actividad a
                      left join propuesta_de_estructura s on s.id = a.propuesta_concepto_id
                     where a.id = :a and a.obra_id = :o
                    """
                ),
                {"a": str(actividad_id), "o": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def partidas_de_la_solicitud(self, solicitud_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select a.id, a.obra_id, a.concepto_id, a.propuesta_concepto_id, s.estado as solicitud_estado, "
                    "s.concepto_clave as solicitud_clave, s.detalle->>'unidad' as solicitud_unidad "
                    "from actividad a join propuesta_de_estructura s on s.id = a.propuesta_concepto_id "
                    "where a.propuesta_concepto_id = :p and a.concepto_id is null order by a.created_at"
                ),
                {"p": str(solicitud_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def solicitud(self, solicitud_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clase, estado, concepto_clave from propuesta_de_estructura where id = :p"), {"p": str(solicitud_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def reasignar_actividad(self, actividad_id: UUID, concepto: dict[str, Any], usuario_id: UUID) -> None:
        """La partida pasa al concepto del catálogo SIN tocar lo medido: es la misma fila, así que sus trazos y enlaces siguen. Toma la descripción y los
        precios del concepto (como una partida puesta desde el catálogo) y deja quién y cuándo. Sigue ligada a su solicitud rechazada como rastro."""
        await self._sesion.execute(
            text(
                """
                update actividad set concepto_id = :c, descripcion = :d, precio_unitario = :pu, precio_destajo = :pd,
                       reasignada_por = :u, reasignada_en = now()
                 where id = :a and concepto_id is null
                """
            ),
            {
                "a": str(actividad_id),
                "c": str(concepto["id"]),
                "d": concepto["descripcion"],
                "pu": concepto["precio_unitario"],
                "pd": concepto["precio_destajo"],
                "u": str(usuario_id),
            },
        )
