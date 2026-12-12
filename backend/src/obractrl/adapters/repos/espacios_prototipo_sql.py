"""SQL de los espacios por prototipo (migración 0149). RLS por organización; solo Control de obra escribe; la propagación a las obras va por funciones `app.espacio_*`."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.adapters.repos.tipos_de_espacio_sql import claves_de_tipos
from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio

__all__ = ["RepositorioEspaciosPrototipoSQL"]

_PLANTILLA = """
    select p.id, p.prototipo_id, p.nombre, p.tipo, p.nivel_id, p.area_m2, p.orden, p.version,
           app.numero_de_nivel(p.nivel_id) as nivel_numero,
           coalesce((select array_agg(n.prototipo_nodo_id order by n.created_at, n.id) from espacio_prototipo_nodo n where n.espacio_prototipo_id = p.id), '{}') as nodos,
           (select count(*) from espacio e where e.origen_id = p.id and e.herencia = 'hereda') as hereda,
           (select count(*) from espacio e where e.origen_id = p.id and e.herencia = 'desvinculado') as desvinculadas,
           (select count(*) from espacio_prototipo_omitido m where m.espacio_prototipo_id = p.id) as omitidas
      from espacio_prototipo p
"""


def _conflicto(error: BaseException, nombre: str | None = None) -> ErrorDeEspacio:
    texto = str(getattr(error, "orig", error))
    if "ux_espacio_prototipo_nombre" in texto or "ux_espacio_nombre" in texto or "Ya hay otro espacio" in texto:
        return ErrorDeEspacio(f"Ya hay un espacio llamado «{nombre}»." if nombre else "Ya hay otro espacio con ese nombre: renómbralo antes de volver a heredar.")
    if "nivel_id_fkey" in texto:
        return ErrorDeEspacio("El nivel no existe.")
    return ErrorDeEspacio("Los datos del espacio no valen.")


class RepositorioEspaciosPrototipoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def claves_de_tipos(self) -> list[str]:
        """Las claves de tipo de espacio que acepta la organización (catálogo, 0177)."""
        return await claves_de_tipos(self._sesion)

    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave, nombre, de_una_obra from prototipo where id = :p"), {"p": str(prototipo_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def plantillas(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_PLANTILLA + " where p.prototipo_id = :p order by p.orden, lower(p.nombre), p.id"), {"p": str(prototipo_id)}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def plantilla(self, plantilla_id: UUID) -> dict[str, Any] | None:
        fila = (await self._sesion.execute(text(_PLANTILLA + " where p.id = :i"), {"i": str(plantilla_id)})).mappings().first()
        return dict(fila) if fila else None

    @staticmethod
    def _valores(d: dict[str, Any]) -> dict[str, Any]:
        return {"nombre": d["nombre"], "tipo": d["tipo"], "nivel": str(d["nivel_id"]) if d.get("nivel_id") else None, "area": d["area_m2"]}

    async def crear_plantilla(self, *, prototipo_id: UUID, datos: dict[str, Any], autor_id: UUID) -> UUID:
        try:
            async with self._sesion.begin_nested():
                nuevo = (
                    await self._sesion.execute(
                        text(
                            """
                            insert into espacio_prototipo (org_id, prototipo_id, nombre, tipo, nivel_id, area_m2, orden, autor_id)
                            select app.current_org_id(), :p, :nombre, :tipo, cast(:nivel as uuid), :area,
                                   coalesce((select max(orden) + 1 from espacio_prototipo where prototipo_id = :p), 0), :autor
                            returning id
                            """
                        ),
                        self._valores(datos) | {"p": str(prototipo_id), "autor": str(autor_id)},
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise _conflicto(e, datos["nombre"]) from e
        return UUID(str(nuevo))

    async def actualizar_plantilla(self, plantilla_id: UUID, datos: dict[str, Any]) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        """
                        update espacio_prototipo
                           set version = version + case when (nombre, tipo, nivel_id, area_m2)
                                                          is distinct from (:nombre, :tipo, cast(:nivel as uuid), cast(:area as numeric)) then 1 else 0 end,
                               nombre = :nombre, tipo = :tipo, nivel_id = cast(:nivel as uuid), area_m2 = :area
                         where id = :i
                        """
                    ),
                    self._valores(datos) | {"i": str(plantilla_id)},
                )
        except IntegrityError as e:
            raise _conflicto(e, datos["nombre"]) from e

    async def eliminar_plantilla(self, plantilla_id: UUID) -> None:
        # El disparador de la 0149 deja las copias que la seguían como espacios propios de sus obras (con aviso).
        await self._sesion.execute(text("delete from espacio_prototipo where id = :i"), {"i": str(plantilla_id)})

    async def nodos_del_prototipo(self, prototipo_id: UUID, nodo_ids: list[UUID]) -> list[UUID]:
        if not nodo_ids:
            return []
        filas = (
            await self._sesion.execute(
                text("select id from prototipo_nodo where prototipo_id = :p and id = any(cast(:ids as uuid[]))"),
                {"p": str(prototipo_id), "ids": [str(i) for i in nodo_ids]},
            )
        ).scalars().all()
        return [UUID(str(i)) for i in filas]

    async def fijar_nodos(self, *, prototipo_id: UUID, plantilla_id: UUID, nodo_ids: list[UUID]) -> list[UUID]:
        actuales = set(
            (await self._sesion.execute(text("select prototipo_nodo_id from espacio_prototipo_nodo where espacio_prototipo_id = :i"), {"i": str(plantilla_id)}))
            .scalars()
            .all()
        )
        if {str(n) for n in actuales} == {str(n) for n in nodo_ids}:
            return []
        tocadas: list[UUID] = []
        await self._sesion.execute(text("delete from espacio_prototipo_nodo where espacio_prototipo_id = :i"), {"i": str(plantilla_id)})
        for nodo in nodo_ids:
            # Un nodo es de una sola plantilla por prototipo: si estaba en otra, pasa a esta (y esa otra sube de versión).
            otras = (
                await self._sesion.execute(
                    text("delete from espacio_prototipo_nodo where prototipo_id = :p and prototipo_nodo_id = :n returning espacio_prototipo_id"),
                    {"p": str(prototipo_id), "n": str(nodo)},
                )
            ).scalars().all()
            for otra in otras:
                if UUID(str(otra)) != plantilla_id and UUID(str(otra)) not in tocadas:
                    await self._sesion.execute(text("update espacio_prototipo set version = version + 1 where id = :i"), {"i": str(otra)})
                    tocadas.append(UUID(str(otra)))
            await self._sesion.execute(
                text(
                    "insert into espacio_prototipo_nodo (org_id, prototipo_id, espacio_prototipo_id, prototipo_nodo_id) "
                    "values (app.current_org_id(), :p, :e, :n)"
                ),
                {"p": str(prototipo_id), "e": str(plantilla_id), "n": str(nodo)},
            )
        await self._sesion.execute(text("update espacio_prototipo set version = version + 1 where id = :i"), {"i": str(plantilla_id)})
        return [*tocadas, plantilla_id]

    async def propagar(self, plantilla_id: UUID, *, crear: bool) -> dict[str, int]:
        fila = (await self._sesion.execute(text("select app.espacio_propagar_prototipo(:i, :c)"), {"i": str(plantilla_id), "c": crear})).scalar_one()
        return {k: int(v) for k, v in dict(fila).items()}

    async def obras_del_prototipo(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select o.id as obra_id, o.clave, p.id as plantilla_id, p.nombre as plantilla,
                           case when e.id is not null then e.herencia
                                when m.id is not null then 'omitido' else 'sin_heredar' end as estado,
                           e.id as espacio_id, coalesce(e.version_origen < p.version, false) as desfasado
                      from obra o
                      join espacio_prototipo p on p.prototipo_id = :p
                      left join espacio e on e.obra_id = o.id and e.origen_id = p.id
                      left join espacio_prototipo_omitido m on m.obra_id = o.id and m.espacio_prototipo_id = p.id
                     where not o.es_urba and (o.prototipo_id = :p or o.prototipo_origen_id = :p)
                     order by o.clave, p.orden, p.id
                    """
                ),
                {"p": str(prototipo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def obra(self, obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select o.id, o.clave, o.prototipo_id,
                           case when p.de_una_obra then o.prototipo_origen_id else p.id end as prototipo_base_id,
                           coalesce(p.de_una_obra, false) as arbol_propio
                      from obra o left join prototipo p on p.id = o.prototipo_id where o.id = :o
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def herencia_de_obra(self, obra_id: UUID, prototipo_base_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select p.id as plantilla_id, p.nombre, p.tipo, p.nivel_id, app.numero_de_nivel(p.nivel_id) as nivel_numero, p.area_m2, p.orden, p.version,
                           (select count(*) from espacio_prototipo_nodo n where n.espacio_prototipo_id = p.id) as ramas,
                           e.id as espacio_id, e.nombre as espacio_nombre, e.herencia, e.version_origen,
                           m.motivo as motivo_omitido
                      from espacio_prototipo p
                      left join espacio e on e.obra_id = :o and e.origen_id = p.id
                      left join espacio_prototipo_omitido m on m.obra_id = :o and m.espacio_prototipo_id = p.id
                     where p.prototipo_id = :b
                     order by p.orden, lower(p.nombre), p.id
                    """
                ),
                {"o": str(obra_id), "b": str(prototipo_base_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def espacio(self, espacio_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select e.id, e.obra_id, e.nombre, e.tipo, e.nivel_id, e.area_m2, e.herencia, e.origen_id, e.version_origen,
                           (select count(*) from espacio_nodo n where n.espacio_id = e.id) as ramas,
                           (select count(*) from trazo t where (t.espacio_id = e.id or t.espacio_comparte_id = e.id)
                               and geometrytype(t.geometria) = 'LINESTRING' and t.hueco_de is null) as muros,
                           (select count(*) from trazo t where t.espacio_id = e.id and t.losa_zona_id is not null) as losas,
                           (select count(*) from losa_elemento l where l.espacio_id = e.id) as elementos
                      from espacio e where e.id = :e
                    """
                ),
                {"e": str(espacio_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def desvincular(self, espacio_id: UUID) -> None:
        await self._sesion.execute(text("update espacio set herencia = 'desvinculado' where id = :e and herencia = 'hereda'"), {"e": str(espacio_id)})

    async def _funcion(self, sql: str, params: dict[str, Any]) -> dict[str, int]:
        try:
            async with self._sesion.begin_nested():
                fila = (await self._sesion.execute(text(sql), params)).scalar_one()
        except (IntegrityError, DBAPIError) as e:
            texto = str(getattr(e, "orig", e))
            if "Ya hay otro espacio" in texto or "ux_espacio" in texto:
                raise _conflicto(e) from e
            if "no tiene origen" in texto:
                raise ErrorDeEspacio("Este espacio nació en la obra: no tiene origen al que volver.") from e
            raise
        return {k: int(v) for k, v in dict(fila).items()}

    async def volver_a_heredar(self, espacio_id: UUID) -> dict[str, int]:
        return await self._funcion("select app.espacio_volver_a_heredar(:e)", {"e": str(espacio_id)})

    async def heredar_plantilla(self, obra_id: UUID, plantilla_id: UUID) -> dict[str, int]:
        return await self._funcion("select app.espacio_heredar_plantilla(:o, :p)", {"o": str(obra_id), "p": str(plantilla_id)})

    async def omitir(self, *, obra_id: UUID, plantilla_id: UUID, espacio_id: UUID | None, motivo: str) -> None:
        if espacio_id is not None:
            await self._sesion.execute(text("delete from espacio where id = :e"), {"e": str(espacio_id)})
        await self._sesion.execute(
            text(
                "insert into espacio_prototipo_omitido (org_id, obra_id, espacio_prototipo_id, motivo) "
                "values (app.current_org_id(), :o, :p, :m) on conflict (obra_id, espacio_prototipo_id) do nothing"
            ),
            {"o": str(obra_id), "p": str(plantilla_id), "m": motivo},
        )

    async def avisos(self, obra_id: UUID, *, solo_sin_leer: bool) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select id, obra_id, espacio_id, espacio_prototipo_id, tipo, mensaje, leido, created_at from espacio_aviso "
                    "where obra_id = :o and (not :s or not leido) order by created_at desc, id limit 200"
                ),
                {"o": str(obra_id), "s": solo_sin_leer},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def marcar_avisos_leidos(self, obra_id: UUID, aviso_ids: list[UUID] | None) -> int:
        res = await self._sesion.execute(
            text(
                "update espacio_aviso set leido = true where obra_id = :o and not leido "
                "and (cast(:ids as uuid[]) is null or id = any(cast(:ids as uuid[])))"
            ),
            {"o": str(obra_id), "ids": [str(i) for i in aviso_ids] if aviso_ids is not None else None},
        )
        return int(res.rowcount or 0)
