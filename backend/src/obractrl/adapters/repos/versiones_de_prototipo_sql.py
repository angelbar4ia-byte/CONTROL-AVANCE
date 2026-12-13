"""SQL de las versiones de prototipo por cantidades (migración 0185). RLS por organización: todos leen, las escribe la base (`app.prototipo_publicar_version`,
`app.obra_actualizar_version`, security definer) y solo Control de obra."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.versiones_de_prototipo import (
    ErrorDeVersionDePrototipo,
)

__all__ = ["RepositorioVersionesDePrototipoSQL"]

_VERSION = """
    select v.id, v.prototipo_id, v.numero, v.etiqueta, v.nota, v.autor_id,
           (select u.nombre from usuario u where u.id = v.autor_id) as autor, v.created_at,
           (select count(*) from prototipo_version_nodo n where n.version_id = v.id) as nodos,
           (select count(*) from prototipo_version_espacio e where e.version_id = v.id) as espacios,
           (select count(*) from prototipo_version_nivel c where c.version_id = v.id) as niveles,
           (select count(*) from obra o where o.prototipo_version_id = v.id) as obras
      from prototipo_version v
"""

_COTA = """
    select c.nivel_id, n.clave, n.descripcion, app.numero_de_nivel(n.id) as numero_de_nivel, c.tipo, c.cota_piso_m, c.altura_entrepiso_m, c.espesor_losa_m
      from {tabla} c join nivel n on n.id = c.nivel_id
     where {donde}
     order by app.numero_de_nivel(n.id) nulls last, n.orden, n.clave
"""


def _error_de_la_base(error: BaseException) -> ErrorDeVersionDePrototipo | None:
    """Las reglas que la base rechaza con `invalid_parameter_value` (22023): publicar sin cambios, versión de otro prototipo, árbol propio. Su mensaje ya está en español."""
    orig = getattr(error, "orig", error)
    codigo = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    texto = str(orig)
    if codigo == "22023" or "InvalidParameterValueError" in texto:
        mensaje = texto.split(": ", 1)[-1].strip().splitlines()[0]
        return ErrorDeVersionDePrototipo(mensaje)
    return None


class RepositorioVersionesDePrototipoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def prototipo(self, prototipo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, clave, nombre, de_una_obra from prototipo where id = :p"), {"p": str(prototipo_id)})
        ).mappings().first()
        return dict(fila) if fila else None

    async def versiones(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(text(_VERSION + " where v.prototipo_id = :p order by v.numero desc"), {"p": str(prototipo_id)})
        ).mappings().all()
        return [dict(f) for f in filas]

    async def version(self, prototipo_id: UUID, numero: int) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text(_VERSION + " where v.prototipo_id = :p and v.numero = :n"), {"p": str(prototipo_id), "n": numero})
        ).mappings().first()
        return dict(fila) if fila else None

    async def tiene_cambios_sin_publicar(self, prototipo_id: UUID) -> bool:
        return bool(
            (await self._sesion.execute(text("select app.prototipo_tiene_cambios_sin_publicar(:p)"), {"p": str(prototipo_id)})).scalar_one()
        )

    async def publicar(self, prototipo_id: UUID, nota: str | None) -> dict[str, Any]:
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(text("select app.prototipo_publicar_version(:p, :nota)"), {"p": str(prototipo_id), "nota": nota})
                ).scalar_one()
        except DBAPIError as e:
            traducido = _error_de_la_base(e)
            if traducido is not None:
                raise traducido from e
            raise
        return dict(fila)

    async def diferencias(self, prototipo_id: UUID, de: UUID | None, a: UUID | None) -> dict[str, Any]:
        try:
            fila = (
                await self._sesion.execute(
                    text("select app.prototipo_version_diferencias(:p, cast(:de as uuid), cast(:a as uuid))"),
                    {"p": str(prototipo_id), "de": str(de) if de else None, "a": str(a) if a else None},
                )
            ).scalar_one()
        except DBAPIError as e:
            traducido = _error_de_la_base(e)
            if traducido is not None:
                raise traducido from e
            raise
        return dict(fila if isinstance(fila, dict) else json.loads(fila))

    async def obras(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    """
                    select o.id as obra_id, o.clave, o.estatus::text as estatus, v.id as version_id, v.numero, v.etiqueta
                      from obra o left join prototipo_version v on v.id = o.prototipo_version_id
                     where not o.es_urba and (o.prototipo_id = :p or o.prototipo_origen_id = :p)
                     order by o.clave
                    """
                ),
                {"p": str(prototipo_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def cotas(self, prototipo_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(text(_COTA.format(tabla="prototipo_nivel", donde="c.prototipo_id = :i")), {"i": str(prototipo_id)})
        ).mappings().all()
        return [dict(f) for f in filas]

    async def cotas_de_la_version(self, version_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(text(_COTA.format(tabla="prototipo_version_nivel", donde="c.version_id = :i")), {"i": str(version_id)})
        ).mappings().all()
        return [dict(f) for f in filas]

    async def nivel_del_catalogo(self, nivel_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text("select id, clave, app.numero_de_nivel(id) as numero_de_nivel from nivel where id = :n"), {"n": str(nivel_id)}
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def guardar_cota(self, prototipo_id: UUID, nivel_id: UUID, datos: dict[str, Any], *, autor_id: UUID) -> None:
        await self._sesion.execute(
            text(
                """
                insert into prototipo_nivel (org_id, prototipo_id, nivel_id, tipo, cota_piso_m, altura_entrepiso_m, espesor_losa_m, autor_id)
                values (app.current_org_id(), :p, :n, :tipo, :cota, :entrepiso, :espesor, :autor)
                on conflict (prototipo_id, nivel_id) do update
                   set tipo = excluded.tipo, cota_piso_m = excluded.cota_piso_m, altura_entrepiso_m = excluded.altura_entrepiso_m,
                       espesor_losa_m = excluded.espesor_losa_m, autor_id = excluded.autor_id
                """
            ),
            {
                "p": str(prototipo_id), "n": str(nivel_id), "tipo": datos["tipo"], "cota": datos["cota_piso_m"],
                "entrepiso": datos["altura_entrepiso_m"], "espesor": datos["espesor_losa_m"], "autor": str(autor_id),
            },
        )

    async def quitar_cota(self, prototipo_id: UUID, nivel_id: UUID) -> bool:
        r = await self._sesion.execute(
            text("delete from prototipo_nivel where prototipo_id = :p and nivel_id = :n"), {"p": str(prototipo_id), "n": str(nivel_id)}
        )
        return bool(r.rowcount)

    async def obra(self, obra_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    """
                    select o.id, o.clave, o.es_urba, o.prototipo_id, o.prototipo_version_id,
                           case when p.de_una_obra then o.prototipo_origen_id else p.id end as prototipo_base_id
                      from obra o left join prototipo p on p.id = o.prototipo_id where o.id = :o
                    """
                ),
                {"o": str(obra_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def actualizar_obra(self, obra_id: UUID, version_id: UUID) -> dict[str, Any]:
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(text("select app.obra_actualizar_version(:o, :v)"), {"o": str(obra_id), "v": str(version_id)})
                ).scalar_one()
        except DBAPIError as e:
            traducido = _error_de_la_base(e)
            if traducido is not None:
                raise traducido from e
            raise
        return dict(fila)

    async def asignar_numero_de_azotea(self, obra_id: UUID) -> int | None:
        """El mismo recorrido del nivel de obra: la azotea es siempre la última planta + 1 (el nivel del catálogo lo guarda)."""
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
