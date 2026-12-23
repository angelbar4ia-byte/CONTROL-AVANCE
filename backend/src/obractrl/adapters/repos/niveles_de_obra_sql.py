"""SQL del nivel de obra (migración 0157): el nivel del catálogo en una obra con sus cotas, y la hoja de plano que apunta a él. RLS por organización."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["RepositorioNivelesDeObraSQL"]

_SELECT = """
    select d.id, d.obra_id, d.nivel_id, n.clave, n.descripcion, n.orden, app.numero_de_nivel(n.id) as numero_de_nivel, d.tipo,
           d.cota_piso_m, d.altura_entrepiso_m, d.espesor_losa_m,
           (select count(*) from plano p where p.nivel_de_obra_id = d.id) as n_hojas, d.created_at, d.updated_at
      from nivel_de_obra d join nivel n on n.id = d.nivel_id
"""


class RepositorioNivelesDeObraSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obra_visible(self, obra_id: UUID) -> bool:
        return bool((await self._sesion.execute(text("select exists (select 1 from obra where id = :id)"), {"id": str(obra_id)})).scalar_one())

    async def niveles(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(_SELECT + " where d.obra_id = :o order by app.numero_de_nivel(n.id) nulls last, n.orden, n.clave"), {"o": str(obra_id)}
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def nivel(self, obra_id: UUID, nivel_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(_SELECT + " where d.obra_id = :o and d.nivel_id = :n"), {"o": str(obra_id), "n": str(nivel_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def nivel_del_catalogo(self, nivel_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, app.numero_de_nivel(id) as numero_de_nivel from nivel where id = :n"), {"n": str(nivel_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def guardar(self, obra_id: UUID, nivel_id: UUID, datos: dict[str, Any], *, autor_id: UUID) -> UUID:
        return (
            await self._sesion.execute(
                text(
                    """
                    insert into nivel_de_obra (org_id, obra_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m, autor_id)
                    values (cast(current_setting('app.org_id') as uuid), :o, :n, :tipo, :cota, :entrepiso, :espesor, :autor)
                    on conflict (obra_id, nivel_id) do update
                       set tipo = excluded.tipo, cota_piso_m = excluded.cota_piso_m, altura_entrepiso_m = excluded.altura_entrepiso_m,
                           espesor_losa_m = excluded.espesor_losa_m, autor_id = excluded.autor_id
                    returning id
                    """
                ),
                {
                    "o": str(obra_id), "n": str(nivel_id), "tipo": datos["tipo"], "cota": datos["cota_piso_m"],
                    "entrepiso": datos["altura_entrepiso_m"], "espesor": datos["espesor_losa_m"], "autor": str(autor_id),
                },
            )
        ).scalar_one()

    async def zonas_que_heredan(self, obra_id: UUID, nivel_id: UUID) -> list[dict[str, Any]]:
        """Las zonas del nivel que NO ajustan su altura libre o su espesor y por eso dependen de las cotas del nivel: `{nombre, hereda_altura, hereda_espesor}` (0159)."""
        filas = (
            await self._sesion.execute(
                text(
                    "select z.nombre, z.altura_libre_m is null as hereda_altura, z.espesor_m is null as hereda_espesor "
                    "from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id "
                    "where n.obra_id = :o and n.nivel_id = :n and (z.altura_libre_m is null or z.espesor_m is null) order by lower(z.nombre)"
                ),
                {"o": str(obra_id), "n": str(nivel_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def asignar_numero_de_azotea(self, obra_id: UUID) -> int | None:
        """Pone en la azotea de la obra el número última planta + 1 (el del catálogo, que es el que eligen los conceptos por nivel); `None` si no hay azotea o plantas con número."""
        return (
            await self._sesion.execute(
                text(
                    """
                    update nivel set numero_de_nivel = sub.numero
                      from (
                        select a.nivel_id, (select max(app.numero_de_nivel(p.nivel_id)) + 1 from nivel_de_obra p where p.obra_id = :o and p.tipo = 'planta') as numero
                          from nivel_de_obra a where a.obra_id = :o and a.tipo = 'azotea'
                      ) sub
                     where nivel.id = sub.nivel_id and sub.numero is not null and sub.numero <= 100
                       and nivel.numero_de_nivel is distinct from sub.numero
                    returning nivel.numero_de_nivel
                    """
                ),
                {"o": str(obra_id)},
            )
        ).scalar_one_or_none()

    async def zonas_de_la_hoja(self, plano_id: UUID) -> int:
        """Cuántas zonas de losa se dibujan en la hoja (0159)."""
        return int((await self._sesion.execute(text("select count(*) from losa_zona where plano_id = :p"), {"p": str(plano_id)})).scalar_one())

    async def muros_con_nivel_elegido(self, plano_id: UUID) -> int:
        """Cuántos trazos de la hoja tienen un nivel de piso a techo elegido al trazar (0214)."""
        return int((await self._sesion.execute(text("select count(*) from trazo where plano_id = :p and nivel_piso_techo_id is not null"), {"p": str(plano_id)})).scalar_one())

    async def quitar(self, obra_id: UUID, nivel_id: UUID) -> bool:
        # Las zonas del nivel se van con él (son su subdivisión): el espesor propio de sus polígonos no significa nada sin ellas; los polígonos y los elementos quedan.
        await self._sesion.execute(
            text(
                "update trazo set losa_espesor_m = null where losa_espesor_m is not null and losa_zona_id in "
                "(select z.id from losa_zona z join nivel_de_obra n on n.id = z.nivel_de_obra_id where n.obra_id = :o and n.nivel_id = :n)"
            ),
            {"o": str(obra_id), "n": str(nivel_id)},
        )
        r = await self._sesion.execute(
            text("delete from nivel_de_obra where obra_id = :o and nivel_id = :n"), {"o": str(obra_id), "n": str(nivel_id)}
        )
        return bool(r.rowcount)

    async def plano(self, plano_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, obra_id, nivel_de_obra_id from plano where id = :p"), {"p": str(plano_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def nivel_de_obra(self, nivel_de_obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, obra_id, nivel_id from nivel_de_obra where id = :i"), {"i": str(nivel_de_obra_id)})
        ).mappings().one_or_none()
        return dict(fila) if fila else None

    async def fijar_nivel_del_plano(self, plano_id: UUID, nivel_de_obra_id: UUID | None) -> None:
        await self._sesion.execute(
            text("update plano set nivel_de_obra_id = cast(:n as uuid) where id = :p"),
            {"n": str(nivel_de_obra_id) if nivel_de_obra_id else None, "p": str(plano_id)},
        )
