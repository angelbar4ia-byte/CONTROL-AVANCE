"""SQL de los catálogos de unidad y familia de artefacto (migración 0207). RLS por organización; alta y edición solo de Control de obra y Costos."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from obractrl.domain.cuantificacion.catalogos_de_artefacto import (
    CatalogoDeArtefactoDuplicado,
)

__all__ = ["RepositorioCatalogosDeArtefactoSQL"]


class RepositorioCatalogosDeArtefactoSQL:
    def __init__(self, sesion: AsyncSession) -> None:
        self._sesion = sesion

    # --- Lectura -------------------------------------------------------------------------------------------------

    async def unidades(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select u.id, u.clave, u.nombre, u.created_at, "
                    "(select count(*) from muro_plantilla p where p.unidad_id = u.id and p.vigente) + (select count(*) from artefacto a where a.unidad_id = u.id and a.vigente) as artefactos "
                    "from artefacto_unidad u order by lower(u.clave)"
                )
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def familias(self) -> list[dict[str, Any]]:
        filas = (
            await self._sesion.execute(
                text(
                    "select f.id, f.nombre, f.created_at, "
                    "(select count(*) from muro_plantilla p where p.familia_id = f.id and p.vigente) + (select count(*) from artefacto a where a.familia_id = f.id and a.vigente) as artefactos "
                    "from artefacto_familia f order by lower(f.nombre)"
                )
            )
        ).mappings().all()
        return [dict(f) for f in filas]

    async def unidad(self, unidad_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select u.id, u.clave, u.nombre, u.created_at, "
                    "(select count(*) from muro_plantilla p where p.unidad_id = u.id and p.vigente) + (select count(*) from artefacto a where a.unidad_id = u.id and a.vigente) as artefactos "
                    "from artefacto_unidad u where u.id = :i"
                ),
                {"i": str(unidad_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def familia(self, familia_id: UUID) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(
                text(
                    "select f.id, f.nombre, f.created_at, "
                    "(select count(*) from muro_plantilla p where p.familia_id = f.id and p.vigente) + (select count(*) from artefacto a where a.familia_id = f.id and a.vigente) as artefactos "
                    "from artefacto_familia f where f.id = :i"
                ),
                {"i": str(familia_id)},
            )
        ).mappings().first()
        return dict(fila) if fila else None

    async def unidad_por_clave(self, clave: str) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, clave, nombre from artefacto_unidad where lower(clave) = lower(:c)"), {"c": clave})
        ).mappings().first()
        return dict(fila) if fila else None

    async def familia_por_nombre(self, nombre: str) -> dict[str, Any] | None:
        fila = (
            await self._sesion.execute(text("select id, nombre from artefacto_familia where lower(nombre) = lower(:n)"), {"n": nombre})
        ).mappings().first()
        return dict(fila) if fila else None

    # --- Escritura (el caso de uso ya exigió el rol) --------------------------------------------------------------------------

    async def asegurar_unidad(self, clave: str, nombre: str, autor_id: UUID | None) -> UUID:
        """La unidad sembrada: la da de alta si falta, sin chocar con quien la da de alta al mismo tiempo (dos peticiones a la vez)."""
        nueva = (
            await self._sesion.execute(
                text(
                    "insert into artefacto_unidad (org_id, clave, nombre, creada_por) values (app.current_org_id(), :c, :n, :a) "
                    "on conflict do nothing returning id"
                ),
                {"c": clave, "n": nombre, "a": str(autor_id) if autor_id else None},
            )
        ).scalar_one_or_none()
        if nueva is not None:
            return UUID(str(nueva))
        fila = await self.unidad_por_clave(clave)
        if fila is None:  # pragma: no cover - el conflicto implica que la fila existe
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una unidad de artefacto con la clave «{clave}».")
        return UUID(str(fila["id"]))

    async def asegurar_familia(self, nombre: str, autor_id: UUID | None) -> UUID:
        """La familia sembrada: la da de alta si falta, sin chocar con quien la da de alta al mismo tiempo."""
        nueva = (
            await self._sesion.execute(
                text("insert into artefacto_familia (org_id, nombre, creada_por) values (app.current_org_id(), :n, :a) on conflict do nothing returning id"),
                {"n": nombre, "a": str(autor_id) if autor_id else None},
            )
        ).scalar_one_or_none()
        if nueva is not None:
            return UUID(str(nueva))
        fila = await self.familia_por_nombre(nombre)
        if fila is None:  # pragma: no cover
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una familia de artefacto llamada «{nombre}».")
        return UUID(str(fila["id"]))

    async def crear_unidad(self, clave: str, nombre: str, autor_id: UUID | None) -> UUID:
        try:
            async with self._sesion.begin_nested():
                return (
                    await self._sesion.execute(
                        text(
                            "insert into artefacto_unidad (org_id, clave, nombre, creada_por) "
                            "values (app.current_org_id(), :c, :n, :a) returning id"
                        ),
                        {"c": clave, "n": nombre, "a": str(autor_id) if autor_id else None},
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una unidad de artefacto con la clave «{clave}».") from e

    async def crear_familia(self, nombre: str, autor_id: UUID | None) -> UUID:
        try:
            async with self._sesion.begin_nested():
                return (
                    await self._sesion.execute(
                        text("insert into artefacto_familia (org_id, nombre, creada_por) values (app.current_org_id(), :n, :a) returning id"),
                        {"n": nombre, "a": str(autor_id) if autor_id else None},
                    )
                ).scalar_one()
        except IntegrityError as e:
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una familia de artefacto llamada «{nombre}».") from e

    async def cambiar_unidad(self, unidad_id: UUID, clave: str, nombre: str) -> bool:
        try:
            async with self._sesion.begin_nested():
                r = await self._sesion.execute(
                    text("update artefacto_unidad set clave = :c, nombre = :n where id = :i"), {"i": str(unidad_id), "c": clave, "n": nombre}
                )
        except IntegrityError as e:
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una unidad de artefacto con la clave «{clave}».") from e
        return bool(r.rowcount)

    async def cambiar_familia(self, familia_id: UUID, nombre: str) -> bool:
        try:
            async with self._sesion.begin_nested():
                r = await self._sesion.execute(text("update artefacto_familia set nombre = :n where id = :i"), {"i": str(familia_id), "n": nombre})
        except IntegrityError as e:
            raise CatalogoDeArtefactoDuplicado(f"Ya hay una familia de artefacto llamada «{nombre}».") from e
        return bool(r.rowcount)
