"""SQL del catálogo de tipos de espacio (migración 0177). RLS por organización; solo Control de obra escribe."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.espacios import ErrorDeEspacio
from obractrl.domain.cuantificacion.tipos_de_espacio import CAMPOS_DE_ACABADO

__all__ = ["RepositorioTiposDeEspacioSQL", "claves_de_tipos"]

_COLUMNAS = "id, clave, nombre, orden, base, " + ", ".join(CAMPOS_DE_ACABADO)


async def claves_de_tipos(sesion: AsyncSession) -> list[str]:
    """Las claves de tipo que acepta la organización (siembra los 13 base si faltan)."""
    await sesion.execute(text("select sembrar_tipos_de_espacio(app.current_org_id())"))
    filas = (await sesion.execute(text("select clave from tipo_de_espacio order by orden, clave"))).all()
    return [f[0] for f in filas]


class RepositorioTiposDeEspacioSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    async def obra_visible(self, obra_id: UUID) -> bool:
        return (await self._sesion.execute(text("select 1 from obra where id = :o"), {"o": str(obra_id)})).first() is not None

    async def listar(self) -> list[dict[str, Any]]:
        await self._sesion.execute(text("select sembrar_tipos_de_espacio(app.current_org_id())"))
        filas = (
            await self._sesion.execute(
                text(
                    f"select {_COLUMNAS}, "  # noqa: S608 (columnas fijas)
                    "((select count(*) from espacio e where e.tipo = t.clave) + (select count(*) from espacio_prototipo p where p.tipo = t.clave)) as en_uso "
                    "from tipo_de_espacio t order by orden, lower(nombre)"
                )
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def uno(self, tipo_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    f"select {_COLUMNAS}, "  # noqa: S608
                    "((select count(*) from espacio e where e.tipo = t.clave) + (select count(*) from espacio_prototipo p where p.tipo = t.clave)) as en_uso "
                    "from tipo_de_espacio t where id = :i"
                ),
                {"i": str(tipo_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def crear(self, datos: dict[str, Any]) -> UUID:
        try:
            async with self._sesion.begin_nested():
                fila = (
                    await self._sesion.execute(
                        text(
                            "insert into tipo_de_espacio (org_id, clave, nombre, orden, muro_cara_interior, muro_cara_exterior, azulejo_altura_m, piso, plafon, altura_libre_m, "
                            "piso_concepto_id, plafon_concepto_id, muro_concepto_id, azulejo_concepto_id) "
                            "select app.current_org_id(), :clave, :nombre, coalesce((select max(orden) from tipo_de_espacio), 0) + 1, "
                            ":muro_cara_interior, :muro_cara_exterior, :azulejo_altura_m, :piso, :plafon, :altura_libre_m, "
                            "cast(:piso_concepto_id as uuid), cast(:plafon_concepto_id as uuid), cast(:muro_concepto_id as uuid), cast(:azulejo_concepto_id as uuid) returning id"
                        ),
                        datos,
                    )
                ).first()
        except IntegrityError as e:
            raise ErrorDeEspacio("Ya hay un tipo de espacio con ese nombre o esa clave.") from e
        assert fila is not None
        return fila[0]

    async def actualizar(self, tipo_id: UUID, datos: dict[str, Any]) -> None:
        try:
            async with self._sesion.begin_nested():
                await self._sesion.execute(
                    text(
                        "update tipo_de_espacio set nombre = :nombre, muro_cara_interior = :muro_cara_interior, muro_cara_exterior = :muro_cara_exterior, "
                        "azulejo_altura_m = :azulejo_altura_m, piso = :piso, plafon = :plafon, altura_libre_m = :altura_libre_m, "
                        "piso_concepto_id = cast(:piso_concepto_id as uuid), plafon_concepto_id = cast(:plafon_concepto_id as uuid), "
                        "muro_concepto_id = cast(:muro_concepto_id as uuid), azulejo_concepto_id = cast(:azulejo_concepto_id as uuid) where id = :id"
                    ),
                    {**{k: v for k, v in datos.items() if k != "clave"}, "id": str(tipo_id)},
                )
        except IntegrityError as e:
            raise ErrorDeEspacio("Ya hay un tipo de espacio con ese nombre.") from e

    async def eliminar(self, tipo_id: UUID) -> None:
        await self._sesion.execute(text("delete from tipo_de_espacio where id = :i"), {"i": str(tipo_id)})

    async def ajustes_de_obra(self, obra_id: UUID) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text("select clave, " + ", ".join(CAMPOS_DE_ACABADO) + " from obra_tipo_de_espacio where obra_id = :o"),  # noqa: S608
                {"o": str(obra_id)},
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def fijar_ajuste(self, obra_id: UUID, clave: str, datos: dict[str, Any]) -> None:
        await self._sesion.execute(
            text(
                "insert into obra_tipo_de_espacio (org_id, obra_id, clave, muro_cara_interior, muro_cara_exterior, azulejo_altura_m, piso, plafon, altura_libre_m, "
                "piso_concepto_id, plafon_concepto_id, muro_concepto_id, azulejo_concepto_id) "
                "values (app.current_org_id(), :o, :c, :muro_cara_interior, :muro_cara_exterior, :azulejo_altura_m, :piso, :plafon, :altura_libre_m, "
                "cast(:piso_concepto_id as uuid), cast(:plafon_concepto_id as uuid), cast(:muro_concepto_id as uuid), cast(:azulejo_concepto_id as uuid)) "
                "on conflict (obra_id, clave) do update set muro_cara_interior = excluded.muro_cara_interior, muro_cara_exterior = excluded.muro_cara_exterior, "
                "azulejo_altura_m = excluded.azulejo_altura_m, piso = excluded.piso, plafon = excluded.plafon, altura_libre_m = excluded.altura_libre_m, "
                "piso_concepto_id = excluded.piso_concepto_id, plafon_concepto_id = excluded.plafon_concepto_id, "
                "muro_concepto_id = excluded.muro_concepto_id, azulejo_concepto_id = excluded.azulejo_concepto_id"
            ),
            {**datos, "o": str(obra_id), "c": clave},
        )

    async def quitar_ajuste(self, obra_id: UUID, clave: str) -> None:
        await self._sesion.execute(text("delete from obra_tipo_de_espacio where obra_id = :o and clave = :c"), {"o": str(obra_id), "c": clave})
