"""Los catálogos de unidad y de familia de los artefactos (Presupuesto como catálogo guía, fase P4; modelo D-659).

Listar (todos los roles), dar de alta y editar (Control de obra y Costos). Además resuelve, para las plantillas de muro, la unidad y la familia que trae
una entrada —por id o por texto— a su fila del catálogo: un valor que no está se rechaza con el aviso de darlo de alta (no se inventa). Las semillas de
siempre (m², Muros) se dan de alta solas la primera vez que una organización que nació después de la 0207 las pide.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from obractrl.application.puertos.repositorios import UnidadDeTrabajo
from obractrl.domain.cuantificacion.catalogos_de_artefacto import (
    FAMILIA_SEMILLA,
    UNIDAD_SEMILLA,
    ErrorDeCatalogoDeArtefacto,
    normalizar_familia,
    normalizar_unidad,
    validar_que_da_de_alta,
)

__all__ = ["CatalogoDeArtefactoNoEncontrado", "CatalogosDeArtefacto"]


class CatalogoDeArtefactoNoEncontrado(ErrorDeCatalogoDeArtefacto):
    """La unidad o la familia no existe o está fuera de tu alcance (la API responde 404)."""


class CatalogosDeArtefacto:
    def __init__(self, *, repo: Any, uow: UnidadDeTrabajo) -> None:
        self._repo = repo
        self._uow = uow

    # --- Lectura ---------------------------------------------------------------------------------------------------

    async def unidades(self) -> list[dict[str, Any]]:
        return list(await self._repo.unidades())

    async def familias(self) -> list[dict[str, Any]]:
        return list(await self._repo.familias())

    # --- Alta y edición ----------------------------------------------------------------------------------------------

    async def alta_de_unidad(self, *, clave: str, nombre: str | None, rol: str, autor_id: UUID) -> dict[str, Any]:
        validar_que_da_de_alta(rol)
        c, n = normalizar_unidad(clave, nombre)
        async with self._uow:
            nueva = await self._repo.crear_unidad(c, n, autor_id)
            await self._uow.commit()
        return dict(await self._repo.unidad(nueva) or {})

    async def alta_de_familia(self, *, nombre: str, rol: str, autor_id: UUID) -> dict[str, Any]:
        validar_que_da_de_alta(rol)
        n = normalizar_familia(nombre)
        async with self._uow:
            nueva = await self._repo.crear_familia(n, autor_id)
            await self._uow.commit()
        return dict(await self._repo.familia(nueva) or {})

    async def cambiar_unidad(self, unidad_id: UUID, *, clave: str, nombre: str | None, rol: str) -> dict[str, Any]:
        validar_que_da_de_alta(rol)
        c, n = normalizar_unidad(clave, nombre)
        async with self._uow:
            if not await self._repo.cambiar_unidad(unidad_id, c, n):
                raise CatalogoDeArtefactoNoEncontrado("La unidad no existe o está fuera de tu alcance.")
            await self._uow.commit()
        return dict(await self._repo.unidad(unidad_id) or {})

    async def cambiar_familia(self, familia_id: UUID, *, nombre: str, rol: str) -> dict[str, Any]:
        validar_que_da_de_alta(rol)
        n = normalizar_familia(nombre)
        async with self._uow:
            if not await self._repo.cambiar_familia(familia_id, n):
                raise CatalogoDeArtefactoNoEncontrado("La familia no existe o está fuera de tu alcance.")
            await self._uow.commit()
        return dict(await self._repo.familia(familia_id) or {})

    # --- Lo que usa la plantilla (dentro de su transacción) ----------------------------------------------------------------

    async def resolver_unidad(self, *, unidad_id: UUID | str | None, texto: str | None, autor_id: UUID | None = None) -> UUID | None:
        """El id de la unidad del artefacto: por id si viene; si no, por su clave. Sin ninguna, `None`. La semilla (m²) se da de alta si aún no está."""
        if unidad_id:
            fila = await self._repo.unidad(UUID(str(unidad_id)))
            if fila is None:
                raise CatalogoDeArtefactoNoEncontrado("La unidad del artefacto no existe en el catálogo de tu organización.")
            return UUID(str(fila["id"]))
        if not texto:
            return None
        fila = await self._repo.unidad_por_clave(texto)
        if fila is not None:
            return UUID(str(fila["id"]))
        if texto.casefold() == UNIDAD_SEMILLA[0].casefold():
            return await self._repo.asegurar_unidad(UNIDAD_SEMILLA[0], UNIDAD_SEMILLA[1], autor_id)
        raise ErrorDeCatalogoDeArtefacto(
            f"La unidad «{texto}» no está en el catálogo de unidades de artefacto: Control de obra o Costos la dan de alta antes."
        )

    async def resolver_familia(self, *, familia_id: UUID | str | None, texto: str | None, autor_id: UUID | None = None) -> UUID | None:
        if familia_id:
            fila = await self._repo.familia(UUID(str(familia_id)))
            if fila is None:
                raise CatalogoDeArtefactoNoEncontrado("La familia del artefacto no existe en el catálogo de tu organización.")
            return UUID(str(fila["id"]))
        if not texto:
            return None
        fila = await self._repo.familia_por_nombre(texto)
        if fila is not None:
            return UUID(str(fila["id"]))
        if texto.casefold() == FAMILIA_SEMILLA.casefold():
            return await self._repo.asegurar_familia(FAMILIA_SEMILLA, autor_id)
        raise ErrorDeCatalogoDeArtefacto(
            f"La familia «{texto}» no está en el catálogo de familias de artefacto: Control de obra o Costos la dan de alta antes."
        )
